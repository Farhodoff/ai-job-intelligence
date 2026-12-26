from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api.auth_routes import router as auth_router
from app.api.me_routes import router as me_router
from app.api.routes import router
from app.config import get_settings
from app.db.session import init_db
STATIC_DIR = Path(__file__).parent / "static"


@asynccontextmanager
async def lifespan(_: FastAPI):
    get_settings()
    init_db()
    yield


app = FastAPI(
    title="AI Job Intelligence",
    description="Japan vacancy analyzer with source-backed extraction.",
    version="0.1.0",
    lifespan=lifespan,
)
app.include_router(router)
app.include_router(auth_router)
app.include_router(me_router)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")
