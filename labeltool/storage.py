"""Workspace storage: image pool, per-labeler batches and per-image label files.

Layout of a workspace folder (can live on a shared drive):

    workspace/
      images/                 the image pool (admin imports here)
      assignments/<name>.json which images each labeler was given
      labels/<image>.json     one label file per image
"""
from __future__ import annotations

import json
import os
import re
import shutil
import time
from dataclasses import dataclass, field, asdict
from pathlib import Path

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
BATCH_SIZE = 100

GENDERS = ["male", "female", "other", "cant_tell"]
AGES = ["child", "teen", "young_adult", "adult", "senior", "cant_tell"]
GAZES = ["toward", "away", "cant_tell"]

GENDER_LABELS = {"male": "Male", "female": "Female", "other": "Other", "cant_tell": "Can't tell"}
AGE_LABELS = {
    "child": "Child (0–12)",
    "teen": "Teen (13–19)",
    "young_adult": "Young adult (20–35)",
    "adult": "Adult (36–55)",
    "senior": "Senior (55+)",
    "cant_tell": "Can't tell",
}
GAZE_LABELS = {"toward": "Toward camera/screen", "away": "Away", "cant_tell": "Can't tell"}


@dataclass
class Person:
    body: list[float] | None = None  # [x, y, w, h] in image pixels
    face: list[float] | None = None
    gender: str | None = None
    age: str | None = None
    gaze: str | None = None

    def is_complete(self) -> bool:
        return bool(self.body and self.gender and self.age and self.gaze)


@dataclass
class ImageLabel:
    image: str
    width: int = 0
    height: int = 0
    labeler: str = ""
    no_person: bool = False
    persons: list[Person] = field(default_factory=list)
    updated: float = 0.0

    def is_complete(self) -> bool:
        if self.no_person:
            return not self.persons
        return bool(self.persons) and all(p.is_complete() for p in self.persons)

    def to_json(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_json(d: dict) -> "ImageLabel":
        persons = [Person(**p) for p in d.get("persons", [])]
        return ImageLabel(
            image=d["image"],
            width=d.get("width", 0),
            height=d.get("height", 0),
            labeler=d.get("labeler", ""),
            no_person=d.get("no_person", False),
            persons=persons,
            updated=d.get("updated", 0.0),
        )


def safe_name(name: str) -> str:
    """Labeler name -> file-safe key (case-insensitive)."""
    key = re.sub(r"[^a-z0-9_-]+", "_", name.strip().lower()).strip("_")
    return key or "unnamed"


def _copy_without_rotation_tag(src: Path, dst: Path) -> bool:
    """If the file has an EXIF rotation tag, save the pixels as stored, without the tag.

    The app shows and labels the stored pixels. Training tools that obey the tag would
    otherwise rotate the image and the boxes would no longer line up.
    Returns False when there is no tag (the caller copies the file as is).
    """
    from PySide6.QtGui import QImage, QImageIOHandler, QImageReader

    reader = QImageReader(str(src))
    if reader.transformation() == QImageIOHandler.Transformation.TransformationNone:
        return False
    reader.setAutoTransform(False)
    img = reader.read()
    if img.isNull():
        return False
    return img.save(str(dst), None, 95)  # format from the file extension


def _atomic_write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, path)


class Workspace:
    def __init__(self, root: str | Path):
        self.root = Path(root)
        self.images_dir = self.root / "images"
        self.assign_dir = self.root / "assignments"
        self.labels_dir = self.root / "labels"
        for d in (self.images_dir, self.assign_dir, self.labels_dir):
            d.mkdir(parents=True, exist_ok=True)

    # ---------- image pool ----------
    def all_images(self) -> list[str]:
        return sorted(
            p.name for p in self.images_dir.iterdir()
            if p.is_file() and p.suffix.lower() in IMAGE_EXTS
        )

    def image_path(self, name: str) -> Path:
        return self.images_dir / name

    def import_images(self, src_dir: str | Path) -> int:
        """Copy images (recursively) from src_dir into the pool. Returns count copied."""
        src_dir = Path(src_dir)
        existing = set(self.all_images())
        count = 0
        for p in sorted(src_dir.rglob("*")):
            if not p.is_file() or p.suffix.lower() not in IMAGE_EXTS:
                continue
            name = p.name
            stem, ext = p.stem, p.suffix.lower()
            i = 1
            while name in existing:
                name = f"{stem}_{i}{ext}"
                i += 1
            if not _copy_without_rotation_tag(p, self.images_dir / name):
                shutil.copy2(p, self.images_dir / name)
            existing.add(name)
            count += 1
        return count

    # ---------- assignments ----------
    def _assign_path(self, labeler: str) -> Path:
        return self.assign_dir / f"{safe_name(labeler)}.json"

    def labelers(self) -> list[dict]:
        out = []
        for p in sorted(self.assign_dir.glob("*.json")):
            try:
                out.append(json.loads(p.read_text(encoding="utf-8")))
            except (OSError, json.JSONDecodeError):
                continue
        return out

    def assigned_images(self) -> set[str]:
        s: set[str] = set()
        for a in self.labelers():
            for b in a.get("batches", []):
                s.update(b.get("images", []))
        return s

    def get_assignment(self, labeler: str) -> dict:
        p = self._assign_path(labeler)
        if p.exists():
            return json.loads(p.read_text(encoding="utf-8"))
        return {"name": labeler.strip(), "batches": []}

    def current_batch(self, labeler: str) -> list[str] | None:
        """The labeler's newest unfinished batch, or None."""
        a = self.get_assignment(labeler)
        for b in reversed(a["batches"]):
            imgs = b["images"]
            if not all(self.is_done(i) for i in imgs):
                return imgs
        return None

    def latest_batch(self, labeler: str) -> list[str] | None:
        a = self.get_assignment(labeler)
        return a["batches"][-1]["images"] if a["batches"] else None

    def unassigned_count(self) -> int:
        return len(set(self.all_images()) - self.assigned_images())

    def new_batch(self, labeler: str, size: int = BATCH_SIZE) -> list[str]:
        """Give the labeler `size` images nobody has been given yet."""
        taken = self.assigned_images()
        free = [i for i in self.all_images() if i not in taken][:size]
        if not free:
            return []
        a = self.get_assignment(labeler)
        a["name"] = a.get("name") or labeler.strip()
        a["batches"].append({"created": time.time(), "images": free})
        _atomic_write_json(self._assign_path(labeler), a)
        return free

    # ---------- labels ----------
    def _label_path(self, image: str) -> Path:
        return self.labels_dir / f"{image}.json"

    def load_label(self, image: str) -> ImageLabel:
        p = self._label_path(image)
        if p.exists():
            try:
                return ImageLabel.from_json(json.loads(p.read_text(encoding="utf-8")))
            except (OSError, json.JSONDecodeError, KeyError, TypeError):
                pass
        return ImageLabel(image=image)

    def save_label(self, label: ImageLabel) -> None:
        label.updated = time.time()
        _atomic_write_json(self._label_path(label.image), label.to_json())

    def is_done(self, image: str) -> bool:
        p = self._label_path(image)
        return p.exists() and self.load_label(image).is_complete()

    def all_labels(self, only_complete: bool = True) -> list[ImageLabel]:
        out = []
        for p in sorted(self.labels_dir.glob("*.json")):
            try:
                lab = ImageLabel.from_json(json.loads(p.read_text(encoding="utf-8")))
            except (OSError, json.JSONDecodeError, KeyError, TypeError):
                continue
            if not only_complete or lab.is_complete():
                out.append(lab)
        return out
