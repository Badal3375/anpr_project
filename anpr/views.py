import csv
import hmac
import logging

from django.conf import settings
from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from .forms import PlateEditForm, WatchlistForm
from .models import PlateRecord, Watchlist
from .services.pipeline import process_record

log = logging.getLogger(__name__)

MAX_BYTES = settings.ANPR_MAX_UPLOAD_MB * 1024 * 1024


def _process_upload(upload, source):
    """Store one uploaded file and run recognition. Returns (record, result)."""
    if upload.size > MAX_BYTES:
        raise ValueError(f"{upload.name} is larger than {settings.ANPR_MAX_UPLOAD_MB} MB.")
    record = PlateRecord(image=upload, source=source)
    record.save()
    try:
        result = process_record(record)
    except ValueError:
        record.delete()
        raise ValueError(f"{upload.name} is not a readable image.")
    return record, result


# --------------------------------------------------------------------------
# Pages
# --------------------------------------------------------------------------
def index(request):
    if request.method == "POST":
        files = request.FILES.getlist("image")
        source = PlateRecord.Source.CAMERA if request.POST.get("source") == "camera" else PlateRecord.Source.UPLOAD
        if not files:
            messages.error(request, "Choose at least one image first.")
            return redirect("anpr:index")
        done = []
        for f in files:
            try:
                record, result = _process_upload(f, source)
                done.append(record)
                if result.message and len(files) == 1:
                    (messages.warning if result.detected else messages.info)(request, result.message)
            except ValueError as exc:
                messages.error(request, str(exc))
        if len(done) == 1:
            return redirect("anpr:detail", pk=done[0].pk)
        if done:
            read = sum(1 for r in done if r.detected)
            messages.success(request, f"Processed {len(done)} images, read a plate in {read}.")
            return redirect("anpr:history")
        return redirect("anpr:index")

    today = timezone.localdate()
    stats = PlateRecord.objects.aggregate(
        total=Count("id"),
        read=Count("id", filter=Q(detected=True)),
        hits=Count("id", filter=Q(watchlist_hit=True)),
        today=Count("id", filter=Q(created_at__date=today)),
    )
    return render(request, "anpr/index.html", {
        "stats": stats,
        "latest": PlateRecord.objects.first(),
        "recent": PlateRecord.objects.all()[:8],
        "max_mb": settings.ANPR_MAX_UPLOAD_MB,
    })


def _filtered(request):
    qs = PlateRecord.objects.all()
    q = request.GET.get("q", "").strip()
    flt = request.GET.get("filter", "")
    if q:
        qs = qs.filter(Q(plate_text__icontains=q.replace(" ", "").upper()) | Q(notes__icontains=q))
    if flt == "read":
        qs = qs.filter(detected=True)
    elif flt == "missed":
        qs = qs.filter(detected=False)
    elif flt == "watchlist":
        qs = qs.filter(watchlist_hit=True)
    elif flt == "unverified":
        qs = qs.filter(detected=True, valid_format=False)
    return qs, q, flt


def history(request):
    qs, q, flt = _filtered(request)
    page = Paginator(qs, 20).get_page(request.GET.get("page"))
    params = request.GET.copy()
    params.pop("page", None)
    return render(request, "anpr/history.html", {"page": page, "q": q, "filter": flt, "query": params.urlencode()})


def record_detail(request, pk):
    record = get_object_or_404(PlateRecord, pk=pk)
    if request.method == "POST":
        form = PlateEditForm(request.POST, instance=record)
        if form.is_valid():
            rec = form.save(commit=False)
            rec.refresh_flags()
            rec.save()
            messages.success(request, "Saved.")
            return redirect("anpr:detail", pk=pk)
    else:
        form = PlateEditForm(instance=record)
    return render(request, "anpr/detail.html", {
        "record": record,
        "form": form,
        "watchlist_form": WatchlistForm(initial={"plate_text": record.plate_text}),
        "on_watchlist": Watchlist.objects.filter(plate_text=record.plate_text, active=True).exists() if record.plate_text else False,
    })


@require_POST
def record_delete(request, pk):
    get_object_or_404(PlateRecord, pk=pk).delete()
    messages.success(request, "Record deleted.")
    return redirect("anpr:history")


def watchlist(request):
    if request.method == "POST":
        form = WatchlistForm(request.POST)
        if form.is_valid():
            entry = form.save()
            messages.success(request, f"{entry.plate_text} added to the watchlist.")
            nxt = request.POST.get("next")
            return redirect(nxt if nxt and nxt.startswith("/") else "anpr:watchlist")
        messages.error(request, " ".join(e for errs in form.errors.values() for e in errs))
        nxt = request.POST.get("next")
        return redirect(nxt if nxt and nxt.startswith("/") else "anpr:watchlist")
    entries = Watchlist.objects.all()
    return render(request, "anpr/watchlist.html", {"entries": entries, "form": WatchlistForm()})


@require_POST
def watchlist_toggle(request, pk):
    entry = get_object_or_404(Watchlist, pk=pk)
    entry.active = not entry.active
    entry.save()
    return redirect("anpr:watchlist")


@require_POST
def watchlist_delete(request, pk):
    get_object_or_404(Watchlist, pk=pk).delete()
    messages.success(request, "Removed from the watchlist.")
    return redirect("anpr:watchlist")


def export_csv(request):
    qs, _, _ = _filtered(request)
    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = 'attachment; filename="plate_reads.csv"'
    writer = csv.writer(response)
    writer.writerow(["id", "time", "plate", "confidence", "valid_format", "watchlist_hit", "source", "notes"])
    for r in qs.iterator():
        writer.writerow([
            r.pk, timezone.localtime(r.created_at).strftime("%Y-%m-%d %H:%M:%S"), r.plate_text,
            f"{r.confidence:.3f}", r.valid_format, r.watchlist_hit, r.source, r.notes,
        ])
    return response


# --------------------------------------------------------------------------
# JSON API
# --------------------------------------------------------------------------
@csrf_exempt
@require_POST
def api_recognize(request):
    """POST multipart/form-data with an ``image`` file. Returns the reading as JSON."""
    key = settings.ANPR_API_KEY
    if key and not hmac.compare_digest(request.headers.get("X-API-Key", ""), key):
        return JsonResponse({"error": "Missing or invalid X-API-Key header."}, status=401)
    upload = request.FILES.get("image")
    if upload is None:
        return JsonResponse({"error": "Send the photo as multipart field 'image'."}, status=400)
    try:
        record, result = _process_upload(upload, PlateRecord.Source.API)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    return JsonResponse({
        "id": record.pk,
        "plate": record.plate_text,
        "confidence": round(record.confidence, 3),
        "detected": record.detected,
        "valid_format": record.valid_format,
        "watchlist_hit": record.watchlist_hit,
        "processing_ms": record.processing_ms,
        "message": result.message,
        "image_url": request.build_absolute_uri(record.image.url),
        "annotated_url": request.build_absolute_uri(record.annotated_image.url) if record.annotated_image else None,
    })
