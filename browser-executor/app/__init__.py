"""
Browser Executor Package

Provides browser automation capabilities:
- YouTube auto-play handler
- Smart URL opening with fallback
- Element clicking
- FastAPI server
"""

from .youtube_handler import YouTubeHandler
from .smart_opener import SmartOpener, open_url

__all__ = [
    "YouTubeHandler",
    "SmartOpener",
    "open_url",
]

__version__ = "1.0.0"
