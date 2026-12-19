"""Dedicated 4-PPE / 9-class YOLO detection, visibility checks, spatial association,
and temporal multi-frame confirmation service.

Target PPE items (4):
  1. safety_helmet (Industrial Safety Helmet / Hard Hat)
  2. safety_gloves (Safety Gloves)
  3. safety_shoes (Safety Shoes / Steel-Toe Boots)
  4. reflective_safety_jacket (Reflective Safety Jacket / High-Visibility Vest)

Full 9-class model taxonomy:
  person,
  safety_helmet, no_helmet,
  safety_gloves, no_gloves,
  safety_shoes, no_safety_shoes,
  reflective_safety_jacket, no_reflective_jacket

Honesty guarantees:
- Never claims PPE detection works unless a trained model exposing real class metadata is loaded.
- Never produces fake detections or fake weights.
- Explicitly rejects non-PPE lookalikes (motorcycle helmets, ordinary shoes, ordinary clothing).
- Never infers a violation when the relevant body region is cropped/occluded/not visible.
- Multi-frame temporal smoothing requires >= `ppe_confirm_frames` violation frames before escalation.
"""
from __future__ import annotations

import io
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from PIL import Image
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.entities import PpeComplianceRecord, PpeDetection

# Legacy 2-class tuple preserved for backward-compatible API fields & existing tests
TARGET_PPE_CLASSES: tuple[str, ...] = ("helmet", "safety_vest")

# Full 4-PPE item set
TARGET_PPE_ITEMS: tuple[str, ...] = (
    "safety_helmet",
    "safety_gloves",
    "safety_shoes",
    "reflective_safety_jacket",
)

# Full 9-class detection taxonomy
REQUIRED_MODEL_CLASSES: tuple[str, ...] = (
    "person",
    "safety_helmet",
    "no_helmet",
    "safety_gloves",
    "no_gloves",
    "safety_shoes",
    "no_safety_shoes",
    "reflective_safety_jacket",
    "no_reflective_jacket",
)

NEGATIVE_CLASS_BY_ITEM: dict[str, str] = {
    "safety_helmet": "no_helmet",
    "safety_gloves": "no_gloves",
    "safety_shoes": "no_safety_shoes",
    "reflective_safety_jacket": "no_reflective_jacket",
}

ITEM_TO_LEGACY: dict[str, str] = {
    "safety_helmet": "helmet",
    "reflective_safety_jacket": "safety_vest",
}

LEGACY_TO_ITEM: dict[str, str] = {
    "helmet": "safety_helmet",
    "safety_vest": "reflective_safety_jacket",
}

# Explicit aliases -> canonical class name (either 4-PPE positive, no_* negative, or person)
PPE_CLASS_ALIASES: dict[str, str] = {
    # Person
    "person": "person",
    "worker": "person",
    # 1. Industrial Safety Helmet (Hard Hat)
    "safety_helmet": "safety_helmet",
    "safety-helmet": "safety_helmet",
    "industrial_helmet": "safety_helmet",
    "helmet": "safety_helmet",
    "hardhat": "safety_helmet",
    "hard_hat": "safety_helmet",
    "hard-hat": "safety_helmet",
    "no_helmet": "no_helmet",
    "no-helmet": "no_helmet",
    "without_helmet": "no_helmet",
    "no_hardhat": "no_helmet",
    "no-hardhat": "no_helmet",
    "head": "no_helmet",
    # 2. Safety Gloves
    "safety_gloves": "safety_gloves",
    "safety-gloves": "safety_gloves",
    "gloves": "safety_gloves",
    "glove": "safety_gloves",
    "work_gloves": "safety_gloves",
    "no_gloves": "no_gloves",
    "no-gloves": "no_gloves",
    "without_gloves": "no_gloves",
    "bare_hand": "no_gloves",
    "bare_hands": "no_gloves",
    # 3. Safety Shoes
    "safety_shoes": "safety_shoes",
    "safety-shoes": "safety_shoes",
    "shoes": "safety_shoes", 
    "safety_boots": "safety_shoes",
    "steel_toe_boots": "safety_shoes",
    "steel_toe_shoes": "safety_shoes",
    "ppe_shoes": "safety_shoes",
    "no_safety_shoes": "no_safety_shoes",
    "no-safety-shoes": "no_safety_shoes",
    "no_shoes": "no_safety_shoes",
    "without_safety_shoes": "no_safety_shoes",
    "barefoot": "no_safety_shoes",
    # 4. Reflective Safety Jacket / High-Visibility Vest
    "reflective_safety_jacket": "reflective_safety_jacket",
    "reflective-safety-jacket": "reflective_safety_jacket",
    "reflective_jacket": "reflective_safety_jacket",
    "reflective_vest": "reflective_safety_jacket",
    "hi_vis_vest": "reflective_safety_jacket",
    "hi_vis_jacket": "reflective_safety_jacket",
    "high_visibility_vest": "reflective_safety_jacket",
    "high_visibility_jacket": "reflective_safety_jacket",
    "safety_vest": "reflective_safety_jacket",
    "safety-vest": "reflective_safety_jacket",
    "vest": "reflective_safety_jacket",
    "no_reflective_jacket": "no_reflective_jacket",
    "no-reflective-jacket": "no_reflective_jacket",
    "no_vest": "no_reflective_jacket",
    "no-vest": "no_reflective_jacket",
    "no_safety_vest": "no_reflective_jacket",
    "without_vest": "no_reflective_jacket",
    "without_reflective_jacket": "no_reflective_jacket",
}

