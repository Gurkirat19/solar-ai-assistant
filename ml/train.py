"""Train the Solar AI Assistant defect classifier and write honest metrics.

Run from ``solar-ai-assistant/``::

    python -m ml.train                 # defaults: 500/class, 8 epochs, seed 42
    python -m ml.train --epochs 4 --per-class 250   # quicker smoke run

Outputs: ``ml/artifacts/model.pt``, ``ml/metrics.json`` (and a copy in
``ml/artifacts/metrics.json``), sample images in ``ml/samples/``.
The test split is evaluated once, with the checkpoint selected on val.
"""

from __future__ import annotations

import argparse
import copy
import json
import random
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import torch
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix, f1_score
from torch import nn
from torch.utils.data import DataLoader

from .data import CLASSES, IMAGE_SIZE, SyntheticDefectDataset, generate_image, make_samples, stratified_split
from .model import build_model, eval_transforms, freeze_for_transfer, save_checkpoint, train_transforms

ML_DIR = Path(__file__).parent
SAMPLE_SEEDS = {
    "clean": [900_000, 900_001],
    "dust": [901_000, 901_001],
    "crack": [902_006, 902_007],  # clear, representative cracks
    "hotspot": [903_000, 903_001],
}


def set_seed(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)


@torch.no_grad()
def evaluate(model: nn.Module, loader: DataLoader, device: str) -> tuple[list[int], list[int], float]:
    model.eval()
    criterion = nn.CrossEntropyLoss()
    y_true, y_pred, loss_sum, seen = [], [], 0.0, 0
    for x, y in loader:
        x, y = x.to(device), y.to(device)
        logits = model(x)
        loss_sum += criterion(logits, y).item() * len(y)
        seen += len(y)
        y_true += y.cpu().tolist()
        y_pred += logits.argmax(1).cpu().tolist()
    return y_true, y_pred, loss_sum / max(seen, 1)


def export_samples(samples_dir: Path, per_class: int = 2) -> list[str]:
    """Curated illustrative samples; seeds are outside the training range.

    Seeds were picked for visual clarity of each defect (the first crack
    seeds rendered nearly invisible corner cracks). They are demo inputs,
    not evaluation data — metrics come from the untouched test split.
    """
    samples_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for idx, label in enumerate(CLASSES):
        for i in range(per_class):
            name = f"{label}_{i + 1}.jpg"
            generate_image(label, seed=SAMPLE_SEEDS[label][i]).save(samples_dir / name, quality=90)
            written.append(name)
    return written


