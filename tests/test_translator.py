from app import create_app
from deep_translator.exceptions import LanguageNotSupportedException
from translator import (
    MAX_TEXT_LENGTH,
    clear_caches,
    get_supported_languages,
    translate_text,
)


class FakeTranslator:
    calls = 0

    def __init__(self, source="auto", target="en"):
        self.source = source
        self.target = target
        if target == "xx" or source == "xx":
            raise LanguageNotSupportedException(val="xx")

    def get_supported_languages(self, as_dict=True):
        return {"english": "en", "spanish": "es", "french": "fr"}

    def translate(self, text: str) -> str:
        FakeTranslator.calls += 1
        if text == "TRIGGER_UPSTREAM_FAIL":
            raise RuntimeError("network timeout")
        return f"[{self.source}->{self.target}] {text}"


def test_validation_and_same_language_short_circuit():
    clear_caches()
    FakeTranslator.calls = 0

    assert translate_text("", "en", "fr", translator_cls=FakeTranslator)["success"] is False
    assert translate_text(123, "en", "fr", translator_cls=FakeTranslator)["success"] is False
    assert (
        translate_text("a" * (MAX_TEXT_LENGTH + 1), "en", "fr", translator_cls=FakeTranslator)[
            "success"
        ]
        is False
    )
    assert translate_text("hello", "en", "auto", translator_cls=FakeTranslator)["success"] is False

    same = translate_text("Hello", "en", "en", translator_cls=FakeTranslator)
    assert same == {"success": True, "translated_text": "Hello", "cached": False}
    assert FakeTranslator.calls == 0


def test_lru_cache_avoids_duplicate_upstream_calls():
    clear_caches()
    FakeTranslator.calls = 0

    first = translate_text("Good morning", "en", "fr", translator_cls=FakeTranslator)
    second = translate_text("Good morning", "en", "fr", translator_cls=FakeTranslator)

    assert first["success"] is True
    assert first["cached"] is False
    assert second["cached"] is True
    assert second["translated_text"] == first["translated_text"]
    assert FakeTranslator.calls == 1


def test_supported_languages_cached():
    clear_caches()
    langs = get_supported_languages(translator_cls=FakeTranslator)
    assert langs["english"] == "en"
    assert langs["spanish"] == "es"


def test_flask_api_routes_and_error_status_codes():
    clear_caches()
    app = create_app(translator_cls=FakeTranslator, rate_limit_enabled=False)
    client = app.test_client()

    assert client.get("/api/health").status_code == 200
    assert client.get("/api/languages").get_json()["french"] == "fr"

    ok = client.post(
        "/api/translate",
        json={"text": "Hello", "source_lang": "en", "target_lang": "es"},
    )
    assert ok.status_code == 200
    assert ok.get_json()["translated_text"] == "[en->es] Hello"

    bad = client.post(
        "/api/translate",
        json={"text": "Hello", "source_lang": "en", "target_lang": "xx"},
    )
    assert bad.status_code == 400
    assert bad.get_json()["error_code"] == "unsupported_language"

    upstream = client.post(
        "/api/translate",
        json={"text": "TRIGGER_UPSTREAM_FAIL", "source_lang": "en", "target_lang": "es"},
    )
    assert upstream.status_code == 502
    assert upstream.get_json()["error_code"] == "upstream_error"
