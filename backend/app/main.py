# Copyright 2026 TRACE contributors
# Licensed under the Apache License, Version 2.0.

"""TRACE backend entrypoint (FastAPI on Cloud Run).

Run locally:  uvicorn app.main:app --port 8080
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app import __version__
from app.api.routes import build_router
from app.config import Settings, get_settings
from app.container import Container

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    container = Container(settings)
    container.seed_if_empty()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        container.start_consuming()
        logger.info(
            "TRACE started: model=%s storage=%s bus=%s",
            settings.effective_model_mode,
            settings.storage,
            settings.event_bus,
        )
        yield
        container.close()

    app = FastAPI(
        title="TRACE",
        description="Transaction Resolution & Autonomous Case Engine",
        version=__version__,
        lifespan=lifespan,
    )
    app.state.container = container

    origins = settings.cors_origin_list
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins if origins != ["*"] else ["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(build_router(settings))

    # Serve the built React dashboard from the same Cloud Run service when present.
    # Includes an SPA fallback so deep links/refreshes (e.g. /investigations/xyz)
    # return index.html instead of 404 - API and Pub/Sub routes keep precedence.
    static_dir = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"
    if static_dir.exists() and (static_dir / "index.html").exists():
        assets_dir = static_dir / "assets"
        if assets_dir.exists():
            app.mount(
                "/assets",
                StaticFiles(directory=str(assets_dir)),
                name="assets",
            )

        @app.get("/{full_path:path}", include_in_schema=False)
        async def spa_fallback(full_path: str):
            if full_path.startswith(("api/", "pubsub/")):
                raise HTTPException(status_code=404, detail="Not found")
            candidate = static_dir / full_path
            if full_path and candidate.is_file():
                return FileResponse(candidate)
            return FileResponse(static_dir / "index.html")

        logger.info("Serving dashboard from %s", static_dir)

    return app


app = create_app()


if __name__ == "__main__":  # pragma: no cover
    import uvicorn

    uvicorn.run("app.main:app", host="0.0.0.0", port=8080)
