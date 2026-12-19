# Dedicated PPE Detection Dataset (Step 4.2)

This dataset directory prepares a **separate 2-class YOLO model** strictly for:
- `0`: `helmet`
- `1`: `safety_vest`

Keeping this separate preserves the working pretrained `yolov8n.pt` person detector + ByteTrack tracking pipeline.

> **What Is Currently Missing:**
> No PPE dataset images, YOLO `.txt` annotation files, or trained PPE `.pt` weights currently exist in `D:\WokerSafty AI`. Until you populate this directory and train/provide `best.pt`, the backend and UI honestly report **`PPE model pending`** and return zero fake PPE detections.

## Directory Structure

```text
datasets/ppe_safety/
├── data.yaml
├── train_ppe.py
├── validate_ppe.py
├── images/
│   ├── train/
│   ├── val/
│   └── test/
└── labels/
    ├── train/
    ├── val/
    └── test/
```

## Preparation Steps

1. Collect real, licensed industrial/construction/workshop images containing **helmets (hard hats)** and **high-visibility safety vests** across varied lighting, camera angles, and occlusions (include negative examples of workers without PPE too).
2. Split **70% train / 20% val / 10% test**.
3. Annotate boxes in **YOLO TXT format** (`0` = `helmet`, `1` = `safety_vest`):
   ```text
   <class_id> <x_center> <y_center> <width> <height>
   ```
4. Train from `backend/` using the virtual environment:
   ```powershell
   .\.venv\Scripts\python.exe ..\datasets\ppe_safety\train_ppe.py `
     --base-model yolov8n.pt --epochs 60 --imgsz 640 --device cpu
   ```
   *(Pass `--device 0` if a CUDA GPU is available.)*
5. Validate your trained model:
   ```powershell
   .\.venv\Scripts\python.exe ..\datasets\ppe_safety\validate_ppe.py `
     --weights ..\datasets\ppe_safety\runs\ppe_exp\weights\best.pt
   ```
6. Configure `backend/.env`:
   ```env
   PPE_MODEL_PATH=D:/WokerSafty AI/datasets/ppe_safety/runs/ppe_exp/weights/best.pt
   PPE_CONF_THRESHOLD=0.35
   PPE_IMG_SIZE=416
   ```
7. Restart FastAPI. The backend automatically inspects `model.names` via `GET /api/ppe/model-info` and switches Live Monitoring from **`PPE model pending`** to **`PPE model loaded`** only if `helmet` and/or `safety_vest` are genuinely present.
