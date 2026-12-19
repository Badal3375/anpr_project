# Plate Reader – Automatic Number Plate Recognition (Django)

Upload a photo (or snap one with your webcam) and the app finds the number plate,
straightens it, reads it with OCR, stores the result and flags watchlisted plates.

**Features**
- Single or multi-photo upload, drag and drop, and in-browser camera capture
- Plate detection with OpenCV (edge/contour search + morphological search), perspective correction
- OCR via Tesseract (default) or EasyOCR, with Indian-format validation and look-alike repair (O/0, I/1, B/8, S/5 ...)
- History with search, filters (read / needs checking / no plate / watchlist), pagination, CSV export
- Correct a misread plate on the detail page, add notes, delete records (image files are removed too)
- Watchlist with instant red flagging; pause or remove entries
- JSON API (`POST /api/recognize/`) with optional API key
- Django admin, 13 automated tests, Dockerfile

## Quick start

```bash
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

Install the **Tesseract OCR engine** (a system program, not a pip package):

| OS | Command |
|----|---------|
| Ubuntu / Debian | `sudo apt install tesseract-ocr` |
| macOS | `brew install tesseract` |
| Windows | Installer from https://github.com/UB-Mannheim/tesseract/wiki, then set `ANPR_TESSERACT_CMD="C:\Program Files\Tesseract-OCR\tesseract.exe"` |

Then:

```bash
python manage.py migrate
python manage.py createsuperuser        # optional, for /admin/
python manage.py runserver
```

Open http://127.0.0.1:8000/ . To try it without a real photo:

```bash
python scripts/make_sample.py MH12AB1234 sample_car.jpg
```

and upload `sample_car.jpg`.

Run the tests with `python manage.py test`.

## JSON API

```bash
curl -F "image=@car.jpg" http://127.0.0.1:8000/api/recognize/
# with ANPR_API_KEY set:
curl -H "X-API-Key: yourkey" -F "image=@car.jpg" http://127.0.0.1:8000/api/recognize/
```

```json
{"id": 7, "plate": "MH12AB1234", "confidence": 0.96, "detected": true,
 "valid_format": true, "watchlist_hit": false, "processing_ms": 1650,
 "message": "", "image_url": "...", "annotated_url": "..."}
```

## Configuration (environment variables)

| Variable | Default | Purpose |
|----------|---------|---------|
| `ANPR_OCR_BACKEND` | `auto` | `auto`, `tesseract` or `easyocr` |
| `ANPR_TESSERACT_CMD` | – | Path to the tesseract binary if not on PATH |
| `ANPR_PLATE_REGEX` | Indian format `^[A-Z]{2}\d{1,2}[A-Z]{1,3}\d{4}$` | What counts as a well-formed plate in your country |
| `ANPR_FIX_FORMAT` | `1` | Repair look-alike characters (Indian-style plates only) |
| `ANPR_API_KEY` | – | If set, API calls need header `X-API-Key` |
| `ANPR_MAX_UPLOAD_MB` | `10` | Per-file size limit |
| `DJANGO_SECRET_KEY`, `DJANGO_DEBUG`, `DJANGO_ALLOWED_HOSTS`, `DJANGO_TIME_ZONE` | dev values, `Asia/Kolkata` | Standard Django settings |

For a different country, change `ANPR_PLATE_REGEX` (for example UK: `^[A-Z]{2}\d{2}[A-Z]{3}$`)
and set `ANPR_FIX_FORMAT=0`.

### Optional: EasyOCR
`pip install easyocr` (large; installs PyTorch), then set `ANPR_OCR_BACKEND=easyocr`.
Often more tolerant of poor photos, but slower on CPU.

## How it works

`anpr/services/detector.py` is the whole engine:

1. Resize to 1000 px wide.
2. Find plate-shaped regions two ways (Canny edges + contours; blackhat/Sobel morphology), de-duplicate.
3. Perspective-warp each region; try three pre-processed versions (CLAHE gray, Otsu, adaptive threshold).
4. OCR each region (single-line vs two-line layout is chosen from the aspect ratio).
5. Rank by OCR confidence, format validity and region shape; draw the winner on the photo.

`anpr/services/pipeline.py` saves the outcome to the database and checks the watchlist.

## Improving accuracy

- Best results: plate fills at least ~10 % of the frame width, roughly front-on, reasonably sharp.
- Classical OpenCV detection struggles with heavy glare, steep angles and cluttered scenes.
  For production traffic cameras, replace `find_candidates()` with a trained detector
  (e.g. a YOLO plate model) and keep the rest of the pipeline unchanged.
- Always let a person verify reads that are flagged "needs checking".

## Production notes

- Set `DJANGO_DEBUG=0`, a real `DJANGO_SECRET_KEY` and `DJANGO_ALLOWED_HOSTS`.
- Serve `/media/` and static files with nginx or similar; run with gunicorn.
- The app has **no login** besides the admin site. Put it behind your own authentication or a
  reverse proxy before exposing it to a network.
- Plates and photos are personal data. Check the privacy and surveillance rules that apply to you,
  and delete records you do not need.
- Camera capture in browsers requires `https://` or `localhost`.

## Docker

The image is a starting point: with `DJANGO_DEBUG=0` Django does not serve `/media/` or static files,
so put nginx (or WhiteNoise) in front for a real deployment.

```bash
docker build -t plate-reader .
docker run -p 8000:8000 -v "$PWD/data:/app/data" plate-reader
```
