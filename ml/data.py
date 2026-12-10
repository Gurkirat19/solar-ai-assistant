"""Programmatically generated synthetic solar-panel defect dataset.

Honesty note: every image is rendered with PIL/NumPy — a photovoltaic
panel texture (dark-blue cells, busbar grid, aluminium frame, glare and
lighting variation) with simulated defects drawn on top. There is no
real panel photography, thermal imagery, or public dataset behind the
metrics. The generator is seeded and deterministic so a training run can
be repeated exactly, and it includes nuisance variation (cell tint, glare
streaks, dust specks present in every class, vignetting, faint defects)
so the classifier cannot rely on one trivial cue.

Class names match the Solar AI Assistant api contract
(``api/app/detector.py`` / ``severity.py``):
``clean`` = healthy panel, ``dust`` = soiling, ``crack``, ``hotspot``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

try:  # generator stays usable without torch installed
    from torch.utils.data import Dataset
except ImportError:  # pragma: no cover
    Dataset = object  # type: ignore[assignment,misc]

CLASSES = ["clean", "dust", "crack", "hotspot"]
IMAGE_SIZE = 128


def _base_panel(rng: np.random.Generator, size: int) -> Image.Image:
    """PV panel: cell grid with per-cell tint, busbars, frame, glare."""
    # Deep-blue polycrystalline/monocrystalline tints.
    tint = rng.choice(
        [
            np.array([24, 42, 92], dtype=np.float32),
            np.array([18, 34, 78], dtype=np.float32),
            np.array([32, 54, 104], dtype=np.float32),
            np.array([22, 48, 84], dtype=np.float32),
        ]
    ) * rng.uniform(0.85, 1.18)

    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    # Low-frequency unevenness (soiling-free panels still vary).
    small = rng.normal(0, 1, (9, 9)).astype(np.float32)
    blotch = np.asarray(
        Image.fromarray(((small - small.min()) / (np.ptp(small) + 1e-6) * 255).astype(np.uint8))
        .resize((size, size), Image.BICUBIC),
        dtype=np.float32,
    )
    blotch = (blotch / 255.0 - 0.5) * rng.uniform(8, 22)

    # Directional sunlight gradient + vignette.
    angle = rng.uniform(0, 2 * math.pi)
    gradient = ((xx * math.cos(angle) + yy * math.sin(angle)) / size - 0.5) * rng.uniform(10, 34)
    dist = np.sqrt((xx - size / 2) ** 2 + (yy - size / 2) ** 2) / (size * 0.72)
    vignette = -np.clip(dist - 0.55, 0, None) ** 2 * rng.uniform(10, 30)

    img = tint[None, None, :] + (blotch + gradient + vignette)[:, :, None]

    # Cells: 4x4 or 6x4 grid, each cell a slightly different tint.
    cols = int(rng.choice([4, 4, 6]))
    rows = int(rng.choice([4, 6]))
    cell_w, cell_h = size / cols, size / rows
    for r in range(rows):
        for c in range(cols):
            shade = rng.uniform(-9, 11)
            img[int(r * cell_h):int((r + 1) * cell_h), int(c * cell_w):int((c + 1) * cell_w)] += shade
    img += rng.normal(0, rng.uniform(1.5, 4.0), (size, size, 1))  # sensor noise
    panel = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8), "RGB")
    draw = ImageDraw.Draw(panel, "RGBA")

    # Cell gaps (pale) and thin vertical busbars inside each cell.
    gap = (196, 204, 214, 200)
    for c in range(cols + 1):
        x = min(size - 1, round(c * cell_w))
        draw.line([(x, 0), (x, size)], fill=gap, width=2)
    for r in range(rows + 1):
        y = min(size - 1, round(r * cell_h))
        draw.line([(0, y), (size, y)], fill=gap, width=2)
    for c in range(cols):
        for frac in (0.33, 0.66):
            x = (c + frac) * cell_w
            draw.line([(x, 0), (x, size)], fill=(170, 182, 198, 110), width=1)

    # Aluminium frame border.
    frame_w = int(rng.choice([3, 4, 5]))
    frame = (168, 174, 180, 255)
    for i in range(frame_w):
        draw.rectangle([i, i, size - 1 - i, size - 1 - i], outline=frame)

    # Glare streak present on healthy panels too (a distractor).
    if rng.random() < 0.6:
        gx = rng.uniform(0, size)
        draw.polygon(
            [(gx, 0), (gx + rng.uniform(10, 34), 0), (gx - rng.uniform(6, 26), size), (gx - 34, size)],
            fill=(235, 242, 250, int(rng.uniform(14, 42))),
        )
    return panel


def _add_specks(img: Image.Image, rng: np.random.Generator) -> None:
    """A few dust specks in every class — presence alone is not the label."""
    draw = ImageDraw.Draw(img, "RGBA")
    for _ in range(int(rng.integers(3, 18))):
        x, y = rng.uniform(4, img.width - 4, 2)
        r = rng.uniform(0.6, 2.0)
        shade = int(rng.uniform(120, 220))
        draw.ellipse([x - r, y - r, x + r, y + r], fill=(shade, shade - 12, shade - 40, int(rng.uniform(35, 100))))


def _draw_dust(img: Image.Image, rng: np.random.Generator, severity: float) -> None:
    """Soiling: irregular tan/brown patches + streaks dulling the cells."""
    size = img.width
    mask = Image.new("L", (size, size), 0)
    mdraw = ImageDraw.Draw(mask)
    for _ in range(int(rng.integers(2, 6))):
        cx, cy = rng.uniform(14, size - 14, 2)
        base_r = rng.uniform(12, 34) * (0.55 + 0.45 * severity)
        for _ in range(int(rng.integers(6, 14))):
            ox, oy = rng.normal(0, base_r * 0.5, 2)
            r = base_r * rng.uniform(0.35, 0.85)
            mdraw.ellipse([cx + ox - r, cy + oy - r * 0.7, cx + ox + r, cy + oy + r * 0.7], fill=255)
    # Rain-run streaks dragging dirt downward.
    for _ in range(int(rng.integers(0, 5))):
        x = rng.uniform(8, size - 8)
        mdraw.line([(x, rng.uniform(0, 40)), (x + rng.normal(0, 4), rng.uniform(70, size))],
                   fill=200, width=int(rng.choice([3, 5, 7])))
    mask = mask.filter(ImageFilter.GaussianBlur(radius=rng.uniform(2.5, 5.5)))

    colour = rng.choice(
        [np.array([168, 138, 96]), np.array([148, 120, 84]), np.array([182, 156, 116])]
    ).astype(np.float32)
    dirt = Image.new("RGB", (size, size), tuple(colour.astype(int)))
    arr = np.asarray(dirt).astype(np.float32) + rng.normal(0, 12, (size, size, 1))
    dirt = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
    img.paste(dirt, (0, 0), mask.point(lambda v: int(v * (0.34 + 0.5 * severity))))


def _draw_crack(img: Image.Image, rng: np.random.Generator, severity: float) -> None:
    """Cell crack: jagged branching pale line (light scattering in glass)."""
    draw = ImageDraw.Draw(img, "RGBA")
    size = img.width
    alpha = int(130 + 125 * severity)

    def walk(x: float, y: float, angle: float, steps: int, width: int) -> None:
        points = [(x, y)]
        for _ in range(steps):
            angle += rng.normal(0, 0.45)
            step = rng.uniform(4, 10)
            x += step * math.cos(angle)
            y += step * math.sin(angle)
            points.append((x, y))
            if width > 1 and rng.random() < 0.12:
                walk(x, y, angle + rng.choice([-1, 1]) * rng.uniform(0.5, 1.1), steps // 3, 1)
        draw.line([(px + 1, py + 1) for px, py in points], fill=(12, 16, 28, alpha // 2), width=width)
        draw.line(points, fill=(232, 238, 246, alpha), width=width, joint="curve")

    x, y = rng.uniform(10, size - 10, 2)
    walk(x, y, rng.uniform(0, 2 * math.pi), int(rng.integers(9, 20)), int(rng.choice([1, 2, 2])))


def _draw_hotspot(img: Image.Image, rng: np.random.Generator, severity: float) -> None:
    """Hotspot: localised bright orange/yellow glow with a hot core.

    Real hotspots are found with thermal cameras; this renders the
    visible-glow simulation used for the demo and says so in the docs.
    """
    size = img.width
    cx, cy = rng.uniform(22, size - 22, 2)
    radius = rng.uniform(11, 26) * (0.6 + 0.4 * severity)
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    dist = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2)
    falloff = np.clip(1 - dist / (radius * 1.9), 0, None) ** 1.6
    base = np.asarray(img).astype(np.float32)
    # Colour ramp: deep orange edge -> yellow -> near-white core.
    glow = np.stack(
        [
            255 * np.clip(falloff * 1.6, 0, 1),
            190 * np.clip(falloff * 1.25 - 0.12, 0, 1),
            90 * np.clip(falloff - 0.45, 0, 1),
        ],
        axis=2,
    )
    strength = (0.45 + 0.55 * severity) * falloff[:, :, None]
    out = base * (1 - strength) + glow * strength
    # Slightly scorched ring around the hot area.
    ring = np.clip(1 - np.abs(dist - radius * 1.25) / 5.0, 0, None) * 0.35 * severity
    out *= 1 - ring[:, :, None] * 0.6
    img.paste(Image.fromarray(np.clip(out, 0, 255).astype(np.uint8)), (0, 0))


def generate_image(label: str, seed: int, size: int = IMAGE_SIZE) -> Image.Image:
    """Render one deterministic synthetic panel image for ``label``."""
    if label not in CLASSES:
        raise ValueError(f"unknown label {label!r}; expected one of {CLASSES}")
    rng = np.random.default_rng(seed)
    img = _base_panel(rng, size)
    severity = float(rng.uniform(0.3, 1.0))  # some defects are faint on purpose
    if label == "dust":
        _draw_dust(img, rng, severity)
    elif label == "crack":
        _draw_crack(img, rng, severity)
    elif label == "hotspot":
        _draw_hotspot(img, rng, severity)
    # clean: panel + glare only
    _add_specks(img, rng)
    if rng.random() < 0.35:  # slight blur, as from a drone/inspection camera
        img = img.filter(ImageFilter.GaussianBlur(radius=float(rng.uniform(0.4, 1.1))))
    return img


@dataclass(frozen=True)
class Sample:
    label_idx: int
    seed: int


def make_samples(per_class: int, seed: int = 42) -> list[Sample]:
    """Balanced sample list; each sample's image seed derives from ``seed``."""
    samples: list[Sample] = []
    for label_idx in range(len(CLASSES)):
        for i in range(per_class):
            samples.append(Sample(label_idx, seed * 1_000_000 + label_idx * 100_000 + i))
    return samples


