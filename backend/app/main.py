"""FastAPI application entry point.

Run from backend/:  uvicorn app.main:app --reload
Docs:               http://127.0.0.1:8000/docs
"""
import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import config
from app.api import generate, styles, templates
from app.models.schemas import Health

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

app = FastAPI(title="WriteLike AI", version="0.2.0",
              description="Generate text in your own handwriting.")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],  # future React app
    allow_methods=["*"],
    allow_headers=["*"],
)

for d in (config.STYLES_DIR, config.OUTPUTS_DIR):
    d.mkdir(parents=True, exist_ok=True)


@app.get("/api/health", response_model=Health, tags=["meta"])
def health() -> Health:
    """Simple liveness check."""
    return Health()


app.include_router(templates.router, prefix="/api", tags=["template"])
app.include_router(styles.router, prefix="/api", tags=["styles"])
app.include_router(generate.router, prefix="/api", tags=["generate"])
