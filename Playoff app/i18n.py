"""Translation loading shared by the Playoff application and its updater."""

from __future__ import annotations

import json
from pathlib import Path


DEFAULT_LANGUAGE = "cs"
LANGUAGES = {
    "cs": "Čeština",
    "sk": "Slovenčina",
    "en": "English",
    "de": "Deutsch",
}
_LOCALE_DIRECTORY = Path(__file__).with_name("i18n")
_CACHE = {}


def normalize_language(value):
    """Return a supported language code, falling back to Czech."""
    code = str(value or "").strip().lower().replace("_", "-").split("-", 1)[0]
    return code if code in LANGUAGES else DEFAULT_LANGUAGE


def _load_catalog(language):
    code = normalize_language(language)
    if code not in _CACHE:
        path = _LOCALE_DIRECTORY / f"{code}.json"
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise RuntimeError(f"Nelze načíst překlady {code}: {error}") from error
        if not isinstance(loaded, dict):
            raise RuntimeError(f"Překlady {code} musí být JSON objekt.")
        _CACHE[code] = loaded
    return _CACHE[code]


def translation_keys(language):
    """Return the translation keys, primarily for the coverage test."""
    return set(_load_catalog(language))


def translate(language, key, **values):
    """Translate one stable key and format only explicitly supplied values."""
    code = normalize_language(language)
    catalog = _load_catalog(code)
    fallback = _load_catalog(DEFAULT_LANGUAGE)
    text = catalog.get(key, fallback.get(key, key))
    if not isinstance(text, str):
        raise RuntimeError(f"Překladový klíč {key!r} v jazyce {code} není text.")
    try:
        return text.format(**values)
    except (KeyError, ValueError) as error:
        raise RuntimeError(f"Nelze formátovat překlad {key!r}: {error}") from error
