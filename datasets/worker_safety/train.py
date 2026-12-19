"""Training script for custom Worker Safety AI YOLO model (Step 3).

No fake dataset is bundled. Populate datasets/worker_safety/images/* and labels/*
with real annotated images before running this script.
"""
from __future__ import annotations

import argparse
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description="Train a custom Ultralytics YOLO safety model.")
    parser.add_argument("--data", type=str, default=str(Path(__file__).with_name("data.yaml")))
    parser.add_argument("--base-model", type=str, default="yolov8n.pt")
    parser.add_argument("--epochs", type=int, default=50)
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--batch", type=int, default=16)
    parser.add_argument("--device", type=str, default="cpu", help="'cpu' or GPU index like '0'")
    parser.add_argument("--project", type=str, default="runs/worker_safety")
    parser.add_argument("--name", type=str, default="custom_exp")
    args = parser.parse_args()

    from ultralytics import YOLO

    model = YOLO(args.base_model)
    model.train(
        data=args.data,
        epochs=args.epochs,
        imgsz=args.imgsz,
        batch=args.batch,
        device=args.device,
        project=args.project,
        name=args.name,
    )


if __name__ == "__main__":
    main()
