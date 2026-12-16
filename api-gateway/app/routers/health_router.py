"""
Health Check Router

Provides health, readiness, and liveness endpoints for monitoring.
"""

from typing import Dict, Any
import structlog

from fastapi import APIRouter, Request, status
from fastapi.responses import JSONResponse

from app.config import settings
from app import health as health_module

logger = structlog.get_logger()

router = APIRouter()


@router.get("/health")
async def health_check() -> JSONResponse:
    """
    Comprehensive health check endpoint.

    Checks all downstream services and infrastructure.

    Returns:
        Health status with service details
    """
    return await health_module.health_check()


@router.get("/live")
async def liveness_check() -> JSONResponse:
    """
    Liveness check - indicates if the service is alive.

    Returns:
        Status indicating service is alive
    """
    return await health_module.liveness_check()


@router.get("/ready")
async def readiness_check() -> JSONResponse:
    """
    Readiness check - verifies critical services are ready.

    Checks:
    - Orchestrator connectivity
    - Redis connectivity

    Returns:
        200 if ready, 503 if not ready
    """
    return await health_module.readiness_check()