# Non-PPE lookalikes that MUST NEVER count as compliant industrial PPE
REJECTED_NON_PPE_CLASSES: frozenset[str] = frozenset(
    {
        "motorcycle_helmet",
        "motorcycle-helmet",
        "bike_helmet",
        "bicycle_helmet",
        "sports_helmet",
        "ordinary_shoes",
        "casual_shoes",
        "sneakers",
        "sandals",
        "flip_flops",
        "slippers",
        "ordinary_clothing",
        "shirt",
        "tshirt",
        "t-shirt",
        "casual_jacket",
        "hoodie",
        "coat",
    }
)


def resolve_canonical_ppe_class(raw_label: str) -> str | None:
    """Map raw model label to canonical 9-class taxonomy, rejecting non-PPE lookalikes."""
    norm = raw_label.strip().lower().replace(" ", "_")
    if norm in REJECTED_NON_PPE_CLASSES:
        return None
    return PPE_CLASS_ALIASES.get(norm)


def _normalize_supported_items(supported_classes: list[str]) -> list[str]:
    """Accept either legacy ('helmet','safety_vest') or 4-PPE canonical names."""
    found: set[str] = set()
    for name in supported_classes:
        n = name.strip().lower()
        if n in TARGET_PPE_ITEMS:
            found.add(n)
        elif n in LEGACY_TO_ITEM:
            found.add(LEGACY_TO_ITEM[n])
    return [item for item in TARGET_PPE_ITEMS if item in found]


@dataclass
class RawPpeDetection:
    ppe_type: str  # legacy ('helmet','safety_vest') OR canonical 4-PPE / no_* class
    raw_class_name: str
    confidence: float
    x1: float
    y1: float
    x2: float
    y2: float


@dataclass
class AssociatedPpeDetection:
    ppe_type: str
    raw_class_name: str
    confidence: float
    bounding_box: dict[str, float]
    track_id: int | None
    association_status: str  # 'matched' | 'uncertain' | 'unassociated'
    association_score: float


@dataclass
class PpeItemAssessment:
    status: str  # 'compliant' | 'violation' | 'uncertain' | 'not_visible' | 'model_unavailable'
    confidence: float | None = None
    visible: bool = True
    confirmed: bool = False
    confirmation_frames: int = 0
    required: bool = True
    reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "confidence": self.confidence,
            "visible": self.visible,
            "confirmed": self.confirmed,
            "confirmation_frames": self.confirmation_frames,
            "required": self.required,
            "reason": self.reason,
        }


@dataclass
class PersonPpeCompliance:
    track_id: int | None
    # Legacy 2-class fields preserved for existing API consumers & Step 4.2 tests
    helmet_status: str  # 'detected' | 'not_detected' | 'uncertain' | 'unavailable'
    safety_vest_status: str
    overall_status: str  # 'compliant' | 'non_compliant' | 'uncertain' | 'unavailable'
    helmet_confidence: float | None
    safety_vest_confidence: float | None
    notes: str
    # Full 4-PPE item breakdown
    gloves_status: str = "model_unavailable"
    shoes_status: str = "model_unavailable"
    reflective_jacket_status: str = "model_unavailable"
    gloves_confidence: float | None = None
    shoes_confidence: float | None = None
    reflective_jacket_confidence: float | None = None
    items: dict[str, dict[str, Any]] = field(default_factory=dict)
    confirmed_violations: list[str] = field(default_factory=list)
    visibility_status: str = "unknown"
    camera_id: int | None = None
    timestamp: str | None = None


def _box_area(x1: float, y1: float, x2: float, y2: float) -> float:
    return max(0.0, x2 - x1) * max(0.0, y2 - y1)


