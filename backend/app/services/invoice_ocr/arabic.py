"""Arabic text normalization for comparing and matching product names."""
import re

_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_MARKS = re.compile(r"[ً-ْٰـ]")  # diacritics and tatweel
_LETTERS = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ى": "ي", "ة": "ه", "ؤ": "و", "ئ": "ي"})


def normalize_arabic(text: str) -> str:
    text = _MARKS.sub("", (text or "").translate(_DIGITS)).translate(_LETTERS)
    return re.sub(r"\s+", " ", text).strip().casefold()