def train(args: argparse.Namespace) -> dict:
    set_seed(args.seed)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    torch.set_num_threads(args.threads)
    started = time.perf_counter()

    print(f"Generating synthetic dataset: {args.per_class}/class x {len(CLASSES)} classes ...")
    samples = make_samples(args.per_class, seed=args.seed)
    train_s, val_s, test_s = stratified_split(samples, seed=args.seed)
    train_ds = SyntheticDefectDataset(train_s, train_transforms())
    val_ds = SyntheticDefectDataset(val_s, eval_transforms())
    test_ds = SyntheticDefectDataset(test_s, eval_transforms())
    print(f"Split: train={len(train_ds)} val={len(val_ds)} test={len(test_ds)}")

    train_loader = DataLoader(train_ds, batch_size=args.batch_size, shuffle=True)
    val_loader = DataLoader(val_ds, batch_size=64)
    test_loader = DataLoader(test_ds, batch_size=64)

    model, model_info = build_model(pretrained=not args.no_pretrained)
    param_info = freeze_for_transfer(model, trainable_feature_blocks=args.trainable_blocks)
    model_info.update(param_info)
    print(f"Model: {model_info}")

    model.to(device)
    optimizer = torch.optim.AdamW(
        [p for p in model.parameters() if p.requires_grad], lr=args.lr, weight_decay=1e-4
    )
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=args.epochs)
    criterion = nn.CrossEntropyLoss(label_smoothing=0.05)

    history, best_val_f1, best_state = [], -1.0, None
    for epoch in range(1, args.epochs + 1):
        model.train()
        # Frozen backbone blocks should stay in eval mode so their
        # BatchNorm statistics (from ImageNet) are not overwritten.
        blocks = list(model.features.children())
        for block in blocks[: len(blocks) - args.trainable_blocks]:
            block.eval()
        loss_sum, seen = 0.0, 0
        for x, y in train_loader:
            x, y = x.to(device), y.to(device)
            optimizer.zero_grad()
            loss = criterion(model(x), y)
            loss.backward()
            optimizer.step()
            loss_sum += loss.item() * len(y)
            seen += len(y)
        scheduler.step()
        y_true, y_pred, val_loss = evaluate(model, val_loader, device)
        val_acc = accuracy_score(y_true, y_pred)
        val_f1 = f1_score(y_true, y_pred, average="macro", zero_division=0)
        history.append({"epoch": epoch, "train_loss": round(loss_sum / seen, 4),
                        "val_loss": round(val_loss, 4), "val_accuracy": round(val_acc, 4),
                        "val_macro_f1": round(val_f1, 4)})
        print(f"epoch {epoch}/{args.epochs} train_loss={loss_sum / seen:.4f} "
              f"val_loss={val_loss:.4f} val_acc={val_acc:.4f} val_macro_f1={val_f1:.4f}")
        if val_f1 > best_val_f1:
            best_val_f1, best_state = val_f1, copy.deepcopy(model.state_dict())

    if best_state is not None:
        model.load_state_dict(best_state)
    y_true, y_pred, test_loss = evaluate(model, test_loader, device)
    report = classification_report(y_true, y_pred, target_names=CLASSES, output_dict=True, zero_division=0)
    training_seconds = round(time.perf_counter() - started, 1)

    artifacts = ML_DIR / "artifacts"
    artifacts.mkdir(exist_ok=True)
    save_checkpoint(str(artifacts / "model.pt"), model, model_info)
    sample_files = export_samples(ML_DIR / "samples")

    metrics = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "dataset": {
            "type": "synthetic (programmatically rendered with PIL/NumPy, seeded)",
            "honesty_note": "No real solar-panel images and no public dataset were used. "
                            "Metrics describe performance on held-out synthetic images only.",
            "classes": CLASSES,
            "per_class": args.per_class,
            "total_images": len(samples),
            "image_size": IMAGE_SIZE,
            "split": {"train": len(train_ds), "val": len(val_ds), "test": len(test_ds)},
            "seed": args.seed,
        },
        "model": model_info,
        "training": {
            "epochs": args.epochs, "batch_size": args.batch_size, "lr": args.lr,
            "optimizer": "AdamW (wd=1e-4), cosine schedule, label_smoothing=0.05",
            "augmentation": "h/v flip, affine (18deg/translate/scale), colour jitter, random erasing",
            "device": device, "torch_version": torch.__version__,
            "training_seconds": training_seconds,
            "checkpoint_selection": "best val macro-F1; test evaluated once",
            "history": history,
        },
        "test_metrics": {
            "loss": round(test_loss, 4),
            "accuracy": round(accuracy_score(y_true, y_pred), 4),
            "macro_f1": round(f1_score(y_true, y_pred, average="macro", zero_division=0), 4),
            "weighted_f1": round(f1_score(y_true, y_pred, average="weighted", zero_division=0), 4),
            "per_class": {label: {k: round(report[label][k], 4) if isinstance(report[label][k], float)
                                   else report[label][k]
                                   for k in ("precision", "recall", "f1-score", "support")}
                          for label in CLASSES},
            "confusion_matrix": {"labels": CLASSES, "matrix": confusion_matrix(y_true, y_pred).tolist()},
        },
        "sample_images": sample_files,
    }
    for path in (ML_DIR / "metrics.json", artifacts / "metrics.json"):
        path.write_text(json.dumps(metrics, indent=2) + "\n")
    print(json.dumps(metrics["test_metrics"], indent=2))
    print(f"Saved {artifacts / 'model.pt'} and metrics.json in {training_seconds}s")
    return metrics


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--epochs", type=int, default=8)
    parser.add_argument("--per-class", type=int, default=500)
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--lr", type=float, default=3e-4)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--trainable-blocks", type=int, default=4)
    parser.add_argument("--no-pretrained", action="store_true", help="train from scratch")
    train(parser.parse_args())


if __name__ == "__main__":
    main()
