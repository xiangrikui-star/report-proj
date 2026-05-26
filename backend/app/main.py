from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from .config import settings
from .database import init_db
from .routers import projects, materials, extraction, reports, calculation, ai_writer, knowledge_base


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    Path(settings.DATA_DIR).mkdir(parents=True, exist_ok=True)
    yield


app = FastAPI(title=settings.APP_NAME, version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


app.include_router(projects.router)
app.include_router(materials.router)
app.include_router(extraction.router)
app.include_router(reports.router)
app.include_router(calculation.router)
app.include_router(ai_writer.router)
app.include_router(knowledge_base.router)


@app.get("/health")
async def health():
    return {"status": "ok", "app": settings.APP_NAME}
