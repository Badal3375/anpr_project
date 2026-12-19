from django.db import models

from .utils import is_valid_format, normalize_plate


class PlateRecord(models.Model):
    class Source(models.TextChoices):
        UPLOAD = "upload", "Upload"
        CAMERA = "camera", "Camera"
        API = "api", "API"

    image = models.ImageField(upload_to="uploads/%Y/%m/%d/")
    annotated_image = models.ImageField(upload_to="annotated/%Y/%m/%d/", blank=True)
    plate_text = models.CharField(max_length=20, blank=True, db_index=True)
    confidence = models.FloatField(default=0.0, help_text="OCR confidence, 0-1")
    detected = models.BooleanField(default=False)
    valid_format = models.BooleanField(default=False)
    watchlist_hit = models.BooleanField(default=False)
    source = models.CharField(max_length=10, choices=Source.choices, default=Source.UPLOAD)
    notes = models.TextField(blank=True)
    processing_ms = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"{self.plate_text or 'no plate'} ({self.created_at:%Y-%m-%d %H:%M})"

    def refresh_flags(self):
        """Recompute fields derived from plate_text. Call after the text changes."""
        self.plate_text = normalize_plate(self.plate_text)
        self.detected = bool(self.plate_text)
        self.valid_format = is_valid_format(self.plate_text)
        self.watchlist_hit = bool(
            self.plate_text and Watchlist.objects.filter(plate_text=self.plate_text, active=True).exists()
        )

    def delete(self, *args, **kwargs):
        image, annotated = self.image, self.annotated_image
        super().delete(*args, **kwargs)
        for f in (image, annotated):
            if f:
                f.delete(save=False)


class Watchlist(models.Model):
    plate_text = models.CharField(max_length=20, unique=True)
    reason = models.CharField(max_length=200, blank=True)
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["plate_text"]
        verbose_name = "watchlist entry"
        verbose_name_plural = "watchlist"

    def __str__(self):
        return self.plate_text

    def save(self, *args, **kwargs):
        self.plate_text = normalize_plate(self.plate_text)
        super().save(*args, **kwargs)
        # Keep existing records' flags in sync with the list.
        PlateRecord.objects.filter(plate_text=self.plate_text).update(watchlist_hit=self.active)

    def delete(self, *args, **kwargs):
        plate = self.plate_text
        super().delete(*args, **kwargs)
        PlateRecord.objects.filter(plate_text=plate).update(watchlist_hit=False)
