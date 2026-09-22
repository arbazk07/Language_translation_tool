"""
app.py
------
This is the WEB layer. Its only job: receive HTTP requests from the browser,
call our translation logic (translator.py), and send back a JSON response.

Think of it like a receptionist: it doesn't do the actual work (that's
translator.py's job), it just takes requests, passes them to the right
person, and relays the answer back.
"""

import os

from flask import Flask, jsonify, request, send_from_directory
from flask_cors import CORS
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from translator import get_supported_languages, translate_text

FRONTEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "frontend"))


def create_app(translator_cls=None, rate_limit_enabled: bool = True) -> Flask:
    flask_app = Flask(__name__)
    CORS(flask_app)

    limiter = Limiter(
        app=flask_app,
        key_func=get_remote_address,
        default_limits=["200 per day", "50 per hour"],
        storage_uri=os.environ.get("RATELIMIT_STORAGE_URI", "memory://"),
        enabled=rate_limit_enabled,
    )
    # Keep a strong reference on the app so flask-limiter's weakref stays alive
    flask_app.extensions["limiter_instance"] = limiter

    @flask_app.errorhandler(429)
    def handle_rate_limit(_err):
        return jsonify({
            "success": False,
            "error": "Too many translation requests. Please wait a moment and try again.",
            "error_code": "rate_limited",
        }), 429

    @flask_app.route("/")
    def serve_frontend():
        return send_from_directory(FRONTEND_DIR, "index.html")

    @flask_app.route("/<path:filename>")
    def serve_static_files(filename):
        return send_from_directory(FRONTEND_DIR, filename)

    @flask_app.route("/api/health", methods=["GET"])
    def health():
        return jsonify({"status": "ok"})

    @flask_app.route("/api/languages", methods=["GET"])
    def languages():
        kwargs = {"translator_cls": translator_cls} if translator_cls is not None else {}
        return jsonify(get_supported_languages(**kwargs))

    @flask_app.route("/api/translate", methods=["POST"])
    @limiter.limit("20 per minute")
    def translate():
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            data = {}

        text = data.get("text", "")
        source_lang = data.get("source_lang", "auto")
        target_lang = data.get("target_lang", "en")

        kwargs = {"translator_cls": translator_cls} if translator_cls is not None else {}
        result = translate_text(text, source_lang, target_lang, **kwargs)

        if result.get("success"):
            return jsonify(result), 200

        status_code = 502 if result.get("error_code") == "upstream_error" else 400
        return jsonify(result), status_code

    return flask_app


app = create_app()


if __name__ == "__main__":
    debug_mode = os.environ.get("FLASK_DEBUG", "false").lower() == "true"
    port = int(os.environ.get("PORT", "5000"))
    app.run(debug=debug_mode, port=port)

