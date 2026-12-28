import os

from flask import Flask, Response

from .config import Config
from .extensions import db


def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)
    db.init_app(app)

    from .routes import (
        admin_bp,
        auth_bp,
        content_bp,
        coins_bp,
        gallery_bp,
        generations_bp,
        tickets_bp,
        uploads_bp,
    )

    app.register_blueprint(auth_bp, url_prefix="/api/v1")
    app.register_blueprint(content_bp, url_prefix="/api/v1")
    app.register_blueprint(generations_bp, url_prefix="/api/v1")
    app.register_blueprint(coins_bp, url_prefix="/api/v1")
    app.register_blueprint(gallery_bp, url_prefix="/api/v1")
    app.register_blueprint(uploads_bp, url_prefix="/api/v1")
    app.register_blueprint(tickets_bp, url_prefix="/api/v1")
    app.register_blueprint(admin_bp, url_prefix="/api/v1")

    @app.get("/health")
    def health():
        return {"ok": True}

    @app.get("/eitaa/")
    @app.get("/eitaa")
    def eitaa_page():
        """برنامک ایتا: همان نسخه‌ی وب، با اسکریپت رسمی ایتا در head.

        بدون ریدایرکت؛ فایل‌های وب از /static/web/ خوانده می‌شوند و
        نسخه‌ی سایت (/) دست نمی‌خورد.
        """
        path = os.path.join(app.static_folder, "web", "index.html")
        try:
            with open(path, encoding="utf-8") as fh:
                html = fh.read()
        except OSError:
            return Response("not found", status=404)
        inject = (
            '<base href="/static/web/">'
            '<script src="https://developer.eitaa.com/eitaa-web-app.js"></script>'
            "<script>window.__EITAA__=true;</script>"
        )
        html = html.replace("<head>", "<head>" + inject, 1)
        return Response(html, mimetype="text/html")

    return app
