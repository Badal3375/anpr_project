"""Licence-plate detection + OCR built on OpenCV.

Pipeline
--------
1. Resize the photo to a working width.
2. Find plate-shaped regions with two complementary methods
   (edge/contour search and a morphological "dark text on light plate" search).
3. De-duplicate the regions, straighten each one with a perspective warp.
4. OCR every region (Tesseract or EasyOCR) using a few pre-processing variants.
5. Score each reading by OCR confidence, plate-format validity and region
   geometry and keep the best one.

Everything here is classical computer vision, so it runs on a CPU without
model downloads. Swap in a trained detector (e.g. YOLO) inside
``find_candidates`` if you need higher accuracy on hard footage.
"""
from __future__ import annotations

import logging
import shutil
import threading
from dataclasses import dataclass
from typing import Optional

import cv2
import numpy as np
from django.conf import settings

from anpr.utils import (
    PLATE_CHARS,
    fix_indian_format,
    is_valid_format,
    normalize_plate,
)

log = logging.getLogger(__name__)

WORK_WIDTH = 1000          # px; larger images are scaled down to this width
MIN_AREA_FRAC = 0.0015     # plate must cover at least 0.15 % of the image
MAX_AREA_FRAC = 0.35
MAX_CANDIDATES = 6


# --------------------------------------------------------------------------
# Data classes
# --------------------------------------------------------------------------
@dataclass
class Candidate:
    box: np.ndarray                      # 4x2 float32, working-image coordinates
    geom_score: float
    method: str
    crop: Optional[np.ndarray] = None
    text: str = ""
    ocr_conf: float = 0.0
    valid: bool = False
    final_score: float = 0.0


@dataclass
class DetectionResult:
    plate_text: str = ""
    confidence: float = 0.0
    detected: bool = False
    valid_format: bool = False
    box: Optional[list] = None           # 4 [x, y] points in working-image coordinates
    annotated: Optional[np.ndarray] = None
    candidates: int = 0
    message: str = ""


# --------------------------------------------------------------------------
# Geometry helpers
# --------------------------------------------------------------------------
def order_points(pts) -> np.ndarray:
    """Return points ordered top-left, top-right, bottom-right, bottom-left."""
    pts = np.asarray(pts, dtype="float32")
    s = pts.sum(axis=1)
    d = np.diff(pts, axis=1).ravel()
    return np.array([pts[np.argmin(s)], pts[np.argmin(d)], pts[np.argmax(s)], pts[np.argmax(d)]], dtype="float32")


def scale_box(box: np.ndarray, factor: float) -> np.ndarray:
    centre = box.mean(axis=0)
    return (centre + (box - centre) * factor).astype("float32")


