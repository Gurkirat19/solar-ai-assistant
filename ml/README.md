# Solar AI Assistant — ML Defect Classifier

PyTorch transfer-learning image classifier that is the ML inference
component of the **Solar AI Assistant** platform. It classifies a solar
panel image and returns a Grad-CAM saliency overlay showing where the
model looked.

Classes (names match the `api/` service contract in
`api/app/detector.py` and `api/app/severity.py`):

| Label | Meaning |
|---|---|
| `clean` | healthy panel, no defect |
| `dust` | soiling — dust/dirt patches dulling the cells |
| `crack` | cell/glass crack |
| `hotspot` | localised hot area (simulated visible glow) |

> **Honesty note:** the training data is **synthetic** — panel images
> rendered programmatically with PIL/NumPy (dark-blue cell grid, busbars,
> aluminium frame, glare, lighting variation, and simulated
> dust/cracks/hotspot glow of varying severity). No real panel
> photography, thermal imagery, or public dataset were used; real
> hotspots are normally found with thermal cameras, and this model has
> never seen one. Metrics below are on held-out synthetic images and say
> nothing about performance on a real solar plant. See
> [MODEL_CARD.md](MODEL_CARD.md).


## Relation to the original repo's YOLO detector

This classifier **complements** the YOLOv8 panel detector in Gurkirat's
original public repo (`github.com/Gurkirat19/solar-ai-assistant`,
`backend/ai/yolo_detector.py` + `yolov8n.pt`, alongside rooftop analysis,
energy/solar prediction, and weather modules). The intended pipeline is
two-stage: **YOLO finds/localises panels** in a rooftop or drone image,
then **this MobileNetV2 classifier diagnoses the defect** on each cropped
panel (`clean`/`dust`/`crack`/`hotspot`) with a Grad-CAM overlay. Detection
answers "where are the panels?"; classification answers "what is wrong
with this panel?" — neither replaces the other.

## Results (real run, seed 42)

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

See [metrics.json](metrics.json) for the full run record: per-class
precision/recall/F1, confusion matrix, training history, parameter
counts, and whether pretrained weights actually loaded.

## Python API (used by the FastAPI service in `api/`)

```python
from ml import load_model, predict, model_info

load_model()                    # once at startup; loads artifacts/model.pt
result = predict(image_bytes)   # bytes of a JPEG/PNG
# {
#   "label": "crack",
#   "confidence": 0.93,
#   "class_probs": {"clean": 0.01, "dust": 0.02, "crack": 0.93, "hotspot": 0.04},
#   "saliency_png_base64": "<Grad-CAM overlay PNG>",
#   "latency_ms": 41.2,
#   ...
# }
```

`predict(..., explain=False)` skips Grad-CAM for lower latency.
Invalid bytes raise `ml.InvalidImageError`; missing weights raise
`ml.ModelNotLoadedError` with the retrain command. The api's
`MlDetector` wraps exactly this contract, with a labelled heuristic
stub as fallback when weights are unavailable.

An optional FastAPI router is also included:

```python
from ml.router import router
app.include_router(router, prefix="/api/ml")   # GET /health, POST /predict
```

## Layout

| Path | What |
|---|---|
| `data.py` | Seeded synthetic panel dataset generator + stratified split |
| `model.py` | MobileNetV2 transfer learning, transforms, checkpoint I/O |
| `gradcam.py` | Grad-CAM hooks + heatmap overlay (no extra deps) |
| `inference.py` | `load_model()` / `predict()` public API, thread-safe |
| `router.py` | Optional FastAPI router (`/health`, `/predict`) |
| `train.py` | Training + evaluation, writes `metrics.json` |
| `artifacts/model.pt` | Trained weights (MobileNetV2, ~9 MB) |
| `samples/` | Curated illustrative synthetic examples per class (seeds outside training; not evaluation data) |
| `tests/` | pytest suite (data, Grad-CAM, inference contract, router) |

## Run it

```bash
cd solar-ai-assistant
python -m venv .venv && source .venv/bin/activate
pip install -r ml/requirements.txt        # CPU-only torch

python -m ml.train                        # retrain (CPU, a few minutes)
python -m pytest ml/tests -q              # tests
python - <<'PY'
from ml import predict
print(predict(open("ml/samples/crack_1.jpg", "rb").read())["label"])
PY
```

Configuration (optional, see `.env.example`): `SOLAR_ML_MODEL_PATH`,
`SOLAR_ML_MAX_IMAGE_MB`.

## Design choices

- **MobileNetV2 over ResNet18:** 2.23M params, ~9 MB checkpoint, fast CPU
  inference — right-sized for a free-tier container alongside the api
  and gateway. Early blocks frozen; last 4 feature blocks + head
  fine-tuned.
- **Synthetic data, labelled as such:** real labelled panel-defect
  datasets are licence-gated, thermal, or large; a seeded generator
  keeps the project reproducible end-to-end and the metrics honest.
  Nuisance variation (cell tint, glare, dust specks in every class,
  faint/partial defects, blur) prevents trivial cues.
- **Grad-CAM implemented directly:** hooks on the last conv block; the
  mechanism is ~40 lines and unit-tested, instead of a black-box
  dependency.
- **Checkpoint selection on val, test touched once** — recorded in
  `metrics.json`.
- **Class names follow the api contract** (`clean`/`dust`/`crack`/
  `hotspot`) so the severity policy and agent need no label mapping.
