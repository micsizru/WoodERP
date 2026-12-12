import os

basedir = os.path.abspath(os.path.dirname(__file__))


class Config:
    # TR: PythonAnywhere kolaylığı için varsayılan değer korunur; canlı ortamda env ile geçersiz kılınabilir.
    SECRET_KEY = os.environ.get("SECRET_KEY", "wood-erp-secret-key-2026")
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "DATABASE_URL", "sqlite:///" + os.path.join(basedir, "veritabani.db")
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    WTF_CSRF_TIME_LIMIT = None
