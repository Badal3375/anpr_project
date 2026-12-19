"""Glue between the detector and the database."""
import logging
import time

import cv2
from django.core.files.base import ContentFile

from anpr.models import PlateRecord

from .detector import DetectionResult, recognize

log = logging.getLogger(__name__)


def process_record(record: PlateRecord) -> DetectionResult:
    """Read the stored image, run ANPR, and save the outcome on the record.

    Raises ValueError if the file is not a readable image.
    """
    record.image.open("rb")
    try:
        data = record.image.read()
    finally:
        record.image.close()

    started = time.perf_counter()
    result = recognize(data)
    record.processing_ms = int((time.perf_counter() - started) * 1000)

    record.plate_text = result.plate_text
    record.confidence = result.confidence
    record.refresh_flags()

    if result.annotated is not None:
        ok, buf = cv2.imencode(".jpg", result.annotated, [cv2.IMWRITE_JPEG_QUALITY, 88])
        if ok:
            name = f"{record.pk or 'new'}_annotated.jpg"
            record.annotated_image.save(name, ContentFile(buf.tobytes()), save=False)
    record.save()
    log.info("record %s -> %r (%.0f%%, %d ms)", record.pk, record.plate_text, record.confidence * 100, record.processing_ms)
    return result