def _intersection_area(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    ix1 = max(a[0], b[0])
    iy1 = max(a[1], b[1])
    ix2 = min(a[2], b[2])
    iy2 = min(a[3], b[3])
    return _box_area(ix1, iy1, ix2, iy2)


def _item_from_det_type(ppe_type: str) -> tuple[str | None, bool]:
    """Return `(canonical_4ppe_item, is_negative)` for any detection class."""
    n = ppe_type.strip().lower()
    if n in LEGACY_TO_ITEM:
        return LEGACY_TO_ITEM[n], False
    if n in TARGET_PPE_ITEMS:
        return n, False
    for item, neg_cls in NEGATIVE_CLASS_BY_ITEM.items():
        if n == neg_cls:
            return item, True
    canon = resolve_canonical_ppe_class(n)
    if canon in TARGET_PPE_ITEMS:
        return canon, False
    for item, neg_cls in NEGATIVE_CLASS_BY_ITEM.items():
        if canon == neg_cls:
            return item, True
    return None, False


def _person_subregion(
    person_bbox: dict[str, float],
    ppe_item: str,
) -> tuple[float, float, float, float]:
    """Anatomical sub-region inside a person bbox for reliable PPE spatial matching."""
    x1 = float(person_bbox["x1"])
    y1 = float(person_bbox["y1"])
    x2 = float(person_bbox["x2"])
    y2 = float(person_bbox["y2"])
    w = max(1.0, x2 - x1)
    h = max(1.0, y2 - y1)
    canonical = LEGACY_TO_ITEM.get(ppe_item, ppe_item)
    if canonical == "safety_helmet":
        # Upper head + slight upward brim margin
        return (x1, max(0.0, y1 - 0.10 * h), x2, y1 + 0.36 * h)
    if canonical == "safety_gloves":
        # Arms / hands envelope (slightly wider than torso)
        return (max(0.0, x1 - 0.12 * w), y1 + 0.25 * h, x2 + 0.12 * w, y1 + 0.80 * h)
    if canonical == "safety_shoes":
        # Lower legs / feet region
        return (x1, y1 + 0.78 * h, x2, y2 + 0.05 * h)
    # Torso region for reflective_safety_jacket / safety_vest
    return (x1, y1 + 0.18 * h, x2, y1 + 0.75 * h)


def is_anatomical_region_visible(
    person_bbox: dict[str, float],
    ppe_item: str,
    frame_width: int | None,
    frame_height: int | None,
) -> tuple[bool, str]:
    """Conservatively determine whether a body region is visible enough to evaluate compliance.

    Returns `(visible, reason)`. When frame dimensions are omitted (legacy unit tests),
    regions are treated as visible.
    """
    if not frame_width or not frame_height:
        return True, ""

    x1 = float(person_bbox["x1"])
    y1 = float(person_bbox["y1"])
    x2 = float(person_bbox["x2"])
    y2 = float(person_bbox["y2"])
    w = max(1.0, x2 - x1)
    h = max(1.0, y2 - y1)
    canonical = LEGACY_TO_ITEM.get(ppe_item, ppe_item)

    if w < 18 or h < 36:
        return False, "Person bounding box too small to evaluate PPE reliably."

    # Clipped top edge hides head/helmet
    if canonical == "safety_helmet" and y1 <= 2.0 and h < frame_height * 0.35:
        return False, "Head region appears clipped at top frame boundary."

    # Feet/shoes cannot be inferred from upper-body crops or bottom-clipped boxes
    if canonical == "safety_shoes":
        if y2 >= frame_height - 4.0 and (h / w) < 2.0:
            return False, "Lower body/feet appear cropped out at bottom frame edge."
        if h < 80:
            return False, "Person box height insufficient to inspect footwear reliably."

    # Hands/gloves cannot be inferred from very narrow/tiny detections
    if canonical == "safety_gloves" and (w < 30 or h < 70):
        return False, "Hand region too small to verify safety gloves reliably."

    return True, ""


def associate_ppe_with_persons(
    ppe_detections: list[RawPpeDetection],
    person_tracks: list[dict[str, Any]],
    supported_classes: list[str],
    min_containment: float | None = None,
    uncertain_margin: float | None = None,
    *,
    supported_model_classes: list[str] | None = None,
    frame_width: int | None = None,
    frame_height: int | None = None,
    camera_id: int | None = None,
    required_items: set[str] | None = None,
    timestamp: str | None = None,
) -> tuple[list[AssociatedPpeDetection], list[PersonPpeCompliance]]:
    """Spatially match 4-PPE positive/negative boxes to tracked persons.

    Explicitly marks:
    - ambiguous multi-person overlaps -> 'uncertain'
    - cropped/tiny/occluded body parts -> 'not_visible' (never a violation!)
    - unsupported classes -> 'model_unavailable'
    """
    settings = get_settings()
    min_c = settings.ppe_assoc_min_containment if min_containment is None else min_containment
    unc_c = settings.ppe_assoc_uncertain_margin if uncertain_margin is None else uncertain_margin

    supported_items = set(_normalize_supported_items(supported_classes))
    model_cls_set = {c.strip().lower() for c in (supported_model_classes or [])}
    req_items = set(TARGET_PPE_ITEMS) if required_items is None else {
        LEGACY_TO_ITEM.get(i.lower(), i.lower()) for i in required_items
    }

    associated: list[AssociatedPpeDetection] = []
    # track_id -> canonical_item -> list[(assoc_status, conf, score, is_negative)]
    matches_by_track: dict[int, dict[str, list[tuple[str, float, float, bool]]]] = {
        int(p["track_id"]): {item: [] for item in TARGET_PPE_ITEMS}
        for p in person_tracks
        if p.get("track_id") is not None
    }

    for det in ppe_detections:
        canonical_item, is_neg = _item_from_det_type(det.ppe_type)
        if canonical_item is None:
            # Rejected lookalike (motorcycle helmet, ordinary shoes, ordinary clothes) -> ignore completely
            continue

        pbox = (det.x1, det.y1, det.x2, det.y2)
        area = _box_area(*pbox)
        candidates: list[tuple[int, float]] = []
        if area > 0:
            for person in person_tracks:
                tid = person.get("track_id")
                if tid is None:
                    continue
                region = _person_subregion(person["bounding_box"], canonical_item)
                inter = _intersection_area(pbox, region)
                containment = inter / area
                if containment >= unc_c:
                    candidates.append((int(tid), round(containment, 4)))

        candidates.sort(key=lambda item: item[1], reverse=True)
        assigned_tid: int | None = None
        assoc_status = "unassociated"
        assoc_score = candidates[0][1] if candidates else 0.0

        if len(candidates) == 1:
            tid, score = candidates[0]
            assigned_tid = tid
            assoc_status = "matched" if score >= min_c else "uncertain"
            matches_by_track[tid][canonical_item].append((assoc_status, det.confidence, score, is_neg))
        elif len(candidates) > 1:
            top_tid, top_score = candidates[0]
            second_score = candidates[1][1]
            assigned_tid = top_tid
            if top_score >= min_c and (top_score - second_score) >= 0.25:
                assoc_status = "matched"
                matches_by_track[top_tid][canonical_item].append(("matched", det.confidence, top_score, is_neg))
            else:
                assoc_status = "uncertain"
                for c_tid, c_score in candidates[:2]:
                    matches_by_track[c_tid][canonical_item].append(("uncertain", det.confidence, c_score, is_neg))

        associated.append(
            AssociatedPpeDetection(
                ppe_type=det.ppe_type,
                raw_class_name=det.raw_class_name,
                confidence=det.confidence,
                bounding_box={
                    "x1": det.x1,
                    "y1": det.y1,
                    "x2": det.x2,
                    "y2": det.y2,
                    "width": round(max(0.0, det.x2 - det.x1), 1),
                    "height": round(max(0.0, det.y2 - det.y1), 1),
                },
                track_id=assigned_tid,
                association_status=assoc_status,
                association_score=assoc_score,
            )
        )

    compliance_list: list[PersonPpeCompliance] = []
    for person in person_tracks:
        tid = person.get("track_id")
        if tid is None:
            continue
        tid_int = int(tid)
        pbbox = person["bounding_box"]

        assessments: dict[str, PpeItemAssessment] = {}
        invisible_count = 0

        for item in TARGET_PPE_ITEMS:
            is_supported = item in supported_items
            is_required = item in req_items
            neg_cls = NEGATIVE_CLASS_BY_ITEM[item]
            has_neg_class = neg_cls in model_cls_set

            if not is_supported:
                assessments[item] = PpeItemAssessment(
                    status="model_unavailable",
                    confidence=None,
                    visible=False,
                    confirmed=False,
                    required=is_required,
                    reason=f"Model does not support '{item}'.",
                )
                continue

            visible, vis_reason = is_anatomical_region_visible(pbbox, item, frame_width, frame_height)
            entries = matches_by_track.get(tid_int, {}).get(item, [])
            pos_matched = [e for e in entries if e[0] == "matched" and not e[3]]
            neg_matched = [e for e in entries if e[0] == "matched" and e[3]]
            uncertain_entries = [e for e in entries if e[0] == "uncertain"]

            if pos_matched and not neg_matched:
                best_conf = round(max(e[1] for e in pos_matched), 4)
                assessments[item] = PpeItemAssessment(
                    status="compliant",
                    confidence=best_conf,
                    visible=True,
                    confirmed=True,
                    required=is_required,
                    reason=f"{item} spatially matched.",
                )
            elif neg_matched and not pos_matched:
                best_conf = round(max(e[1] for e in neg_matched), 4)
                assessments[item] = PpeItemAssessment(
                    status="violation",
                    confidence=best_conf,
                    visible=True,
                    confirmed=False,  # Temporal smoother flips to True after multi-frame confirm
                    required=is_required,
                    reason=f"Explicit '{neg_cls}' detected.",
                )
            elif (pos_matched and neg_matched) or uncertain_entries:
                best_conf = round(max(e[1] for e in entries), 4)
                assessments[item] = PpeItemAssessment(
                    status="uncertain",
                    confidence=best_conf,
                    visible=visible,
                    confirmed=False,
                    required=is_required,
                    reason="Conflicting or ambiguous spatial overlap.",
                )
            elif not visible:
                invisible_count += 1
                assessments[item] = PpeItemAssessment(
                    status="not_visible",
                    confidence=None,
                    visible=False,
                    confirmed=False,
                    required=is_required,
                    reason=vis_reason,
                )
            elif settings.ppe_require_explicit_negative and has_neg_class:
                assessments[item] = PpeItemAssessment(
                    status="uncertain",
                    confidence=None,
                    visible=True,
                    confirmed=False,
                    required=is_required,
                    reason="Neither positive nor explicit negative class detected.",
                )
            else:
                assessments[item] = PpeItemAssessment(
                    status="violation",
                    confidence=None,
                    visible=True,
                    confirmed=False,
                    required=is_required,
                    reason=f"{item} not detected in visible region.",
                )

        # Map to legacy 2-class status strings for full backward compatibility
        def _to_legacy(a: PpeItemAssessment) -> str:
            if a.status == "compliant":
                return "detected"
            if a.status == "violation":
                return "not_detected"
            if a.status == "model_unavailable":
                return "unavailable"
            return "uncertain"

        h_a = assessments["safety_helmet"]
        v_a = assessments["reflective_safety_jacket"]
        g_a = assessments["safety_gloves"]
        s_a = assessments["safety_shoes"]

        supported_list = [assessments[i] for i in TARGET_PPE_ITEMS if i in supported_items and assessments[i].required]
        if not supported_list:
            overall = "unavailable"
            notes = "No required PPE classes are supported by the currently loaded PPE model."
        elif any(a.status == "uncertain" for a in supported_list):
            overall = "uncertain"
            notes = "Spatial overlap between PPE and person bounding box is ambiguous."
        elif any(a.status == "violation" for a in supported_list):
            overall = "non_compliant"
            missing = [
                ITEM_TO_LEGACY.get(i, i)
                for i in TARGET_PPE_ITEMS
                if i in supported_items and assessments[i].required and assessments[i].status == "violation"
            ]
            notes = f"Not detected in spatial region: {', '.join(missing)}."
        elif any(a.status == "not_visible" for a in supported_list):
            overall = "uncertain"
            notes = "One or more PPE regions are occluded or not visible."
        elif all(a.status == "compliant" for a in supported_list):
            # Legacy rule: if caller passed a partial subset (e.g. helmet only), mark uncertain
            if len(supported_items) < 2:
                overall = "uncertain"
                notes = "Only a subset of target PPE classes is supported by the loaded model."
            else:
                overall = "compliant"
                notes = "All supported required PPE classes spatially matched."
        else:
            overall = "uncertain"
            notes = "PPE evaluation inconclusive."

        vis_summary = (
            "all_visible"
            if invisible_count == 0
            else ("partially_visible" if invisible_count < len(supported_items or [1]) else "not_visible")
        )

        compliance_list.append(
            PersonPpeCompliance(
                track_id=tid_int,
                helmet_status=_to_legacy(h_a),
                safety_vest_status=_to_legacy(v_a),
                overall_status=overall,
                helmet_confidence=h_a.confidence,
                safety_vest_confidence=v_a.confidence,
                notes=notes,
                gloves_status=g_a.status,
                shoes_status=s_a.status,
                reflective_jacket_status=v_a.status,
                gloves_confidence=g_a.confidence,
                shoes_confidence=s_a.confidence,
                reflective_jacket_confidence=v_a.confidence,
                items={k: v.to_dict() for k, v in assessments.items()},
                confirmed_violations=[],
                visibility_status=vis_summary,
                camera_id=camera_id,
                timestamp=timestamp,
            )
        )

    return associated, compliance_list


class PpeTemporalSmoother:
    """Multi-frame confirmation window preventing single-frame PPE false alarms."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        # (camera_id, track_id, ppe_item) -> deque[str]
        self._windows: dict[tuple[int, int, str], deque[str]] = {}

    def reset_camera(self, camera_id: int) -> None:
        with self._lock:
            keys = [k for k in self._windows if k[0] == camera_id]
            for k in keys:
                del self._windows[k]

    def update(
        self,
        camera_id: int,
        compliance_list: list[PersonPpeCompliance],
        confirm_frames: int | None = None,
    ) -> list[PersonPpeCompliance]:
        req_frames = max(1, get_settings().ppe_confirm_frames if confirm_frames is None else int(confirm_frames))
        with self._lock:
            for comp in compliance_list:
                if comp.track_id is None:
                    continue
                confirmed: list[str] = []
                for item in TARGET_PPE_ITEMS:
                    entry = comp.items.get(item)
                    if not entry:
                        continue
                    key = (camera_id, comp.track_id, item)
                    dq = self._windows.get(key)
                    if dq is None or dq.maxlen != req_frames:
                        dq = deque(maxlen=req_frames)
                        self._windows[key] = dq
                    dq.append(str(entry["status"]))

                    viol_count = sum(1 for st in dq if st == "violation")
                    entry["confirmation_frames"] = viol_count
                    if entry["status"] == "violation" and entry.get("required", True) and entry.get("visible", True):
                        if viol_count >= req_frames:
                            entry["confirmed"] = True
                            confirmed.append(item)
                        else:
                            entry["confirmed"] = False
                    elif entry["status"] == "compliant":
                        entry["confirmed"] = True
                    else:
                        entry["confirmed"] = False
                comp.confirmed_violations = confirmed
        return compliance_list


class PpeDetectionService:
    """Manages an optional separate custom-trained 4-PPE / 9-class YOLO model."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._model: Any = None
        self._model_path: str | None = None
        self._device: str = "cpu"
        self._status: str = "pending"  # 'loaded' | 'pending' | 'unavailable'
        self._model_classes: list[str] = []
        self._supported_classes: list[str] = []  # legacy ('helmet','safety_vest')
        self._unsupported_classes: list[str] = list(TARGET_PPE_CLASSES)
        self._supported_items: list[str] = []  # 4-PPE canonical names
        self._unsupported_items: list[str] = list(TARGET_PPE_ITEMS)
        self._supported_model_classes: list[str] = []  # canonical 9-class names
        self._unsupported_model_classes: list[str] = list(REQUIRED_MODEL_CLASSES)
        self._error: str | None = None
        self._last_event_write: dict[tuple[int, int], float] = {}
        self.smoother = PpeTemporalSmoother()

    def reset_camera(self, camera_id: int) -> None:
        """Clear temporal smoothing and persistence cooldowns for a stopped/reset camera."""
        self.smoother.reset_camera(camera_id)
        with self._lock:
            keys = [k for k in self._last_event_write if k[0] == camera_id]
            for k in keys:
                del self._last_event_write[k]

    def _compute_support(
        self, names: dict[int, str] | list[str]
    ) -> tuple[list[str], list[str], list[str], list[str], list[str], list[str], list[str]]:
        raw_names = [str(v) for v in (names.values() if isinstance(names, dict) else names)]
        found_model_cls: set[str] = set()
        for raw in raw_names:
            canonical = resolve_canonical_ppe_class(raw)
            if canonical in REQUIRED_MODEL_CLASSES:
                found_model_cls.add(canonical)
        supported_model = [c for c in REQUIRED_MODEL_CLASSES if c in found_model_cls]
        unsupported_model = [c for c in REQUIRED_MODEL_CLASSES if c not in found_model_cls]
        supported_items = [item for item in TARGET_PPE_ITEMS if item in found_model_cls]
        unsupported_items = [item for item in TARGET_PPE_ITEMS if item not in found_model_cls]
        supported_legacy = [
            ITEM_TO_LEGACY[item] for item in supported_items if item in ITEM_TO_LEGACY
        ]
        unsupported_legacy = [c for c in TARGET_PPE_CLASSES if c not in supported_legacy]
        return (
            raw_names,
            supported_legacy,
            unsupported_legacy,
            supported_items,
            unsupported_items,
            supported_model,
            unsupported_model,
        )

    def _reset_to_pending(self, reason: str | None = None) -> None:
        self._model = None
        self._status = "pending"
        self._model_classes = []
        self._supported_classes = []
        self._unsupported_classes = list(TARGET_PPE_CLASSES)
        self._supported_items = []
        self._unsupported_items = list(TARGET_PPE_ITEMS)
        self._supported_model_classes = []
        self._unsupported_model_classes = list(REQUIRED_MODEL_CLASSES)
        self._error = reason

    def ensure_loaded(self, force_reload: bool = False) -> bool:
        settings = get_settings()
        configured_path = (settings.ppe_model_path or "").strip()
        device = (settings.ppe_device or settings.yolo_device or "cpu").strip()

        with self._lock:
            if not configured_path:
                self._model_path = None
                self._device = device
                self._reset_to_pending(
                    "PPE_MODEL_PATH is not configured. Provide a trained PPE YOLO model (.pt) exposing "
                    "safety_helmet, safety_gloves, safety_shoes, and/or reflective_safety_jacket."
                )
                return False

            if not force_reload and self._model is not None and self._model_path == configured_path:
                return len(self._supported_items) > 0

            self._model_path = configured_path
            self._device = device
            path_obj = Path(configured_path)
            if not path_obj.exists():
                self._reset_to_pending(f"PPE model file not found at: {configured_path}")
                self._status = "unavailable"
                return False

            try:
                from ultralytics import YOLO

                model = YOLO(str(path_obj))
                names = getattr(model, "names", {})
                (
                    raw_names,
                    sup_leg,
                    unsup_leg,
                    sup_items,
                    unsup_items,
                    sup_model,
                    unsup_model,
                ) = self._compute_support(names)
                self._model = model
                self._model_classes = raw_names
                self._supported_classes = sup_leg
                self._unsupported_classes = unsup_leg
                self._supported_items = sup_items
                self._unsupported_items = unsup_items
                self._supported_model_classes = sup_model
                self._unsupported_model_classes = unsup_model
                if not sup_items:
                    self._status = "unavailable"
                    self._error = (
                        f"Loaded model '{path_obj.name}' does not contain any supported industrial PPE classes "
                        f"({', '.join(TARGET_PPE_ITEMS)}) in its class metadata."
                    )
                    return False
                self._status = "loaded"
                self._error = None
                return True
            except Exception as exc:
                self._reset_to_pending(f"{type(exc).__name__}: {exc}")
                self._status = "unavailable"
                return False

    def get_model_info(self, load_if_needed: bool = False) -> dict[str, Any]:
        settings = get_settings()
        if load_if_needed:
            self.ensure_loaded()
        else:
            configured = (settings.ppe_model_path or "").strip()
            with self._lock:
                if not configured and self._model is None:
                    self._reset_to_pending(
                        "PPE_MODEL_PATH is not configured. Provide a trained PPE YOLO model (.pt) exposing "
                        "safety_helmet, safety_gloves, safety_shoes, and/or reflective_safety_jacket."
                    )
        with self._lock:
            return {
                "status": self._status,
                "loaded": self._model is not None and self._status == "loaded",
                "model_path": self._model_path,
                "device": self._device,
                "img_size": settings.ppe_img_size,
                "conf_threshold": settings.ppe_conf_threshold,
                "confirm_frames": settings.ppe_confirm_frames,
                "target_ppe_classes": list(TARGET_PPE_CLASSES),
                "target_ppe_items": list(TARGET_PPE_ITEMS),
                "required_model_classes": list(REQUIRED_MODEL_CLASSES),
                "model_classes": list(self._model_classes),
                "supported_ppe_classes": list(self._supported_classes),
                "unsupported_ppe_classes": list(self._unsupported_classes),
                "supported_ppe_items": list(self._supported_items),
                "unsupported_ppe_items": list(self._unsupported_items),
                "supported_model_classes": list(self._supported_model_classes),
                "unsupported_model_classes": list(self._unsupported_model_classes),
                "helmet_supported": "safety_helmet" in self._supported_items,
                "safety_vest_supported": "reflective_safety_jacket" in self._supported_items,
                "safety_helmet_supported": "safety_helmet" in self._supported_items,
                "safety_gloves_supported": "safety_gloves" in self._supported_items,
                "safety_shoes_supported": "safety_shoes" in self._supported_items,
                "reflective_safety_jacket_supported": "reflective_safety_jacket" in self._supported_items,
                "rejected_non_ppe_classes": sorted(REJECTED_NON_PPE_CLASSES),
                "assoc_min_containment": settings.ppe_assoc_min_containment,
                "assoc_uncertain_margin": settings.ppe_assoc_uncertain_margin,
                "error": self._error,
            }

    def infer_image_bytes(
        self,
        image_bytes: bytes,
        conf_threshold: float | None = None,
    ) -> tuple[list[RawPpeDetection], int, int, float]:
        image = Image.open(io.BytesIO(image_bytes)).convert("RGB")
        return self.infer_pil_image(image, conf_threshold=conf_threshold)

    def infer_pil_image(
        self,
        image: Image.Image,
        conf_threshold: float | None = None,
    ) -> tuple[list[RawPpeDetection], int, int, float]:
        ready = self.ensure_loaded()
        if not ready or self._model is None:
            raise RuntimeError(self._error or f"PPE model is {self._status}.")

        settings = get_settings()
        conf = settings.ppe_conf_threshold if conf_threshold is None else float(conf_threshold)
        width, height = image.size
        start = time.perf_counter()

        with self._lock:
            results = self._model.predict(
                source=image,
                conf=conf,
                imgsz=settings.ppe_img_size,
                device=self._device,
                verbose=False,
            )
            model_names = getattr(self._model, "names", {})

        elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)
        detections: list[RawPpeDetection] = []
        if results:
            res = results[0]
            names = getattr(res, "names", model_names)
            boxes = getattr(res, "boxes", None)
            if boxes is not None and len(boxes) > 0:
                for xyxy, score, cls_idx in zip(
                    boxes.xyxy.tolist(), boxes.conf.tolist(), boxes.cls.tolist()
                ):
                    raw_label = str(
                        names.get(int(cls_idx), cls_idx)
                        if isinstance(names, dict)
                        else names[int(cls_idx)]
                    )
                    canonical = resolve_canonical_ppe_class(raw_label)
                    if canonical is None or canonical == "person":
                        continue
                    x1, y1, x2, y2 = [float(v) for v in xyxy]
                    detections.append(
                        RawPpeDetection(
                            ppe_type=canonical,
                            raw_class_name=raw_label,
                            confidence=round(float(score), 4),
                            x1=round(x1, 1),
                            y1=round(y1, 1),
                            x2=round(x2, 1),
                            y2=round(y2, 1),
                        )
                    )
        return detections, width, height, elapsed_ms

    def persist_results(
        self,
        db: Session,
        camera_id: int,
        session_id: str | None,
        associated: list[AssociatedPpeDetection],
        compliance: list[PersonPpeCompliance],
        now: datetime | None = None,
    ) -> tuple[int, int]:
        """Persist PPE detections & throttled 4-PPE compliance snapshots."""
        ts = now or datetime.now(timezone.utc)
        mono_now = time.monotonic()
        cooldown = max(1.0, get_settings().ppe_compliance_event_cooldown_seconds)
        det_saved = 0
        comp_saved = 0

        for det in associated:
            db.add(
                PpeDetection(
                    camera_id=camera_id,
                    track_id=det.track_id,
                    worker_id=None,
                    ppe_type=det.ppe_type,
                    confidence=det.confidence,
                    bounding_box=det.bounding_box,
                    association_status=det.association_status,
                    association_score=det.association_score,
                    detected_at=ts,
                )
            )
            det_saved += 1

        for comp in compliance:
            if comp.track_id is None or comp.overall_status == "unavailable":
                continue
            key = (camera_id, comp.track_id)
            with self._lock:
                last_write = self._last_event_write.get(key, 0.0)
                if (mono_now - last_write) < cooldown:
                    continue
                self._last_event_write[key] = mono_now
            db.add(
                PpeComplianceRecord(
                    camera_id=camera_id,
                    session_id=session_id,
                    track_id=comp.track_id,
                    worker_id=None,
                    helmet_status=comp.helmet_status,
                    safety_vest_status=comp.safety_vest_status,
                    overall_status=comp.overall_status,
                    confidence_summary={
                        "helmet_confidence": comp.helmet_confidence,
                        "safety_vest_confidence": comp.safety_vest_confidence,
                        "gloves_status": comp.gloves_status,
                        "gloves_confidence": comp.gloves_confidence,
                        "shoes_status": comp.shoes_status,
                        "shoes_confidence": comp.shoes_confidence,
                        "reflective_jacket_status": comp.reflective_jacket_status,
                        "reflective_jacket_confidence": comp.reflective_jacket_confidence,
                        "items": comp.items,
                        "confirmed_violations": comp.confirmed_violations,
                        "visibility_status": comp.visibility_status,
                        "notes": comp.notes,
                    },
                    model_name=self._model_path,
                    evaluated_at=ts,
                )
            )
            comp_saved += 1

        return det_saved, comp_saved


ppe_service = PpeDetectionService()
