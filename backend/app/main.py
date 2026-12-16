"""FastAPI application factory."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.adapters.registry import registry
from app.api.routes import router
from app.config import ROOT_DIR, settings
from app.enrich import labels
from app.nexus.client import NexusClient
from app.store.db import Store


@asynccontextmanager
async def lifespan(app: FastAPI):
    store = Store(settings.db_path)
    await store.init()
    app.state.store = store
    app.state.nexus = NexusClient()
    app.state.tasks = {}
    # Warm the OFAC SDN cache in the background; never block startup on it.
    asyncio.create_task(asyncio.to_thread(labels.load))
    try:
        yield
    finally:
        for task in list(app.state.tasks.values()):
            if not task.done():
                task.cancel()
        await registry.aclose()
        await app.state.nexus.aclose()
        await store.close()


app = FastAPI(title="Azimuth", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router)


@app.get("/")
async def root():
    dist = ROOT_DIR / "frontend" / "dist" / "index.html"
    if dist.exists():
        return FileResponse(dist)
    return {"name": "Azimuth", "status": "ok", "docs": "/docs",
            "api": "/api/health"}


@app.get("/i/{inv_id}", include_in_schema=False)
async def investigation_permalink(inv_id: str):
    """SPA fallback for shareable investigation permalinks."""
    dist = ROOT_DIR / "frontend" / "dist" / "index.html"
    if dist.exists():
        return FileResponse(dist)
    raise HTTPException(status_code=404, detail="frontend build not found")


@app.get("/health")
async def health_alias(request: Request):
    """Alias for probes that expect /health rather than /api/health."""
    from app.api.routes import health as api_health  # local import avoids a cycle

    return await api_health(request)


# Serve the built frontend when it exists (one-command demo).
_dist = Path(ROOT_DIR) / "frontend" / "dist"
if _dist.exists():
    app.mount("/assets", StaticFiles(directory=_dist / "assets"), name="assets")

    @app.get("/favicon.svg", include_in_schema=False)
    async def favicon_svg():
        return FileResponse(_dist / "favicon.svg", media_type="image/svg+xml")

    @app.get("/favicon-32x32.png", include_in_schema=False)
    async def favicon_png():
        return FileResponse(_dist / "favicon-32x32.png", media_type="image/png")

    @app.get("/apple-touch-icon.png", include_in_schema=False)
    async def apple_touch_icon():
        return FileResponse(_dist / "apple-touch-icon.png", media_type="image/png")

    @app.get("/favicon.ico", include_in_schema=False)
    async def favicon_ico():
        return FileResponse(_dist / "favicon-32x32.png", media_type="image/png")
