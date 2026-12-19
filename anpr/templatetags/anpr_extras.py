from django import template

from anpr.utils import pretty_plate

register = template.Library()


@register.filter
def plate_display(value):
    return pretty_plate(value)


@register.filter
def percent(value):
    try:
        return f"{float(value) * 100:.0f}%"
    except (TypeError, ValueError):
        return "–"
