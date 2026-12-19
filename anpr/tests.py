import shutil
import sys
import tempfile
from io import BytesIO
from pathlib import Path
from unittest import skipUnless

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import PlateRecord, Watchlist
from .utils import fix_indian_format, normalize_plate, pretty_plate

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from make_sample import make  # noqa: E402

TMP_MEDIA = tempfile.mkdtemp()
HAS_TESSERACT = shutil.which("tesseract") is not None


def sample_upload(plate="MH12AB1234"):
    path = Path(tempfile.mkdtemp()) / "car.jpg"
    make(plate, str(path))
    return SimpleUploadedFile("car.jpg", path.read_bytes(), content_type="image/jpeg")


class UtilTests(TestCase):
    def test_normalize(self):
        self.assertEqual(normalize_plate(" mh-12 ab 1234 "), "MH12AB1234")

    def test_pretty(self):
        self.assertEqual(pretty_plate("MH12AB1234"), "MH 12 AB 1234")
        self.assertEqual(pretty_plate("XYZ"), "XYZ")

    def test_fix_format_repairs_lookalikes(self):
        self.assertEqual(fix_indian_format("MH1ZAB1Z34"), "MH12AB1234")
        self.assertEqual(fix_indian_format("MHI2A81234"), "MH12AB1234")

    def test_fix_format_leaves_valid_plate(self):
        self.assertEqual(fix_indian_format("DL1CAB4567"), "DL1CAB4567")


@override_settings(MEDIA_ROOT=TMP_MEDIA)
class WatchlistTests(TestCase):
    def test_flags_sync_with_watchlist(self):
        rec = PlateRecord.objects.create(image="x.jpg", plate_text="MH12AB1234", detected=True)
        entry = Watchlist.objects.create(plate_text="mh12 ab 1234", reason="test")
        rec.refresh_from_db()
        self.assertTrue(rec.watchlist_hit)
        entry.delete()
        rec.refresh_from_db()
        self.assertFalse(rec.watchlist_hit)

    def test_add_via_view_rejects_duplicates(self):
        Watchlist.objects.create(plate_text="MH12AB1234")
        self.client.post(reverse("anpr:watchlist"), {"plate_text": "MH12AB1234"})
        self.assertEqual(Watchlist.objects.count(), 1)


@override_settings(MEDIA_ROOT=TMP_MEDIA)
@skipUnless(HAS_TESSERACT, "tesseract not installed")
class EndToEndTests(TestCase):
    def test_upload_reads_plate(self):
        resp = self.client.post(reverse("anpr:index"), {"image": sample_upload("MH12AB1234")})
        rec = PlateRecord.objects.get()
        self.assertRedirects(resp, reverse("anpr:detail", args=[rec.pk]))
        self.assertEqual(rec.plate_text, "MH12AB1234")
        self.assertTrue(rec.valid_format)
        self.assertTrue(rec.annotated_image)

    def test_watchlist_hit_on_read(self):
        Watchlist.objects.create(plate_text="DL1CAB4567", reason="test")
        self.client.post(reverse("anpr:index"), {"image": sample_upload("DL1CAB4567")})
        self.assertTrue(PlateRecord.objects.get().watchlist_hit)

    def test_api(self):
        resp = self.client.post(reverse("anpr:api_recognize"), {"image": sample_upload("KA03MN9876")})
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["plate"], "KA03MN9876")
        self.assertGreater(data["confidence"], 0.5)

    @override_settings(ANPR_API_KEY="secret")
    def test_api_key_required(self):
        resp = self.client.post(reverse("anpr:api_recognize"), {"image": sample_upload()})
        self.assertEqual(resp.status_code, 401)
        resp = self.client.post(reverse("anpr:api_recognize"), {"image": sample_upload()}, headers={"X-API-Key": "secret"})
        self.assertEqual(resp.status_code, 200)


@override_settings(MEDIA_ROOT=TMP_MEDIA)
class ViewTests(TestCase):
    def test_pages_render(self):
        rec = PlateRecord.objects.create(image="x.jpg", plate_text="MH12AB1234", detected=True)
        for name, args in [("index", []), ("history", []), ("watchlist", []), ("detail", [rec.pk]), ("export", [])]:
            self.assertEqual(self.client.get(reverse(f"anpr:{name}", args=args)).status_code, 200, name)

    def test_non_image_rejected(self):
        bad = SimpleUploadedFile("a.jpg", b"not an image", content_type="image/jpeg")
        self.client.post(reverse("anpr:index"), {"image": bad})
        self.assertEqual(PlateRecord.objects.count(), 0)
        resp = self.client.post(reverse("anpr:api_recognize"), {"image": SimpleUploadedFile("a.jpg", b"nope")})
        self.assertEqual(resp.status_code, 400)

    def test_edit_plate_updates_flags(self):
        Watchlist.objects.create(plate_text="MH12AB1234")
        rec = PlateRecord.objects.create(image="x.jpg")
        self.client.post(reverse("anpr:detail", args=[rec.pk]), {"plate_text": "mh 12 ab 1234", "notes": "n"})
        rec.refresh_from_db()
        self.assertEqual(rec.plate_text, "MH12AB1234")
        self.assertTrue(rec.watchlist_hit and rec.detected and rec.valid_format)
