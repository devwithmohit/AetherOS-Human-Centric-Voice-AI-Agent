"""
YouTube Handler for Browser Automation

Handles YouTube-specific automation:
- Player state detection
- Auto-click play button if paused
- Keep browser open for specified duration
- Cleanup and close
"""

import asyncio
import logging
from typing import Dict, Any, Optional
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import (
    TimeoutException,
    NoSuchElementException,
)

logger = logging.getLogger(__name__)


class YouTubeHandler:
    """Handles YouTube video automation with auto-play."""

    def __init__(self, headless: bool = True):
        """
        Initialize YouTube handler.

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

        # Common options for stability
        options.add_argument("--no-sandbox")
        options.add_argument("--disable-dev-shm-usage")
        options.add_argument("--disable-gpu")
        options.add_argument("--disable-blink-features=AutomationControlled")
        options.add_argument("--window-size=1920,1080")

        # Disable automation flags
        options.add_experimental_option("excludeSwitches", ["enable-automation"])
        options.add_experimental_option("useAutomationExtension", False)

        # User agent
        options.add_argument(
            "user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        )

        driver = webdriver.Chrome(options=options)

        # Remove webdriver flag
        driver.execute_script(
            "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
        )

        return driver

    async def open_and_play(
        self,
        url: str,
        keep_open_seconds: int = 30,
        auto_play: bool = True,
    ) -> Dict[str, Any]:
        """
        Open YouTube URL and auto-play if needed.

        Args:
            url: YouTube video or search URL
            keep_open_seconds: How long to keep browser open
            auto_play: Whether to auto-click play button

        Returns:
            Dict with status, message, and details
        """
        try:
            logger.info(f"Opening YouTube URL: {url}")

            # Setup driver
            self.driver = self._setup_driver()

            # Navigate to URL
            self.driver.get(url)

            # Wait for page load
            await self._wait_for_page_load()

            # Get current URL after any redirects
            final_url = self.driver.current_url
            logger.info(f"Final URL: {final_url}")

            # Check if it's a video page
            is_video_page = "/watch?" in final_url

            result = {
                "status": "success",
                "message": "YouTube opened",
                "url": final_url,
                "is_video_page": is_video_page,
            }

            # If video page and auto_play enabled
            if is_video_page and auto_play:
                play_result = await self._handle_video_playback()
                result.update(play_result)

            # Keep browser open
            if keep_open_seconds > 0:
                logger.info(f"Keeping browser open for {keep_open_seconds}s")
                await asyncio.sleep(keep_open_seconds)

            return result

        except Exception as e:
            logger.error(f"YouTube automation error: {e}", exc_info=True)
            return {
                "status": "failed",
                "message": str(e),
                "error": str(e),
            }

        finally:
            self._cleanup()

    async def _wait_for_page_load(self, timeout: int = 10):
        """Wait for YouTube page to load."""
        try:
            # Wait for video player or search results
            WebDriverWait(self.driver, timeout).until(
                lambda d: d.execute_script("return document.readyState") == "complete"
            )

            # Additional wait for dynamic content
            await asyncio.sleep(2)

            logger.info("Page loaded successfully")

        except TimeoutException:
            logger.warning("Page load timeout, continuing anyway")

    async def _handle_video_playback(self) -> Dict[str, Any]:
        """
        Handle video playback - check state and click play if needed.

        Returns:
            Dict with playback status
        """
        try:
            # Wait for video player
            WebDriverWait(self.driver, 10).until(
                EC.presence_of_element_located((By.ID, "movie_player"))
            )

            logger.info("Video player found")

            # Get player state
            player_state = await self._get_player_state()

            logger.info(f"Player state: {player_state}")

            # Player states:
            # -1 = unstarted
            #  0 = ended
            #  1 = playing
            #  2 = paused
            #  3 = buffering
            #  5 = video cued

            if player_state in [-1, 0, 2, 5]:  # Not playing
                logger.info("Video not playing, attempting to start")

                # Try clicking play button
                play_clicked = await self._click_play_button()

                if play_clicked:
                    # Wait and verify playback started
                    await asyncio.sleep(1)
                    new_state = await self._get_player_state()

                    if new_state == 1:
                        return {
                            "playback": "started",
                            "message": "Video playing",
                            "auto_played": True,
                        }
                    else:
                        return {
                            "playback": "attempted",
                            "message": "Clicked play but state unclear",
                            "player_state": new_state,
                        }
                else:
                    return {
                        "playback": "failed",
                        "message": "Could not click play button",
                    }

            elif player_state == 1:
                return {
                    "playback": "already_playing",
                    "message": "Video already playing",
                }

            else:
                return {
                    "playback": "unknown",
                    "message": f"Unknown player state: {player_state}",
                    "player_state": player_state,
                }

        except TimeoutException:
            logger.warning("Video player not found")
            return {
                "playback": "no_player",
                "message": "Video player not found",
            }

        except Exception as e:
            logger.error(f"Playback handling error: {e}")
            return {
                "playback": "error",
                "message": str(e),
            }

    async def _get_player_state(self) -> int:
        """
        Get YouTube player state.

        Returns:
            Player state code (-1 to 5)
        """
        try:
            state = self.driver.execute_script(
                """
                try {
                    const player = document.getElementById('movie_player');
                    if (player && player.getPlayerState) {
                        return player.getPlayerState();
                    }
                    return -1;
                } catch (e) {
                    return -1;
                }
                """
            )
            return state if state is not None else -1

        except Exception as e:
            logger.debug(f"Could not get player state: {e}")
            return -1

    async def _click_play_button(self) -> bool:
        """
        Click YouTube play button.

        Tries multiple selectors and methods.

        Returns:
            True if clicked successfully
        """
        # Multiple selectors to try
        selectors = [
            "button.ytp-large-play-button",  # Large play button
            "button[aria-label='Play']",  # Aria label
            ".ytp-play-button",  # Small play button
        ]

        for selector in selectors:
            try:
                logger.debug(f"Trying selector: {selector}")

                # Find element
                element = self.driver.find_element(By.CSS_SELECTOR, selector)

                if element.is_displayed():
                    # Scroll into view
                    self.driver.execute_script(
                        "arguments[0].scrollIntoView({block: 'center'});", element
                    )

                    await asyncio.sleep(0.3)

                    # Click using JavaScript (more reliable)
                    self.driver.execute_script("arguments[0].click();", element)

                    logger.info(f"Clicked play button: {selector}")
                    return True

            except NoSuchElementException:
                continue
            except Exception as e:
                logger.debug(f"Click attempt failed for {selector}: {e}")
                continue

        # Try direct player API
        try:
            logger.debug("Trying player.playVideo() API")

            self.driver.execute_script(
                """
                try {
                    const player = document.getElementById('movie_player');
                    if (player && player.playVideo) {
                        player.playVideo();
                    }
                } catch (e) {
                    console.error('playVideo failed:', e);
                }
                """
            )

            await asyncio.sleep(0.5)

            # Check if it worked
            state = await self._get_player_state()
            if state == 1:
                logger.info("Successfully started via player.playVideo()")
                return True

        except Exception as e:
            logger.debug(f"player.playVideo() failed: {e}")

        logger.warning("All play button click attempts failed")
        return False

    def _cleanup(self):
        """Close browser and cleanup resources."""
        if self.driver:
            try:
                self.driver.quit()
                logger.info("Browser closed")
            except Exception as e:
                logger.error(f"Cleanup error: {e}")
            finally:
                self.driver = None