def stratified_split(
    samples: list[Sample], seed: int = 42, val_frac: float = 0.15, test_frac: float = 0.15
) -> tuple[list[Sample], list[Sample], list[Sample]]:
    """Stratified train/val/test split, shuffled per class with ``seed``."""
    rng = np.random.default_rng(seed)
    train, val, test = [], [], []
    for label_idx in range(len(CLASSES)):
        group = [s for s in samples if s.label_idx == label_idx]
        order = rng.permutation(len(group))
        n_test = round(len(group) * test_frac)
        n_val = round(len(group) * val_frac)
        shuffled = [group[i] for i in order]
        test += shuffled[:n_test]
        val += shuffled[n_test : n_test + n_val]
        train += shuffled[n_test + n_val :]
    for part in (train, val, test):
        rng.shuffle(part)
    return train, val, test


class SyntheticDefectDataset(Dataset):
    """In-memory dataset; images are rendered once at construction.

    Rendering up front (instead of per epoch) keeps CPU training fast and
    makes every epoch see the same base images, with augmentation providing
    the variation. 2,000 images at 128px is ~98 MB as uint8 arrays.
    """

    def __init__(self, samples: list[Sample], transform=None, size: int = IMAGE_SIZE):
        self.samples = samples
        self.transform = transform
        self.images = [
            np.asarray(generate_image(CLASSES[s.label_idx], s.seed, size)) for s in samples
        ]

    def __len__(self) -> int:
        return len(self.samples)

    def __getitem__(self, idx: int):
        img = Image.fromarray(self.images[idx])
        if self.transform is not None:
            img = self.transform(img)
        return img, self.samples[idx].label_idx
