# Model Card — Solar Panel Defect Classifier

## Model
- **Architecture:** MobileNetV2 (torchvision), classification head replaced
  with a 4-way linear layer. ImageNet-pretrained weights (`MobileNet_V2_Weights.IMAGENET1K_V1`) were downloaded and loaded for the recorded run; last 4 feature blocks + head fine-tuned (1,531,204 of 2,228,996 params).
- **Input:** RGB panel image, resized to 128×128, ImageNet normalisation.
- **Output:** `clean` (healthy) / `dust` (soiling) / `crack` / `hotspot`
  probabilities, plus a Grad-CAM saliency overlay for the predicted class.
- **Weights:** `artifacts/model.pt` (state dict + class list + training info).

## Intended use
ML component of the Solar AI Assistant portfolio platform: demonstrates
transfer learning, evaluation discipline, explainability, and a clean
inference API feeding a severity policy and support agent. **Not**
validated for, and must not be used for, real plant O&M or safety
decisions.

## Relation to YOLO panel detection
Complements the YOLOv8 detector (`backend/ai/yolo_detector.py`,
`yolov8n.pt`) in the original `Gurkirat19/solar-ai-assistant` repo:
YOLO localises panels, this classifier diagnoses the defect on a panel
crop. It is not a detector and does no localisation itself.

## Training data (synthetic — read this)
All images are **programmatically rendered** with PIL/NumPy (`data.py`,
seed 42): dark-blue PV cell grids with busbars, aluminium frame, glare
streaks and lighting/vignette variation; soiling as irregular tan
patches with rain-run streaks, cracks as jagged branching pale lines,
hotspots as a simulated orange/yellow glow with a scorched ring.
Severity is randomised, so some defects are faint or partially out of
frame, and every class contains a few dust specks. 500 images/class
(2,000 total), stratified 70/15/15 train/val/test split. No real panel
photographs, no thermal images, no public dataset.

## Training
AdamW (lr 3e-4, weight decay 1e-4), cosine schedule, label smoothing 0.05,
batch 32, augmentation: flips, affine, colour jitter, random erasing.
Early feature blocks frozen (BatchNorm kept in eval mode); last 4 blocks +
head fine-tuned. Checkpoint selected by best val macro-F1; test set
evaluated once. Full history in `metrics.json`.

## Evaluation (held-out synthetic test split)
Held-out synthetic test split (n=300, 75/class), checkpoint selected on val:

- **Accuracy 0.9333 · macro-F1 0.9333 · weighted-F1 0.9333 · loss 0.1746**
- ImageNet-pretrained MobileNetV2 weights **were actually loaded**
  (`MobileNet_V2_Weights.IMAGENET1K_V1`); 1,531,204 of
  2,228,996 params fine-tuned.
- Training wall time 638s on this CPU-throttled
  VM (includes dataset rendering and the one-time pretrained-weights download).
- Main confusion is `clean` <-> `crack` (faint/small cracks vs glare and cell
  grid lines); `dust` and `hotspot` were perfectly separated on this synthetic test.

| class | precision | recall | F1 | support |
|---|---|---|---|---|
| clean | 0.887 | 0.840 | 0.863 | 75 |
| dust | 1.000 | 1.000 | 1.000 | 75 |
| crack | 0.848 | 0.893 | 0.870 | 75 |
| hotspot | 1.000 | 1.000 | 1.000 | 75 |

Confusion matrix:

| true \ pred | clean | dust | crack | hotspot |
|---|---|---|---|---|
| clean | 63 | 0 | 12 | 0 |
| dust | 0 | 75 | 0 | 0 |
| crack | 8 | 0 | 67 | 0 |
| hotspot | 0 | 0 | 0 | 75 |


## Limitations
- Synthetic-to-real gap is unmeasured and likely large: real panels,
  soiling, cracks, cameras, and sunlight differ from the renderer.
- Hotspots in reality are a thermal phenomenon; the simulated visible
  glow does not transfer to RGB photos of real hotspots.
- Single-label classification only — no localisation (bounding boxes /
  segmentation), no physical-damage or "unknown defect" class; an
  unfamiliar defect will be forced into one of the four classes,
  possibly confidently. (Physical damage was left out to keep the label
  set identical to the api severity-policy contract.)
- Confidence is a softmax score, not a calibrated probability.
- Grad-CAM is a coarse (4×4 feature map upscaled) explanation; it shows
  roughly where the model looked, not proof of correct reasoning.

## Next steps with real data
Fine-tune on licensed real imagery (e.g. EL/thermal panel datasets),
add physical-damage and unknown classes, calibrate confidence
(temperature scaling), and evaluate per-plant/per-lighting slices
before any deployment claim.
