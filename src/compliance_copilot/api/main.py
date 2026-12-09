"""FastAPI application entry point."""

from fastapi import FastAPI
from pydantic import BaseModel

from compliance_copilot import __version__
from compliance_copilot.config import get_settings

app = FastAPI(title="EU Compliance Copilot", version=__version__)


class HealthResponse(BaseModel):
    """Body returned by the health endpoint."""

    status: str
    version: str
    environment: str


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    """Liveness probe used by the hosting platform and by CI smoke tests."""
    return HealthResponse(status="ok", version=__version__, environment=get_settings().app_env)
