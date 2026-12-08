"""Export finished labels for training: COCO JSON, YOLO, and attribute crops + CSV."""
from __future__ import annotations

import csv
import json
import random
import shutil
from pathlib import Path

from PySide6.QtGui import QImage

from .storage import AGES, GAZES, GENDERS, Workspace

BODY_CAT = 1
FACE_CAT = 2


def _clip(box, w, h):
    x, y, bw, bh = box
    x0, y0 = max(0.0, x), max(0.0, y)
    x1, y1 = min(float(w), x + bw), min(float(h), y + bh)
    if x1 <= x0 or y1 <= y0:
        return None
    return [x0, y0, x1 - x0, y1 - y0]


def export_coco(ws: Workspace, out_dir: Path) -> Path:
    labels = ws.all_labels(only_complete=True)
    images, anns = [], []
    ann_id = 1
    for img_id, lab in enumerate(labels, start=1):
        images.append({
            "id": img_id, "file_name": lab.image, "width": lab.width,
            "height": lab.height, "labeler": lab.labeler, "no_person": lab.no_person,
        })
        for pid, p in enumerate(lab.persons, start=1):
            attrs = {"gender": p.gender, "age": p.age, "gaze": p.gaze, "person_id": pid}
            for cat, box in ((BODY_CAT, p.body), (FACE_CAT, p.face)):
                if not box:
                    continue
                b = _clip(box, lab.width, lab.height)
                if not b:
                    continue
                anns.append({
                    "id": ann_id, "image_id": img_id, "category_id": cat,
                    "bbox": [round(v, 2) for v in b], "area": round(b[2] * b[3], 2),
                    "iscrowd": 0, "attributes": attrs,
                })
                ann_id += 1
    coco = {
        "info": {"description": "Person / face dataset with gender, age, gaze"},
        "categories": [
            {"id": BODY_CAT, "name": "person"},
            {"id": FACE_CAT, "name": "face"},
        ],
        "attribute_values": {"gender": GENDERS, "age": AGES, "gaze": GAZES},
        "images": images,
        "annotations": anns,
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "annotations_coco.json"
    path.write_text(json.dumps(coco, indent=2), encoding="utf-8")
    return path


def export_yolo(ws: Workspace, out_dir: Path, val_ratio: float = 0.2, seed: int = 42) -> Path:
    """YOLO detection dataset: class 0 = person (body), class 1 = face."""
    labels = ws.all_labels(only_complete=True)
    rnd = random.Random(seed)
    rnd.shuffle(labels)
    n_val = int(len(labels) * val_ratio)
    root = out_dir / "yolo"
    for split in ("train", "val"):
        (root / "images" / split).mkdir(parents=True, exist_ok=True)
        (root / "labels" / split).mkdir(parents=True, exist_ok=True)
    for i, lab in enumerate(labels):
        split = "val" if i < n_val else "train"
        shutil.copy2(ws.image_path(lab.image), root / "images" / split / lab.image)
        lines = []
        for p in lab.persons:
            for cls, box in ((0, p.body), (1, p.face)):
                if not box:
                    continue
                b = _clip(box, lab.width, lab.height)
                if not b or not lab.width or not lab.height:
                    continue
                cx = (b[0] + b[2] / 2) / lab.width
                cy = (b[1] + b[3] / 2) / lab.height
                lines.append(f"{cls} {cx:.6f} {cy:.6f} {b[2] / lab.width:.6f} {b[3] / lab.height:.6f}")
        stem = Path(lab.image).stem
        (root / "labels" / split / f"{stem}.txt").write_text("\n".join(lines), encoding="utf-8")
    (root / "data.yaml").write_text(
        f"path: {root.resolve()}\ntrain: images/train\nval: images/val\n"
        "names:\n  0: person\n  1: face\n",
        encoding="utf-8",
    )
    return root


def export_crops(ws: Workspace, out_dir: Path) -> Path:
    """Cropped body and face images plus a CSV of gender / age / gaze for classifiers."""
    labels = ws.all_labels(only_complete=True)
    root = out_dir / "crops"
    (root / "body").mkdir(parents=True, exist_ok=True)
    (root / "face").mkdir(parents=True, exist_ok=True)
    rows = []
    for lab in labels:
        if not lab.persons:
            continue
        img = QImage(str(ws.image_path(lab.image)))
        if img.isNull():
            continue
        stem = Path(lab.image).stem
        for pid, p in enumerate(lab.persons, start=1):
            row = {"image": lab.image, "person_id": pid, "labeler": lab.labeler,
                   "gender": p.gender, "age": p.age, "gaze": p.gaze,
                   "body_crop": "", "face_crop": ""}
            for kind, box in (("body", p.body), ("face", p.face)):
                if not box:
                    continue
                b = _clip(box, img.width(), img.height())
                if not b:
                    continue
                crop = img.copy(int(b[0]), int(b[1]), max(1, int(b[2])), max(1, int(b[3])))
                rel = f"{kind}/{stem}_p{pid}.jpg"
                crop.save(str(root / rel), "JPG", 95)
                row[f"{kind}_crop"] = rel
            rows.append(row)
    with open(root / "attributes.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["image", "person_id", "labeler", "gender", "age",
                                          "gaze", "body_crop", "face_crop"])
        w.writeheader()
        w.writerows(rows)
    return root


def export_all(ws: Workspace, out_dir: str | Path) -> dict:
    out_dir = Path(out_dir)
    return {
        "coco": export_coco(ws, out_dir),
        "yolo": export_yolo(ws, out_dir),
        "crops": export_crops(ws, out_dir),
        "count": len(ws.all_labels(only_complete=True)),
    }