def warp_plate(img: np.ndarray, box: np.ndarray) -> Optional[np.ndarray]:
    tl, tr, br, bl = order_points(box)
    w = int(round(max(np.linalg.norm(br - bl), np.linalg.norm(tr - tl))))
    h = int(round(max(np.linalg.norm(tr - br), np.linalg.norm(tl - bl))))
    if w < 16 or h < 8:
        return None
    dst = np.array([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]], dtype="float32")
    matrix = cv2.getPerspectiveTransform(np.array([tl, tr, br, bl], dtype="float32"), dst)
    out = cv2.warpPerspective(img, matrix, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    if h > w:
        out = cv2.rotate(out, cv2.ROTATE_90_CLOCKWISE)
    return out


def _ratio_score(ratio: float) -> float:
    """1.0 for typical single-line (~4.5:1) or two-line (~2:1) plate shapes."""
    single = np.exp(-(((ratio - 4.5) / 1.6) ** 2))
    double = np.exp(-(((ratio - 2.0) / 0.6) ** 2))
    return float(max(single, double))


def _geometry(w: float, h: float, img_area: float) -> Optional[float]:
    if w <= 0 or h <= 0:
        return None
    ratio = max(w, h) / min(w, h)
    area = w * h
    if not (MIN_AREA_FRAC * img_area <= area <= MAX_AREA_FRAC * img_area):
        return None
    if not (1.3 <= ratio <= 7.0):
        return None
    return ratio


def _iou(a: np.ndarray, b: np.ndarray) -> float:
    ax, ay, aw, ah = cv2.boundingRect(a.astype("int32"))
    bx, by, bw, bh = cv2.boundingRect(b.astype("int32"))
    x1, y1 = max(ax, bx), max(ay, by)
    x2, y2 = min(ax + aw, bx + bw), min(ay + ah, by + bh)
    inter = max(0, x2 - x1) * max(0, y2 - y1)
    union = aw * ah + bw * bh - inter
    return inter / union if union else 0.0


# --------------------------------------------------------------------------
# Candidate search
# --------------------------------------------------------------------------
def _by_edges(gray: np.ndarray) -> list[Candidate]:
    h, w = gray.shape
    blur = cv2.bilateralFilter(gray, 9, 75, 75)
    edges = cv2.Canny(blur, 50, 150)
    edges = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (5, 3)))
    contours, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    out = []
    for c in sorted(contours, key=cv2.contourArea, reverse=True)[:60]:
        hull = cv2.convexHull(c)
        rect = cv2.minAreaRect(hull)
        rw, rh = rect[1]
        ratio = _geometry(rw, rh, w * h)
        if ratio is None:
            continue
        fill = cv2.contourArea(hull) / (rw * rh + 1e-6)
        if fill < 0.75:
            continue
        score = 0.6 * _ratio_score(ratio) + 0.4 * min(fill, 1.0)
        out.append(Candidate(box=cv2.boxPoints(rect).astype("float32"), geom_score=score, method="edges"))
    return out


def _by_morphology(gray: np.ndarray) -> list[Candidate]:
    h, w = gray.shape
    rect_k = cv2.getStructuringElement(cv2.MORPH_RECT, (13, 5))
    sq_k = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
    out = []
    for g in (gray, 255 - gray):  # dark-on-light and light-on-dark plates
        blackhat = cv2.morphologyEx(g, cv2.MORPH_BLACKHAT, rect_k)
        grad = np.absolute(cv2.Sobel(blackhat, cv2.CV_32F, 1, 0, ksize=-1))
        lo, hi = float(grad.min()), float(grad.max())
        grad = (255 * (grad - lo) / (hi - lo + 1e-6)).astype("uint8")
        grad = cv2.GaussianBlur(grad, (5, 5), 0)
        grad = cv2.morphologyEx(grad, cv2.MORPH_CLOSE, rect_k)
        thresh = cv2.threshold(grad, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)[1]
        thresh = cv2.dilate(cv2.erode(thresh, None, iterations=2), None, iterations=2)
        light = cv2.threshold(cv2.morphologyEx(g, cv2.MORPH_CLOSE, sq_k), 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)[1]
        thresh = cv2.bitwise_and(thresh, thresh, mask=light)
        thresh = cv2.erode(cv2.dilate(thresh, None, iterations=2), None, iterations=1)
        contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for c in contours:
            x, y, bw, bh = cv2.boundingRect(c)
            ratio = _geometry(bw, bh, w * h)
            if ratio is None:
                continue
            fill = cv2.contourArea(c) / (bw * bh + 1e-6)
            score = 0.6 * _ratio_score(ratio) + 0.4 * min(fill, 1.0)
            box = np.array([[x, y], [x + bw, y], [x + bw, y + bh], [x, y + bh]], dtype="float32")
            out.append(Candidate(box=box, geom_score=score * 0.95, method="morph"))
    return out


