from django import forms

from .models import PlateRecord, Watchlist
from .utils import normalize_plate


class PlateEditForm(forms.ModelForm):
    class Meta:
        model = PlateRecord
        fields = ["plate_text", "notes"]
        widgets = {"notes": forms.Textarea(attrs={"rows": 3, "placeholder": "Optional note, e.g. gate 2, visitor"})}
        labels = {"plate_text": "Plate number"}

    def clean_plate_text(self):
        return normalize_plate(self.cleaned_data.get("plate_text", ""))


class WatchlistForm(forms.ModelForm):
    class Meta:
        model = Watchlist
        fields = ["plate_text", "reason"]
        labels = {"plate_text": "Plate number", "reason": "Reason"}
        widgets = {"reason": forms.TextInput(attrs={"placeholder": "e.g. stolen vehicle, blocked visitor"})}

    def clean_plate_text(self):
        text = normalize_plate(self.cleaned_data["plate_text"])
        if len(text) < 4:
            raise forms.ValidationError("Enter at least 4 letters or digits.")
        if Watchlist.objects.filter(plate_text=text).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("This plate is already on the watchlist.")
        return text
