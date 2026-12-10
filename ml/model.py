"""MobileNetV2 transfer-learning classifier (CPU-friendly)."""

from __future__ import annotations

import torch
from torch import nn
from torchvision import models, transforms

from .data import CLASSES, IMAGE_SIZE

# ImageNet statistics: the backbone was pretrained with these.
IMAGENET_MEAN = [0.485, 0.456, 0.406]
IMAGENET_STD = [0.229, 0.224, 0.225]


def train_transforms() -> transforms.Compose:
    return transforms.Compose(
        [
            transforms.RandomHorizontalFlip(),
            transforms.RandomVerticalFlip(),
            transforms.RandomAffine(degrees=18, translate=(0.06, 0.06), scale=(0.9, 1.1), fill=150),
            transforms.ColorJitter(brightness=0.22, contrast=0.22, saturation=0.15, hue=0.03),
            transforms.ToTensor(),
            transforms.Normalize(IMAGENET_MEAN, IMAGENET_STD),
            transforms.RandomErasing(p=0.15, scale=(0.02, 0.08)),
        ]
    )


def eval_transforms() -> transforms.Compose:
    return transforms.Compose(
        [transforms.Resize((IMAGE_SIZE, IMAGE_SIZE)), transforms.ToTensor(),
         transforms.Normalize(IMAGENET_MEAN, IMAGENET_STD)]
    )


def build_model(num_classes: int = len(CLASSES), pretrained: bool = True) -> tuple[nn.Module, dict]:
    """Build MobileNetV2 with a new classification head.

    Returns ``(model, info)`` where ``info`` records honestly whether
    ImageNet-pretrained weights were actually loaded. If the download is
    unavailable the model falls back to random initialisation and says so,
    rather than silently claiming transfer learning happened.
    """
    info: dict = {"architecture": "mobilenet_v2", "pretrained_requested": pretrained,
                  "pretrained_loaded": False, "weights": None}
    weights = None
    if pretrained:
        try:
            weights = models.MobileNet_V2_Weights.IMAGENET1K_V1
            model = models.mobilenet_v2(weights=weights)
            info["pretrained_loaded"] = True
            info["weights"] = "MobileNet_V2_Weights.IMAGENET1K_V1"
        except Exception as exc:  # offline / blocked download
            info["pretrained_error"] = f"{type(exc).__name__}: {exc}"[:300]
            model = models.mobilenet_v2(weights=None)
    else:
        model = models.mobilenet_v2(weights=None)

    in_features = model.classifier[1].in_features
    model.classifier[1] = nn.Linear(in_features, num_classes)
    return model, info


def freeze_for_transfer(model: nn.Module, trainable_feature_blocks: int = 4) -> dict:
    """Freeze early feature blocks; train the last blocks + head.

    Returns parameter counts so the model card can state exactly what was
    fine-tuned.
    """
    blocks = list(model.features.children())
    cutoff = len(blocks) - trainable_feature_blocks
    for i, block in enumerate(blocks):
        for param in block.parameters():
            param.requires_grad = i >= cutoff
    for param in model.classifier.parameters():
        param.requires_grad = True
    total = sum(p.numel() for p in model.parameters())
    trainable = sum(p.numel() for p in model.parameters() if p.requires_grad)
    return {"total_params": total, "trainable_params": trainable,
            "trainable_feature_blocks": trainable_feature_blocks}


def save_checkpoint(path: str, model: nn.Module, info: dict) -> None:
    torch.save(
        {"state_dict": model.state_dict(), "classes": CLASSES,
         "image_size": IMAGE_SIZE, "model_info": info},
        path,
    )


def load_checkpoint(path: str, device: str = "cpu") -> tuple[nn.Module, dict]:
    checkpoint = torch.load(path, map_location=device, weights_only=True)
    model, _ = build_model(num_classes=len(checkpoint["classes"]), pretrained=False)
    model.load_state_dict(checkpoint["state_dict"])
    model.to(device).eval()
    return model, checkpoint
