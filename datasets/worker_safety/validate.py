"""Validation script for custom Worker Safety AI YOLO weights."""
from __future__ import annotations

import argparse
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate a trained YOLO safety model.")
    parser.add_argument("--weights", type=str, required=True, help="Path to trained best.pt weights")
    parser.add_argument("--data", type=str, default=str(Path(__file__).with_name("data.yaml")))
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--device", type=str, default="cpu")
    args = parser.parse_args()

    from ultralytics import YOLO

    model = YOLO(args.weights)
    metrics = model.val(data=args.data, imgsz=args.imgsz, device=args.device)
    print("Model classes:", model.names)
    print("mAP50:", getattr(metrics.box, "map50", None))
    print("mAP50-95:", getattr(metrics.box, "map", None))


if __name__ == "__main__":
    main()
