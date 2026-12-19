from django.contrib import admin
from django.utils.html import format_html

from .models import PlateRecord, Watchlist


@admin.register(PlateRecord)
class PlateRecordAdmin(admin.ModelAdmin):
    list_display = ("thumb", "plate_text", "confidence", "detected", "valid_format", "watchlist_hit", "source", "created_at")
    list_filter = ("detected", "valid_format", "watchlist_hit", "source", "created_at")
    search_fields = ("plate_text", "notes")
    readonly_fields = ("created_at", "processing_ms")
    date_hierarchy = "created_at"

    @admin.display(description="Image")
    def thumb(self, obj):
        f = obj.annotated_image or obj.image
        return format_html('<img src="{}" style="height:36px;border-radius:3px">', f.url) if f else ""


@admin.register(Watchlist)
class WatchlistAdmin(admin.ModelAdmin):
    list_display = ("plate_text", "reason", "active", "created_at")
    list_filter = ("active",)
    search_fields = ("plate_text", "reason")
