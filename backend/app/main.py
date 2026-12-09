"""Small health app for the reporting database. Does not replace /api/chat."""

from __future__ import annotations

from fastapi import FastAPI

from backend.app import config


def create_app() -> FastAPI:
    app = FastAPI(title="Strata reporting", version="0.1.0")

    @app.get("/api/health")
    def health() -> dict:
        return {
            "ok": True,
            "flags": {
                "chat.v2.enabled": config.CHAT_V2_ENABLED,
                "report.export.xlsx": config.REPORT_EXPORT_XLSX,
                "report.patch": config.REPORT_PATCH,
            },
        }

    return app


app = create_app()
