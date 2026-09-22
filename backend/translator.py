"""
translator.py
--------------
This is the CORE LOGIC of our translation tool, separated from the web server.

Why separate it? Good practice: keep "business logic" (the actual translation)
apart from "web logic" (Flask routes, request handling). This means:
  1. You can test translation logic without running a server.
  2. You can swap the translation engine later (e.g., Google -> DeepL)
     without touching your Flask routes.
"""

import threading
from collections import OrderedDict

from deep_translator import GoogleTranslator
from deep_translator.exceptions import LanguageNotSupportedException

# Maximum characters we'll accept per translation request. Free translation
# APIs aren't built for large paragraphs, and without a cap, anyone calling
# this API directly (bypassing the frontend's own maxlength) could send an
# arbitrarily large payload.
MAX_TEXT_LENGTH = 3000
MAX_CACHE_ENTRIES = 256

# get_supported_languages() rarely changes — Google doesn't add new
# languages often — so we cache the result after the first call instead of
# hitting the network again on every single page load. None means "not
# fetched yet."
_cached_languages = None
_translation_cache: OrderedDict[tuple[str, str, str], str] = OrderedDict()
_cache_lock = threading.Lock()


def clear_caches() -> None:
    """Clears cached language list and translations (useful in tests)."""
    global _cached_languages
    with _cache_lock:
        _cached_languages = None
        _translation_cache.clear()


def get_supported_languages(translator_cls=GoogleTranslator) -> dict[str, str]:
    """
    Returns a dict of {language_name: language_code}, e.g. {"english": "en", "spanish": "es"}.
    Cached after the first call.
    """
    global _cached_languages
    with _cache_lock:
        if _cached_languages is None:
            _cached_languages = translator_cls().get_supported_languages(as_dict=True)
        return dict(_cached_languages)


def translate_text(
    text: str,
    source_lang: str,
    target_lang: str,
    translator_cls=GoogleTranslator,
) -> dict:
    """
    Translates `text` from `source_lang` to `target_lang`.

    Returns:
        dict with `success` boolean, `translated_text` on success, or `error`
        plus `error_code` (`validation_error`, `unsupported_language`, `upstream_error`).
    """
    if not isinstance(text, str) or not text.strip():
        return {
            "success": False,
            "error": "Please enter some text to translate.",
            "error_code": "validation_error",
        }

    if len(text) > MAX_TEXT_LENGTH:
        return {
            "success": False,
            "error": f"Text is too long (max {MAX_TEXT_LENGTH} characters).",
            "error_code": "validation_error",
        }

    if not isinstance(source_lang, str) or not source_lang.strip():
        source_lang = "auto"
    else:
        source_lang = source_lang.strip().lower()

    if not isinstance(target_lang, str) or not target_lang.strip() or target_lang.strip().lower() == "auto":
        return {
            "success": False,
            "error": "Please choose a valid target language.",
            "error_code": "validation_error",
        }
    target_lang = target_lang.strip().lower()

    # Short-circuit identical source & target languages without a network call
    if source_lang != "auto" and source_lang == target_lang:
        return {"success": True, "translated_text": text, "cached": False}

    cache_key = (text, source_lang, target_lang)
    with _cache_lock:
        if cache_key in _translation_cache:
            _translation_cache.move_to_end(cache_key)
            return {
                "success": True,
                "translated_text": _translation_cache[cache_key],
                "cached": True,
            }

    try:
        translator = translator_cls(source=source_lang, target=target_lang)
        translated = translator.translate(text)
        with _cache_lock:
            _translation_cache[cache_key] = translated
            _translation_cache.move_to_end(cache_key)
            if len(_translation_cache) > MAX_CACHE_ENTRIES:
                _translation_cache.popitem(last=False)
        return {"success": True, "translated_text": translated, "cached": False}

    except LanguageNotSupportedException:
        return {
            "success": False,
            "error": "One of the selected languages isn't supported.",
            "error_code": "unsupported_language",
        }

    except Exception as e:  # noqa: BLE001
        return {
            "success": False,
            "error": f"Translation failed: {e}",
            "error_code": "upstream_error",
        }


# This block only runs if you execute `python translator.py` directly.
# It does NOT run when this file is imported by app.py.
# This is the standard way to add a "quick test" to a Python module.
if __name__ == "__main__":
    test_result = translate_text("Good morning, friend!", source_lang="en", target_lang="fr")
    print(test_result)
