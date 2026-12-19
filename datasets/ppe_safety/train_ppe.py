"""Reproducible training script for the dedicated 4-PPE / 9-class YOLO model.

Classes (see data.yaml):
  0: person
  1: safety_helmet       2: no_helmet
  3: safety_gloves       4: no_gloves
  5: safety_shoes        6: no_safety_shoes
  7: reflective_safety_jacket  8: no_reflective_jacket

Populate datasets/ppe_safety/images/* and labels/* with verified licensed images first.
"""
from __future__ import annotations

import argparse
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description="Train custom 9-class industrial PPE YOLO weights.")
    parser.add_argument("--data", type=str, default=str(Path(__file__).with_name("data.yaml")))
    parser.add_argument("--base-model", type=str, default="yolov8s.pt")
    parser.add_argument("--epochs", type=int, default=80)
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--batch", type=int, default=16)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--device", type=str, default="cpu", help="'cpu' or GPU index like '0'")
    parser.add_argument("--project", type=str, default=str(Path(__file__).with_name("runs")))
    parser.add_argument("--name", type=str, default="ppe_9class_exp")
    args = parser.parse_args()

    from ultralytics import YOLO

    model = YOLO(args.base_model)
    model.train(
        data=args.data,
        epochs=args.epochs,
        imgsz=args.imgsz,
        batch=args.batch,
        seed=args.seed,
        deterministic=True,
        device=args.device,
        project=args.project,
        name=args.name,
    )


if __name__ == "__main__":
    main()
