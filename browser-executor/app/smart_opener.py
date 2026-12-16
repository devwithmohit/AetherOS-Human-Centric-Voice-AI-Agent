"""
Smart URL Opener

Opens URLs with fallback strategies:
- Direct URL opening
- .com extension fallback
- Integration with orchestrator's smart navigation
"""

import asyncio
import logging
import re
from typing import Dict, Any, Optional
from urllib.parse import urlparse

from selenium import webdriver
from selenium.webdriver.support.ui import WebDriverWait
from selenium.common.exceptions import (
    TimeoutException,
    WebDriverException,
)

logger = logging.getLogger(__name__)


class SmartOpener:
    """Smart URL opener with fallback strategies."""

    def __init__(self, headless: bool = True):
        """
        Initialize smart opener.

        Args:
            headless: Run browser in headless mode
        """
        self.headless = headless
        self.driver: Optional[webdriver.Chrome] = None

    def _setup_driver(self) -> webdriver.Chrome:
        """Setup Chrome WebDriver with appropriate options."""
        options = webdriver.ChromeOptions()

        if self.headless:
            options.add_argument("--headless=new")

        # Common options
        options.add_argument("--no-sandbox")
        options.add_argument("--disable-dev-shm-usage")
        options.add_argument("--disable-gpu")
        options.add_argument("--window-size=1920,1080")

        # Disable automation flags
        options.add_experimental_option("excludeSwitches", ["enable-automation"])
        options.add_experimental_option("useAutomationExtension", False)

        driver = webdriver.Chrome(options=options)

        # Remove webdriver flag
        driver.execute_script(
            "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
        )

        return driver

    def is_valid_url(self, text: str) -> bool:
        """
        Check if text is a valid URL.

        Args:
            text: Text to validate

        Returns:
            True if valid URL
        """
        try:
            result = urlparse(text)
            return all([result.scheme, result.netloc])
        except Exception:
            return False

    def normalize_url(self, url: str) -> str:
        """
        Normalize URL by adding scheme if missing.

        Args:
            url: URL to normalize

        Returns:
            Normalized URL with scheme
        """
        url = url.strip()

        # Already has scheme
        if url.startswith(("http://", "https://")):
            return url

        # Add https by default
        return f"https://{url}"

    def try_com_extension(self, name: str) -> str:
        """
        Try adding .com extension to name.

        Args:
            name: Site name (e.g., "github", "spotify")

        Returns:
            URL with .com extension
        """
        # Remove any existing TLD
        name = re.sub(r"\.(com|org|net|io|co|in)$", "", name.lower())

        # Add .com
        return f"https://{name}.com"

    async def open_url(
        self,
        url: str,
        wait_seconds: int = 3,
        try_com_fallback: bool = True,
    ) -> Dict[str, Any]:
        """
        Open URL with smart fallback strategies.

        Strategies:
        1. If valid URL: Open directly
        2. If not URL: Try .com extension
        3. Return final status

        Args:
            url: URL or site name to open
            wait_seconds: How long to wait after opening
            try_com_fallback: Try .com extension if not valid URL

        Returns:
            Dict with status and details
        """
        try:
            logger.info(f"Opening URL: {url}")

            # Setup driver
            self.driver = self._setup_driver()

            # Determine URL to open
            target_url = url
            strategy = "direct"

            # Check if valid URL
            if not self.is_valid_url(url):
                logger.info(f"Not a valid URL: {url}")

                if try_com_fallback:
                    # Try .com extension
                    target_url = self.try_com_extension(url)
                    strategy = "com_extension"
                    logger.info(f"Trying .com extension: {target_url}")
                else:
                    # Normalize (add https://)
                    target_url = self.normalize_url(url)
                    strategy = "normalized"
            else:
                # Normalize to ensure scheme
                target_url = self.normalize_url(url)

            # Open URL
            logger.info(f"Navigating to: {target_url}")
            self.driver.get(target_url)

            # Wait for page load
            await self._wait_for_page_load()

            # Get final URL after redirects
            final_url = self.driver.current_url

            # Get page title
            try:
                title = self.driver.title
            except Exception:
                title = None

            # Check if page loaded successfully
            is_error_page = self._is_error_page()

            # Wait additional time if specified
            if wait_seconds > 0:
                await asyncio.sleep(wait_seconds)

            result = {
                "status": "success" if not is_error_page else "failed",
                "requested_url": url,
                "target_url": target_url,
                "final_url": final_url,
                "title": title,
                "strategy": strategy,
                "is_error_page": is_error_page,
            }

            logger.info(f"URL opened: {final_url}")
            logger.info(f"Page title: {title}")

            return result

        except TimeoutException:
            logger.error(f"Timeout loading URL: {url}")
            return {
                "status": "timeout",
                "message": "Page load timeout",
                "requested_url": url,
            }

        except WebDriverException as e:
            logger.error(f"WebDriver error: {e}")
            return {
                "status": "failed",
                "message": str(e),
                "requested_url": url,
            }

        except Exception as e:
            logger.error(f"URL opening error: {e}", exc_info=True)
            return {
                "status": "failed",
                "message": str(e),
                "error": str(e),
                "requested_url": url,
            }

        finally:
            self._cleanup()

    async def _wait_for_page_load(self, timeout: int = 10):
        """Wait for page to load completely."""
        try:
            # Wait for document ready
            WebDriverWait(self.driver, timeout).until(
                lambda d: d.execute_script("return document.readyState") == "complete"
            )

            # Additional wait for dynamic content
            await asyncio.sleep(1)

            logger.debug("Page load complete")

        except TimeoutException:
            logger.warning("Page load timeout, continuing anyway")

    def _is_error_page(self) -> bool:
        """
        Check if current page is an error page.

        Returns:
            True if error page detected
        """
        try:
            # Check page source for common error indicators
            page_source = self.driver.page_source.lower()

            error_indicators = [
                "404 not found",
                "page not found",
                "this site can't be reached",
                "err_name_not_resolved",
                "dns_probe_finished_nxdomain",
                "connection timed out",
                "err_connection_refused",
            ]

            for indicator in error_indicators:
                if indicator in page_source:
                    logger.warning(f"Error page detected: {indicator}")
                    return True

            return False

        except Exception as e:
            logger.debug(f"Error page detection failed: {e}")
            return False

    def _cleanup(self):
        """Close browser and cleanup resources."""
        if self.driver:
            try:
                self.driver.quit()
                logger.debug("Browser closed")
            except Exception as e:
                logger.error(f"Cleanup error: {e}")
            finally:
                self.driver = None


async def open_url(
    url: str,
    headless: bool = True,
    wait_seconds: int = 3,
    try_com_fallback: bool = True,
) -> Dict[str, Any]:
    """
    Convenience function to open URL with smart fallback.

    Args:
        url: URL or site name to open
        headless: Run browser in headless mode
        wait_seconds: How long to wait after opening
        try_com_fallback: Try .com extension if not valid URL

    Returns:
        Dict with status and details
    """
    opener = SmartOpener(headless=headless)
    return await opener.open_url(url, wait_seconds, try_com_fallback)
