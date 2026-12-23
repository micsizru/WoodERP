import os

basedir = os.path.abspath(os.path.dirname(__file__))


class Config:
    # TR: PythonAnywhere kolayligi icin varsayilan deger korunur; canli ortamda SECRET_KEY env ile gecersiz kilinmalidir.
    SECRET_KEY = os.environ.get("SECRET_KEY", "wood-erp-dev-secret-change-in-prod-2026")
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "DATABASE_URL", "sqlite:///" + os.path.join(basedir, "veritabani.db")
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.environ.get("SESSION_COOKIE_SECURE", "0") == "1"
    WTF_CSRF_TIME_LIMIT = None
    MAX_CONTENT_LENGTH = 16 * 1024 * 1024  # 16 MB (yedek geri yukleme siniri)
    BACKUP_DIR = os.environ.get("BACKUP_DIR", os.path.join(basedir, "backups"))
    ITEMS_PER_PAGE = int(os.environ.get("ITEMS_PER_PAGE", 20))
    # PythonAnywhere tek worker yuku azaltmak icin statik dosyalari tarayicida 7 gun onbellekle
    SEND_FILE_MAX_AGE_DEFAULT = int(os.environ.get("SEND_FILE_MAX_AGE_DEFAULT", 604800))
