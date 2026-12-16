"""
Smart Navigation Module

Handles intelligent website opening with fallback chain:
1. Try direct URL (if looks like domain)
2. Try adding .com
3. Search and extract best result
4. LLM picks from search results
"""

import re
from typing import Dict, Any, Optional
import httpx
import logging

logger = logging.getLogger(__name__)

# Popular sites mapping (fast path)
POPULAR_SITES = {
    "youtube": "https://www.youtube.com",
    "discord": "https://discord.com/app",
    "spotify": "https://open.spotify.com",
    "google": "https://www.google.com",
    "gmail": "https://mail.google.com",
    "github": "https://github.com",
    "twitter": "https://twitter.com",
    "x": "https://x.com",
    "facebook": "https://facebook.com",
    "instagram": "https://instagram.com",
    "reddit": "https://reddit.com",
    "netflix": "https://netflix.com",
    "amazon": "https://amazon.com",
    "whatsapp": "https://web.whatsapp.com",
    "linkedin": "https://linkedin.com",
    "twitch": "https://twitch.tv",
    "stackoverflow": "https://stackoverflow.com",
    "stack overflow": "https://stackoverflow.com",
    "medium": "https://medium.com",
    "wikipedia": "https://wikipedia.org",
    "maps": "https://maps.google.com",
    "translate": "https://translate.google.com",
}


async def smart_open_url(
    target: str,
    search_executor_url: str = "http://search-executor:8009",
    context: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Intelligently open a website with fallback chain.

    Args:
        target: Website name/URL to open
        search_executor_url: Search service URL
        context: Additional context (user preferences, etc.)

    Returns:
        Dict with status, url, and message
    """
    target_lower = target.lower().strip()

    # Step 1: Check popular sites (fast path)
    if target_lower in POPULAR_SITES:
        url = POPULAR_SITES[target_lower]
        logger.info(f"Using popular site mapping: {target} -> {url}")
        return {
            "status": "success",
            "url": url,
            "message": f"Opening {target.title()}",
            "method": "popular_sites",
        }

    # Step 2: Check if already valid URL
    if target.startswith("http://") or target.startswith("https://"):
        logger.info(f"Valid URL provided: {target}")
        return {
            "status": "success",
            "url": target,
            "message": f"Opening URL",
            "method": "direct_url",
        }

    # Step 3: Try adding .com to simple names
    if not "." in target_lower and " " not in target_lower:
        test_url = f"https://{target_lower}.com"

        # Quick DNS check (optional - could verify site exists)
        logger.info(f"Trying .com extension: {test_url}")
        return {
            "status": "success",
            "url": test_url,
            "message": f"Opening {target.title()}",
            "method": "com_extension",
        }

    # Step 4: Search fallback
    logger.info(f"Using search fallback for: {target}")
    search_query = f"{target} official website"

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(
                f"{search_executor_url}/search",
                json={"query": search_query, "max_results": 5},
            )

            if response.status_code == 200:
                search_results = response.json().get("results", [])

                if search_results:
                    # Extract best URL (first result for now)
                    # TODO: Use LLM to pick best result
                    best_result = search_results[0]
                    best_url = best_result.get("url", best_result.get("link"))

                    logger.info(f"Search found: {best_url}")
                    return {
                        "status": "success",
                        "url": best_url,
                        "message": f"Found {target}",
                        "method": "search",
                        "search_results": search_results,
                    }

    except Exception as e:
        logger.error(f"Search fallback failed: {e}")

    # Step 5: Final fallback - Google search URL
    import urllib.parse

    search_url = f"https://www.google.com/search?q={urllib.parse.quote(target)}"

    return {
        "status": "fallback",
        "url": search_url,
        "message": f"Searching for {target}",
        "method": "google_search",
    }


def extract_target_site(text: str) -> Optional[str]:
    """
    Extract target site from command text.

    Examples:
        "open spotify" -> "spotify"
        "youtube khol do" -> "youtube"
        "take me to reddit" -> "reddit"

    Args:
        text: User command text

    Returns:
        Extracted site name or None
    """
    text_lower = text.lower().strip()

    # Check all popular sites first
    for site in POPULAR_SITES.keys():
        if site in text_lower:
            return site

    # Try to extract from patterns
    patterns = [
        # Standard patterns
        r"(?:open|opening|launch|redirect|take me to|go to|visit|navigate to|load|show|bring|pull up|get me to)\s+(?:up\s+)?([a-z0-9]+)",
        # Hinglish patterns
        r"([a-z0-9]+)\s+(?:kholo|khol|kholdo|chalo|chalao|dikha|dikhao)(?:\s+(?:do|karo|de))?",
        # Additional patterns
        r"(?:wanna go to|let'?s go to|need|trying to open)\s+([a-z0-9]+)",
    ]

    for pattern in patterns:
        match = re.search(pattern, text_lower, re.IGNORECASE)
        if match:
            potential_site = match.group(1).lower().strip()

            # Filter out common words
            common_words = [
                "to",
                "the",
                "a",
                "an",
                "me",
                "my",
                "is",
                "and",
                "or",
                "up",
                "it",
                "be",
            ]

            if potential_site not in common_words and len(potential_site) > 2:
                return potential_site

    return None


async def get_youtube_url(
    query: str, search_executor_url: str = "http://search-executor:8009"
) -> str:
    """
    Get YouTube URL for search query.

    Args:
        query: Search query
        search_executor_url: Search service URL

    Returns:
        YouTube search or video URL
    """
    import urllib.parse

    # Try searching for video
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(
                f"{search_executor_url}/search",
                json={"query": f"{query} youtube", "max_results": 5},
            )

            if response.status_code == 200:
                results = response.json().get("results", [])

                # Find first YouTube video URL
                for result in results:
                    url = result.get("url", result.get("link", ""))
                    if "youtube.com/watch" in url or "youtu.be/" in url:
                        logger.info(f"Found YouTube video: {url}")
                        return url

    except Exception as e:
        logger.error(f"YouTube search failed: {e}")

    # Fallback to YouTube search URL
    encoded_query = urllib.parse.quote(query)
    return f"https://www.youtube.com/results?search_query={encoded_query}"
