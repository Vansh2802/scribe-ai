"""FastAPI application entry point.

Run from backend/:  uvicorn app.main:app --reload
Docs:               http://127.0.0.1:8000/docs
"""
import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pymongo.errors import ConnectionFailure

from app import config
from app.api import auth, convert, generate, styles, templates
from app.models.schemas import Health

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger(__name__)
if config.JWT_SECRET == config.DEV_SECRET:
    log.warning("Using the development login secret. Set WRITELIKE_SECRET before putting this online.")

app = FastAPI(title="WriteLike AI", version="0.3.0",
              description="Generate text in your own handwriting.")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],  # React dev server
    allow_credentials=True,  # let the browser send the login cookie
    allow_methods=["*"],
    allow_headers=["*"],
)

for d in (config.STYLES_DIR, config.OUTPUTS_DIR):
    d.mkdir(parents=True, exist_ok=True)


@app.exception_handler(ConnectionFailure)
async def database_down(request: Request, exc: ConnectionFailure) -> JSONResponse:
    """MongoDB not reachable: say so clearly instead of a bare 500."""
    log.error("MongoDB not reachable: %s", exc)
    return JSONResponse(status_code=503, content={
        "detail": f"Database not reachable at {config.MONGO_URL}. Is MongoDB running?"})


@app.get("/api/health", response_model=Health, tags=["meta"])
def health() -> Health:
    """Simple liveness check."""
    return Health()


app.include_router(auth.router, prefix="/api", tags=["auth"])
app.include_router(templates.router, prefix="/api", tags=["template"])
app.include_router(styles.router, prefix="/api", tags=["styles"])
app.include_router(generate.router, prefix="/api", tags=["generate"])
app.include_router(convert.router, prefix="/api", tags=["convert"])
