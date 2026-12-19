# Worker Safety Custom Dataset Preparation

This directory prepares the Ultralytics YOLO format layout for training a custom Worker Safety AI detector covering all 6 target classes:

| Class ID | Name | Notes |
| --- | --- | --- |
| `0` | `person` | Supported by pretrained COCO `yolov8n.pt` |
| `1` | `helmet` | **Requires custom training** |
| `2` | `safety_vest` | **Requires custom training** |
| `3` | `machinery` | **Requires custom training** |
| `4` | `fire` | **Requires custom training** |
| `5` | `smoke` | **Requires custom training** |

> No synthetic or fake training data is included here. Populate these folders with real, consented, properly licensed images.

## 1. Directory Layout

```text
datasets/worker_safety/
├── data.yaml
├── train.py
├── validate.py
├── images/
│   ├── train/
│   ├── val/
│   └── test/
└── labels/
    ├── train/
    ├── val/
    └── test/
```

## 2. Collect & Annotate Images

1. Gather industrial / PPE / workshop images covering varied lighting, angles, and distances.
2. Recommended split: **70% train / 20% val / 10% test**.
3. Annotate bounding boxes using tools such as **Roboflow**, **CVAT**, or **LabelImg**, exporting in **YOLO TXT format**.
4. Each label file shares the image basename (e.g. `frame_001.jpg` ↔ `frame_001.txt`), with one line per box:

   ```text
   <class_id> <x_center> <y_center> <width> <height>
   ```

   All coordinates are normalized to `[0, 1]`.

## 3. Train & Validate

From `backend/` (with the virtual environment activated):

```powershell
.\.venv\Scripts\python.exe ..\datasets\worker_safety\train.py `
  --base-model yolov8n.pt --epochs 50 --imgsz 640 --device cpu
```

For GPU training, pass `--device 0`.

Validate the resulting `best.pt`:

```powershell
.\.venv\Scripts\python.exe ..\datasets\worker_safety\validate.py `
  --weights runs\worker_safety\custom_exp\weights\best.pt
```

## 4. Load Custom Weights into Backend

Set `YOLO_MODEL_PATH` inside `backend/.env`:

```env
YOLO_MODEL_PATH=D:/WokerSafty AI/backend/runs/worker_safety/custom_exp/weights/best.pt
YOLO_DEVICE=cpu
YOLO_CONF_THRESHOLD=0.25
YOLO_IMG_SIZE=416
```

Restart the FastAPI backend. The UI will automatically inspect `GET /api/vision/model-info` and update the **Supported vs Unsupported Classes** panel in Live Monitoring.
