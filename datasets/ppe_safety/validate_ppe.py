"""Validation & per-class metric evaluation for trained 4-PPE / 9-class YOLO weights."""
from __future__ import annotations

import argparse
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate PPE YOLO weights (precision, recall, mAP50, mAP50-95 per class).")
    parser.add_argument("--weights", type=str, required=True, help="Path to trained best.pt")
    parser.add_argument("--data", type=str, default=str(Path(__file__).with_name("data.yaml")))
    parser.add_argument("--split", type=str, default="test", choices=["val", "test"])
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--device", type=str, default="cpu")
    args = parser.parse_args()

    from ultralytics import YOLO

    model = YOLO(args.weights)
    metrics = model.val(data=args.data, split=args.split, imgsz=args.imgsz, device=args.device)
    print("\nOverall Metrics:")
    print(f"  mAP50:     {metrics.box.map50:.4f}")
    print(f"  mAP50-95:  {metrics.box.map:.4f}")
    print(f"  Precision: {metrics.box.mp:.4f}")
    print(f"  Recall:    {metrics.box.mr:.4f}")

    names = metrics.names
    print("\nPer-Class Metrics:")
    for idx, cls_idx in enumerate(metrics.box.ap_class_index):
        cls_name = names[int(cls_idx)]
        p, r, ap50, ap = metrics.box.class_result(idx)
        print(f"  {cls_name:28s} P={p:.4f}  R={r:.4f}  mAP50={ap50:.4f}  mAP50-95={ap:.4f}")


if __name__ == "__main__":
    main()
