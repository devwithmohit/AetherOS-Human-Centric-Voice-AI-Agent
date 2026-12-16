"""
Health Check Endpoint for Service Monitoring

Provides comprehensive health checks for all downstream services
and infrastructure dependencies.
"""

import asyncio
from typing import Dict, Any
from datetime import datetime
import structlog

import httpx
from fastapi import status
from fastapi.responses import JSONResponse

from app.config import settings

logger = structlog.get_logger()


async def check_service_health(url: str, timeout: float = 2.0) -> bool:
    """
    Check if a service is healthy.

    Args:
        url: Service health endpoint URL
        timeout: Request timeout in seconds

    Returns:
        True if service is healthy, False otherwise
    """
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.get(url)
            return response.status_code == 200
    except Exception as e:
        logger.debug(f"Health check failed for {url}: {e}")
        return False


async def check_redis_health() -> bool:
    """Check if Redis is accessible."""
    try:
        import redis.asyncio as redis

        client = redis.from_url(settings.REDIS_URL)
        await client.ping()
        await client.close()
        return True
    except Exception as e:
        logger.debug(f"Redis health check failed: {e}")
        return False


async def get_comprehensive_health() -> Dict[str, Any]:
    """
    Get comprehensive health status for all services.

    Returns:
        Dictionary with service health statuses
    """
    services = {
        "orchestrator": f"{settings.ORCHESTRATOR_URL}/health",
        "stt_service": f"{settings.STT_SERVICE_URL}/health",
        "tts_service": f"{settings.TTS_SERVICE_URL}/health",
        "llm_service": f"{settings.LLM_SERVICE_URL}/health",
        "tool_registry": f"{settings.TOOL_REGISTRY_URL}/health",
        "intent_classifier": f"{settings.INTENT_CLASSIFIER_URL}/health",
        "function_executor": f"{settings.FUNCTION_EXECUTOR_URL}/health",
        "context_manager": f"{settings.CONTEXT_MANAGER_URL}/health",
        "prompt_builder": f"{settings.PROMPT_BUILDER_URL}/health",
        "memory_service": f"{settings.MEMORY_SERVICE_URL}/health",
    }

    # Check all services concurrently
    tasks = {name: check_service_health(url) for name, url in services.items()}

    # Add Redis check
    tasks["redis"] = check_redis_health()

    # Execute all checks
    results = {}
    for name, task in tasks.items():
        try:
            results[name] = await task
        except Exception as e:
            logger.error(f"Health check error for {name}: {e}")
            results[name] = False

    # Calculate overall status
    all_healthy = all(results.values())
    critical_services = ["orchestrator", "redis"]
    critical_healthy = all(results.get(s, False) for s in critical_services)

    # Determine status
    if all_healthy:
        overall_status = "healthy"
        http_status = status.HTTP_200_OK
    elif critical_healthy:
        overall_status = "degraded"
        http_status = status.HTTP_200_OK
    else:
        overall_status = "unhealthy"
        http_status = status.HTTP_503_SERVICE_UNAVAILABLE

    return {
        "status": overall_status,
        "timestamp": datetime.utcnow().isoformat(),
        "version": settings.VERSION,
        "services": results,
        "http_status": http_status,
    }


async def health_check() -> JSONResponse:
    """
    Main health check endpoint.

    Returns:
        JSONResponse with health status
    """
    health_data = await get_comprehensive_health()
    http_status = health_data.pop("http_status")

    return JSONResponse(
        status_code=http_status,
        content=health_data,
    )


async def readiness_check() -> JSONResponse:
    """
    Readiness check endpoint (critical services only).

    Returns:
        JSONResponse indicating if service is ready
    """
    critical_checks = {
        "orchestrator": check_service_health(f"{settings.ORCHESTRATOR_URL}/health"),
        "redis": check_redis_health(),
    }

    results = {}
    for name, task in critical_checks.items():
        try:
            results[name] = await task
        except Exception:
            results[name] = False

    ready = all(results.values())

    return JSONResponse(
        status_code=status.HTTP_200_OK if ready else status.HTTP_503_SERVICE_UNAVAILABLE,
        content={
            "ready": ready,
            "timestamp": datetime.utcnow().isoformat(),
            "critical_services": results,
        },
    )


async def liveness_check() -> JSONResponse:
    """
    Liveness check endpoint (self check only).

    Returns:
        JSONResponse indicating service is alive
    """
    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content={
            "alive": True,
            "timestamp": datetime.utcnow().isoformat(),
            "version": settings.VERSION,
        },
    )
