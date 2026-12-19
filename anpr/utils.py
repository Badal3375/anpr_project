"""Small helpers shared by models, views and the detector."""
import re
from functools import lru_cache

from django.conf import settings

PLATE_CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"

_DIGIT_TO_LETTER = {"0": "O", "1": "I", "2": "Z", "5": "S", "6": "G", "8": "B"}
_LETTER_TO_DIGIT = {"O": "0", "Q": "0", "D": "0", "I": "1", "L": "1", "Z": "2", "S": "5", "G": "6", "B": "8"}


def normalize_plate(text: str) -> str:
    """Upper-case and strip everything except A-Z and 0-9."""
    return re.sub(r"[^A-Z0-9]", "", (text or "").upper())


@lru_cache(maxsize=4)
def _compile(pattern: str):
    return re.compile(pattern)


def plate_regex():
    return _compile(settings.ANPR_PLATE_REGEX)


def is_valid_format(text: str) -> bool:
    return bool(text) and bool(plate_regex().match(text))


def fix_indian_format(text: str) -> str:
    """Repair common OCR look-alike mistakes for Indian plates.

    Pattern: 2 letters (state) + 1-2 digits (RTO) + 1-3 letters (series) + 4 digits.
    Only the positions we are sure about are touched, so a plate that is already
    valid is never changed.
    """
    if not settings.ANPR_FIX_FORMAT or is_valid_format(text):
        return text
    if not 9 <= len(text) <= 11:
        return text
    best = text
    # Try each plausible layout (RTO digits 1/2, series letters 1/2/3).
    for rto in (2, 1):
        for series in (2, 1, 3):
            if 2 + rto + series + 4 != len(text):
                continue
            out = []
            for i, ch in enumerate(text):
                want_letter = i < 2 or (2 + rto <= i < 2 + rto + series)
                if want_letter and ch.isdigit():
                    ch = _DIGIT_TO_LETTER.get(ch, ch)
                elif not want_letter and ch.isalpha():
                    ch = _LETTER_TO_DIGIT.get(ch, ch)
                out.append(ch)
            candidate = "".join(out)
            if is_valid_format(candidate):
                return candidate
    return best


INDIAN_GROUPS = re.compile(r"^([A-Z]{2})(\d{1,2})([A-Z]{1,3})(\d{4})$")


def pretty_plate(text: str) -> str:
    """MH12AB1234 -> 'MH 12 AB 1234' (display only)."""
    m = INDIAN_GROUPS.match(text or "")
    return " ".join(m.groups()) if m else (text or "")
