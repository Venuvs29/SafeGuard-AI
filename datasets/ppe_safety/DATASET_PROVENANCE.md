# PPE Dataset Provenance, Licensing & Hard-Negative Guide

> **Current status in repository:** **NO images, annotations, or trained PPE weights are bundled or downloaded.**
> All metrics will remain unreported (`pending` / `model_unavailable`) until a verified dataset is populated, trained, and evaluated on held-out real test images.

## Target 9-Class Taxonomy (`data.yaml`)
| ID | Class Name | Description |
|---|---|---|
| 0 | `person` | Worker / human body |
| 1 | `safety_helmet` | Industrial hard hat (ANSI Z89.1 / EN 397 style) |
| 2 | `no_helmet` | Bare head / non-hard-hat (cap, hair) |
| 3 | `safety_gloves` | Industrial protective work gloves |
| 4 | `no_gloves` | Clearly visible bare hands without gloves |
| 5 | `safety_shoes` | Industrial safety boots / steel-toe footwear |
| 6 | `no_safety_shoes` | Visible ordinary shoes, sneakers, sandals, or barefoot |
| 7 | `reflective_safety_jacket` | High-visibility fluorescent jacket/vest with reflective strips |
| 8 | `no_reflective_jacket` | Ordinary clothing / shirts / casual jackets on torso |

## Legally Usable Public Dataset Candidates (Verify License Before Use!)
1. **SH17 (Safety Helmet & 17-class Industrial PPE Dataset)** — peer-reviewed industrial PPE dataset covering hard hats, gloves, shoes, safety vests, and body parts. Check repository license before commercial use.
2. **Construction Site Safety (Roboflow Universe)** — CC BY 4.0 subsets containing `Hardhat`, `NO-Hardhat`, `Safety Vest`, `NO-Safety Vest`, `Person` (requires supplementing with gloves & safety shoes!).
3. **Hard Hat Workers Dataset (Northeastern Univ. / Kaggle)** — CC0 / public research subsets for `helmet` vs `head` hard-negative training.
4. **Pictor-PPE** — Academic multi-class PPE dataset (verify citation/non-commercial terms before deployment).

## Preventing False Positives (Required Hard Negatives)
To meet SafeGuard AI's acceptance criteria, include labeled negative/distractor images in `train`, `val`, and `test`:
- **Motorcycle / bicycle / sports helmets** → DO NOT label as `safety_helmet` (label as background or `no_helmet` depending on policy).
- **Ordinary sneakers, loafers, sandals** → label as `no_safety_shoes` (never `safety_shoes`).
- **Plain yellow/orange shirts, hoodies, casual jackets without reflective strips** → label as `no_reflective_jacket` (never `reflective_safety_jacket`).
- **Cropped upper-body or occluded workers** → omit `safety_shoes` / `safety_gloves` annotations when the body part is not genuinely visible so the model learns visibility accurately.

## Data-Leakage Prevention
- Split by **source video / camera session / site** (e.g., 70% train / 20% val / 10% test), **never** randomly splitting adjacent frames from the same video across train and test!
- Run duplicate/perceptual-hash checks before training.

## Training & Evaluation Commands (Run with GPU Recommended)
```powershell
cd "D:\WokerSafty AI\backend"
.\.venv\Scripts\python.exe ..\datasets\ppe_safety\train_ppe.py `
  --base-model yolov8s.pt --epochs 80 --imgsz 640 --batch 16 --seed 42 --device 0

.\.venv\Scripts\python.exe ..\datasets\ppe_safety\validate_ppe.py `
  --weights ..\datasets\ppe_safety\runs\ppe_9class_exp\weights\best.pt
```
Then configure `backend/.env`:
```env
PPE_MODEL_PATH=D:/WokerSafty AI/datasets/ppe_safety/runs/ppe_9class_exp/weights/best.pt
PPE_CONF_THRESHOLD=0.35
PPE_CONFIRM_FRAMES=3
PPE_INFERENCE_EVERY_N_FRAMES=1
```
