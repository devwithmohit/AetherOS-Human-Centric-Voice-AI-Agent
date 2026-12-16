"""
Browser Executor FastAPI Server

Provides browser automation endpoints:
- YouTube auto-play
- Smart URL opening
- Element clicking
- Health checks
"""

import logging
import sys
from contextlib import asynccontextmanager
from typing import Dict, Any, Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

# Import handlers
from .youtube_handler import YouTubeHandler
from .smart_opener import SmartOpener

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
    ],
)

logger = logging.getLogger(__name__)


# Request models
class YouTubePlayRequest(BaseModel):
    """Request to play YouTube video."""

    url: str = Field(..., description="YouTube URL or search query")
    keep_open_seconds: int = Field(30, description="How long to keep browser open")
    auto_play: bool = Field(True, description="Auto-click play button")
    headless: bool = Field(True, description="Run browser in headless mode")


class OpenURLRequest(BaseModel):
    """Request to open URL."""

    url: str = Field(..., description="URL or site name to open")
    wait_seconds: int = Field(3, description="How long to wait after opening")
    try_com_fallback: bool = Field(True, description="Try .com extension")
    headless: bool = Field(True, description="Run browser in headless mode")


class ClickElementRequest(BaseModel):
    """Request to click element (future implementation)."""

    url: str = Field(..., description="URL to open")
    selector: str = Field(..., description="CSS selector of element")
    wait_before: int = Field(2, description="Seconds to wait before clicking")
    wait_after: int = Field(1, description="Seconds to wait after clicking")
    headless: bool = Field(True, description="Run browser in headless mode")


# Response models
class ActionResponse(BaseModel):
    """Generic action response."""

    status: str
    message: Optional[str] = None
    details: Optional[Dict[str, Any]] = None


# Lifespan management
@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan management."""
    logger.info("Browser Executor starting up...")

    # Startup logic
    try:
        # Could initialize shared resources here
        logger.info("Browser Executor ready")
    except Exception as e:
        logger.error(f"Startup error: {e}")

    yield

    # Shutdown logic
    logger.info("Browser Executor shutting down...")


# Create FastAPI app
app = FastAPI(
    title="Browser Executor",
    description="Browser automation service for AetherOS",
    version="1.0.0",
    lifespan=lifespan,
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Internal service, allow all
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Health check endpoints
@app.get("/health")
async def health() -> Dict[str, str]:
    """Basic health check."""
    return {"status": "healthy"}


@app.get("/ready")
async def readiness() -> Dict[str, str]:
    """Readiness check."""
    # Could check if required dependencies are available
    try:
        import importlib.util

        if importlib.util.find_spec("selenium") is None:
            raise ImportError("Selenium not found")
        return {"status": "ready"}
    except ImportError as e:
        logger.error(f"Readiness check failed: {e}")
        raise HTTPException(status_code=503, detail="Selenium not available")


# YouTube endpoints
@app.post("/youtube/play", response_model=ActionResponse)
async def youtube_play(request: YouTubePlayRequest) -> ActionResponse:
    """
    Open YouTube URL and auto-play video.

    Features:
    - Opens YouTube URL
    - Detects player state
    - Auto-clicks play button if paused
    - Keeps browser open for specified duration
    """
    try:
        logger.info(f"YouTube play request: {request.url}")

        handler = YouTubeHandler(headless=request.headless)

        result = await handler.open_and_play(
            url=request.url,
            keep_open_seconds=request.keep_open_seconds,
            auto_play=request.auto_play,
        )

        return ActionResponse(
            status=result.get("status", "unknown"),
            message=result.get("message", "YouTube action completed"),
            details=result,
        )

    except Exception as e:
        logger.error(f"YouTube play error: {e}", exc_info=True)
        raise HTTPException(
            status_code=500,
            detail=f"YouTube play failed: {str(e)}",
        )


# URL opening endpoints
@app.post("/open", response_model=ActionResponse)
async def open_url(request: OpenURLRequest) -> ActionResponse:
    """
    Open URL with smart fallback strategies.

    Strategies:
    1. If valid URL: Open directly
    2. If not valid: Try .com extension
    3. Return final status
    """
    try:
        logger.info(f"Open URL request: {request.url}")

        opener = SmartOpener(headless=request.headless)

        result = await opener.open_url(
            url=request.url,
            wait_seconds=request.wait_seconds,
            try_com_fallback=request.try_com_fallback,
        )

        return ActionResponse(
            status=result.get("status", "unknown"),
            message=result.get("message", "URL opened"),
            details=result,
        )

    except Exception as e:
        logger.error(f"Open URL error: {e}", exc_info=True)
        raise HTTPException(
            status_code=500,
            detail=f"URL opening failed: {str(e)}",
        )


# Element clicking endpoint (basic implementation)
@app.post("/click", response_model=ActionResponse)
async def click_element(request: ClickElementRequest) -> ActionResponse:
    """
    Click element on page (basic implementation).

    Note: This is a simplified implementation.
    For complex clicking scenarios, use YouTube handler or extend this.
    """
    try:
        logger.info(f"Click element request: {request.url} -> {request.selector}")

        from selenium import webdriver
        from selenium.webdriver.common.by import By
        from selenium.webdriver.support.ui import WebDriverWait
        from selenium.webdriver.support import expected_conditions as EC
        import asyncio

        # Setup driver
        options = webdriver.ChromeOptions()
        if request.headless:
            options.add_argument("--headless=new")
        options.add_argument("--no-sandbox")
        options.add_argument("--disable-dev-shm-usage")

        driver = webdriver.Chrome(options=options)

        try:
            # Open URL
            driver.get(request.url)

            # Wait before clicking
            if request.wait_before > 0:
                await asyncio.sleep(request.wait_before)

            # Find and click element
            element = WebDriverWait(driver, 10).until(
                EC.element_to_be_clickable((By.CSS_SELECTOR, request.selector))
            )

            element.click()

            # Wait after clicking
            if request.wait_after > 0:
                await asyncio.sleep(request.wait_after)

            # Get final URL
            final_url = driver.current_url

            return ActionResponse(
                status="success",
                message="Element clicked",
                details={
                    "url": request.url,
                    "selector": request.selector,
                    "final_url": final_url,
                },
            )

        finally:
            driver.quit()

    except Exception as e:
        logger.error(f"Click element error: {e}", exc_info=True)
        raise HTTPException(
            status_code=500,
            detail=f"Element clicking failed: {str(e)}",
        )


# Version endpoint
@app.get("/version")
async def version() -> Dict[str, str]:
    """Get service version."""
    return {
        "service": "browser-executor",
        "version": "1.0.0",
        "description": "Browser automation service",
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=8007,
        log_level="info",
        reload=False,
    )
