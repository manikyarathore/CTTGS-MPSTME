import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import config
from .api import mobile
from .api.routes import api
from .db import session as dbs
from .services import auth, backup, runs

STATIC = Path(__file__).resolve().parent / "static"
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app):
    dbs.init()
    with dbs.session_scope() as db:
        auth.ensure_admin(db)
        auth.ensure_demo_users(db)
    runs.recover_stale()
    backup.start_scheduler()
    yield
    backup.stop_scheduler()


def create_app():
    app = FastAPI(title="MPSTME Timetable Generator", version=config.VERSION, lifespan=lifespan,
                  description="Upload the classroom, lab and load-allocation workbooks, then generate a clash-free "
                              "timetable for the whole college. Interactive docs at /docs.")
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
    app.include_router(api)
    app.include_router(mobile.m)
    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    admin = STATIC / "admin"
    if (admin / "assets").exists():
        app.mount("/assets", StaticFiles(directory=admin / "assets"), name="assets")

    @app.get("/classic", include_in_schema=False)
    def classic():
        return FileResponse(STATIC / "index.html")

    @app.get("/", include_in_schema=False)
    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str = ""):
        """the admin panel is a single-page app: every non-API path serves it"""
        if path.startswith(("api/", "docs", "openapi.json", "redoc")):
            from fastapi import HTTPException
            raise HTTPException(404)
        page = admin / "index.html"
        return FileResponse(page if page.exists() else STATIC / "index.html",
                            headers={"Cache-Control": "no-cache"})

    return app


app = create_app()