def find_candidates(img: np.ndarray) -> list[Candidate]:
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    cands = _by_edges(gray) + _by_morphology(gray)
    cands.sort(key=lambda c: c.geom_score, reverse=True)
    kept: list[Candidate] = []
    for c in cands:
        if all(_iou(c.box, k.box) < 0.35 for k in kept):
            kept.append(c)
        if len(kept) >= MAX_CANDIDATES:
            break
    for c in kept:
        c.crop = warp_plate(img, scale_box(c.box, 1.06))
    return [c for c in kept if c.crop is not None]


# --------------------------------------------------------------------------
# OCR backends
# --------------------------------------------------------------------------
class OCRUnavailable(RuntimeError):
    pass


class TesseractOCR:
    name = "tesseract"

    def __init__(self):
        import pytesseract

        cmd = getattr(settings, "ANPR_TESSERACT_CMD", "")
        if cmd:
            pytesseract.pytesseract.tesseract_cmd = cmd
        elif not shutil.which("tesseract"):
            raise OCRUnavailable("tesseract binary not found on PATH")
        pytesseract.get_tesseract_version()
        self.pt = pytesseract

    def read(self, img: np.ndarray, two_line: bool) -> tuple[str, float]:
        psm = 6 if two_line else 7
        # No character whitelist: with Tesseract 5's LSTM engine it makes every
        # confidence come back as 0. Non A-Z/0-9 characters are stripped later.
        cfg = f"--oem 3 --psm {psm}"
        data = self.pt.image_to_data(img, config=cfg, output_type=self.pt.Output.DICT)
        words, confs = [], []
        for text, conf in zip(data["text"], data["conf"]):
            text = text.strip()
            if text and float(conf) >= 0:
                words.append(text)
                confs.append(float(conf))
        if not words:
            return "", 0.0
        return "".join(words), sum(confs) / len(confs) / 100.0


class EasyOCR:
    name = "easyocr"

    def __init__(self):
        import easyocr

        self.reader = easyocr.Reader(["en"], gpu=getattr(settings, "ANPR_EASYOCR_GPU", False), verbose=False)

    def read(self, img: np.ndarray, two_line: bool) -> tuple[str, float]:
        results = self.reader.readtext(img, allowlist=PLATE_CHARS, detail=1, paragraph=False)
        if not results:
            return "", 0.0
        height = img.shape[0]

        def key(r):
            ys = [p[1] for p in r[0]]
            xs = [p[0] for p in r[0]]
            row = int((sum(ys) / 4) / (height / 2)) if two_line else 0
            return (row, min(xs))

        results.sort(key=key)
        text = "".join(r[1] for r in results)
        conf = sum(float(r[2]) for r in results) / len(results)
        return text, conf


_ocr = None
_ocr_error = ""
_ocr_lock = threading.Lock()


def get_ocr():
    """Lazy, thread-safe singleton for the configured OCR backend."""
    global _ocr, _ocr_error
    if _ocr is not None:
        return _ocr
    with _ocr_lock:
        if _ocr is not None:
            return _ocr
        choice = getattr(settings, "ANPR_OCR_BACKEND", "auto").lower()
        order = {"tesseract": [TesseractOCR], "easyocr": [EasyOCR]}.get(choice, [TesseractOCR, EasyOCR])
        errors = []
        for cls in order:
            try:
                _ocr = cls()
                log.info("ANPR OCR backend: %s", cls.name)
                return _ocr
            except Exception as exc:  # noqa: BLE001 - report every reason
                errors.append(f"{cls.name}: {exc}")
        _ocr_error = "; ".join(errors)
        raise OCRUnavailable(_ocr_error)


# --------------------------------------------------------------------------
# OCR pre-processing + scoring
# --------------------------------------------------------------------------
def _variants(crop: np.ndarray, two_line: bool) -> list[np.ndarray]:
    target_h = 160 if two_line else 90
    scale = target_h / crop.shape[0]
    img = cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    gray = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(4, 4)).apply(gray)
    gray = cv2.GaussianBlur(gray, (3, 3), 0)

    otsu = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)[1]
    if otsu.mean() < 127:  # make background white, text dark
        otsu = 255 - otsu
    adaptive = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 31, 10)
    if adaptive.mean() < 127:
        adaptive = 255 - adaptive

    def pad(a):
        return cv2.copyMakeBorder(a, 10, 10, 10, 10, cv2.BORDER_CONSTANT, value=255)

    return [pad(gray), pad(otsu), pad(adaptive)]


