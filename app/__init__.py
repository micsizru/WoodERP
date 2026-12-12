import logging
import uuid
from flask import Flask, g, jsonify, render_template, request
from sqlalchemy import event
from sqlalchemy.engine import Engine
from .extensions import csrf, db, migrate
from .i18n import get_current_lang, get_js_translations, t, t_domain


def _configure_logging(app: Flask) -> None:
    if not app.logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(
            logging.Formatter("[%(asctime)s] %(levelname)s [req=%(request_id)s] %(message)s")
        )
        app.logger.addHandler(handler)
    app.logger.setLevel(logging.INFO)


class _RequestIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            record.request_id = getattr(g, "request_id", "-")
        except RuntimeError:
            record.request_id = "-"
        return True


def _register_sqlite_pragmas() -> None:
    @event.listens_for(Engine, "connect")
    def set_sqlite_pragma(dbapi_connection, connection_record):
        module_name = type(dbapi_connection).__module__
        if "sqlite" not in module_name:
            return
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA busy_timeout=5000")
        cursor.close()


_sqlite_pragmas_registered = False


def create_app(config_object="config.Config"):
    global _sqlite_pragmas_registered

    app = Flask(__name__)
    app.config.from_object(config_object)

    _configure_logging(app)
    for h in app.logger.handlers:
        h.addFilter(_RequestIdFilter())

    db.init_app(app)
    migrate.init_app(app, db)
    csrf.init_app(app)

    if not _sqlite_pragmas_registered:
        _register_sqlite_pragmas()
        _sqlite_pragmas_registered = True

    @app.context_processor
    def inject_i18n():
        return {
            "t": t,
            "t_domain": t_domain,
            "current_lang": get_current_lang(),
            "get_js_translations": get_js_translations,
        }

    @app.before_request
    def assign_request_id():
        g.request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]

    @app.after_request
    def apply_security_and_trace_headers(response):
        response.headers.setdefault("X-Request-ID", getattr(g, "request_id", "-"))
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return response

    @app.errorhandler(404)
    def handle_not_found(error):
        if request.path.startswith("/api/") or request.is_json:
            return jsonify({"durum": "hata", "mesaj": t("api.not_found")}), 404
        return render_template("errors/404.html"), 404

    @app.errorhandler(500)
    def handle_internal_error(error):
        db.session.rollback()
        app.logger.error("Sunucu hatası: %s", error, exc_info=True)
        if request.path.startswith("/api/") or request.is_json:
            return jsonify({"durum": "hata", "mesaj": t("api.internal_error")}), 500
        return render_template("errors/500.html"), 500

    # Blueprint Kayitlari
    from app.routes.main import main_bp
    from app.routes.fis import fis_bp
    from app.routes.kartlar import kartlar_bp
    from app.routes.stoklar import stoklar_bp
    from app.routes.raporlar import raporlar_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(fis_bp)
    app.register_blueprint(kartlar_bp)
    app.register_blueprint(stoklar_bp)
    app.register_blueprint(raporlar_bp)

    return app