def _validity(text: str) -> float:
    if is_valid_format(text):
        return 1.0
    if 5 <= len(text) <= 10 and any(c.isalpha() for c in text) and any(c.isdigit() for c in text):
        return 0.4
    return 0.0


def _read_candidate(ocr, cand: Candidate) -> None:
    h, w = cand.crop.shape[:2]
    two_line = (w / h) < 2.8
    best = ("", 0.0, -1.0)
    for variant in _variants(cand.crop, two_line):
        raw, conf = ocr.read(variant, two_line)
        text = fix_indian_format(normalize_plate(raw))
        if len(text) < 4:
            continue
        score = conf * 0.6 + _validity(text) * 0.4
        if score > best[2]:
            best = (text, conf, score)
    cand.text, cand.ocr_conf = best[0], best[1]
    cand.valid = is_valid_format(cand.text)
    if cand.text:
        cand.final_score = cand.ocr_conf * 0.55 + _validity(cand.text) * 0.30 + cand.geom_score * 0.15


# --------------------------------------------------------------------------
# Public API
# --------------------------------------------------------------------------
def decode_image(data: bytes) -> np.ndarray:
    arr = np.frombuffer(data, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("The file is not a readable image.")
    return img


def _annotate(img: np.ndarray, box: Optional[np.ndarray], text: str, valid: bool) -> np.ndarray:
    out = img.copy()
    if box is None:
        return out
    colour = (80, 190, 60) if valid else (0, 194, 242)  # BGR: green / plate-yellow
    pts = order_points(box).astype("int32")
    cv2.polylines(out, [pts], True, colour, 3, cv2.LINE_AA)
    if text:
        (tw, th), base = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.9, 2)
        x, y = int(pts[:, 0].min()), int(pts[:, 1].min())
        y0 = max(th + base + 6, y)
        cv2.rectangle(out, (x, y0 - th - base - 6), (x + tw + 12, y0), colour, -1)
        cv2.putText(out, text, (x + 6, y0 - base - 2), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (20, 20, 20), 2, cv2.LINE_AA)
    return out


def recognize(data: bytes) -> DetectionResult:
    """Run the full pipeline on raw image bytes."""
    img = decode_image(data)
    h, w = img.shape[:2]
    if w > WORK_WIDTH:
        img = cv2.resize(img, (WORK_WIDTH, int(h * WORK_WIDTH / w)), interpolation=cv2.INTER_AREA)

    result = DetectionResult()
    cands = find_candidates(img)
    result.candidates = len(cands)

    try:
        ocr = get_ocr()
    except OCRUnavailable as exc:
        log.warning("No OCR engine available: %s", exc)
        result.message = (
            "No OCR engine is installed, so the plate could be located but not read. "
            "Install Tesseract (see README) and try again."
        )
        best = cands[0] if cands else None
        if best is not None:
            result.box = best.box.tolist()
        result.annotated = _annotate(img, best.box if best is not None else None, "", False)
        return result

    for cand in cands:
        _read_candidate(ocr, cand)
    readable = [c for c in cands if c.text]
    if not readable:
        result.message = "No plate found. Try a sharper photo where the plate is large and facing the camera."
        result.annotated = img
        return result

    best = max(readable, key=lambda c: c.final_score)
    result.plate_text = best.text
    result.confidence = round(best.ocr_conf, 4)
    result.detected = True
    result.valid_format = best.valid
    result.box = best.box.tolist()
    result.annotated = _annotate(img, best.box, best.text, best.valid)
    if not best.valid:
        result.message = "Text was read but it does not match the expected plate format. Check it before relying on it."
    return result
