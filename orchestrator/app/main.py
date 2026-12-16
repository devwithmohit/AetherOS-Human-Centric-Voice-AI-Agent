"""
Orchestrator Service - Command Processing Pipeline

Coordinates:
1. Intent classification
2. Tool selection
3. Command execution
4. Response generation
"""

import asyncio
import logging
import re
from datetime import datetime
from typing import Dict, Any, Optional
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import httpx

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(title="Orchestrator Service", version="1.0.0")

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Service URLs (from docker compose network)
INTENT_SERVICE_URL = "http://aether-intent:8006"
LLM_SERVICE_URL = "http://aether-llm:8004"
TOOL_REGISTRY_URL = "http://aether-tools:8005"
CONTEXT_MANAGER_URL = "http://aether-context:8008"
MEMORY_SERVICE_URL = "http://aether-memory:8010"


def extract_search_query(text: str, platform: str = "youtube") -> str:
    """
    Extract clean search query from user command.

    Removes command words like:
    - "play", "open", "search", "find", "show me"
    - "on youtube", "on spotify", "in youtube"
    - Platform names: "youtube", "spotify"

    Examples:
        "play ninja hattori on youtube" -> "ninja hattori"
        "open youtube and play despacito" -> "despacito"
        "search for bohemian rhapsody" -> "bohemian rhapsody"
    """
    # Convert to lowercase for matching
    query = text.lower().strip()

    # Remove common command prefixes
    command_words = [
        r"^play\s+",
        r"^open\s+",
        r"^search\s+(?:for\s+)?",
        r"^find\s+",
        r"^show\s+(?:me\s+)?",
        r"^watch\s+",
        r"^listen\s+(?:to\s+)?",
        r"^start\s+",
    ]

    for pattern in command_words:
        query = re.sub(pattern, "", query)

    # Remove platform references
    platform_patterns = [
        r"\s+on\s+youtube.*$",
        r"\s+in\s+youtube.*$",
        r"\s+on\s+spotify.*$",
        r"\s+in\s+spotify.*$",
        r"^youtube\s+",
        r"^spotify\s+",
        r"\s+youtube\s+",
        r"\s+spotify\s+",
    ]

    for pattern in platform_patterns:
        query = re.sub(pattern, " ", query)

    # Remove common connectors
    query = re.sub(r"\s+and\s+", " ", query)

    # Clean up extra spaces
    query = " ".join(query.split())

    # If nothing left, return original text
    if not query or len(query) < 2:
        # Fallback: try to extract quoted content
        quoted = re.findall(r"""["']([^"']+)["']""", text)
        if quoted:
            return quoted[0]
        return text

    return query


class ProcessRequest(BaseModel):
    """Request to process a user message."""

    text: str
    user_id: Optional[str] = None
    session_id: Optional[str] = None
    context: Optional[Dict[str, Any]] = None


class ProcessResponse(BaseModel):
    """Response from processing."""

    response: str
    intent: Optional[str] = None
    tool_used: Optional[str] = None
    executed: bool = False
    error: Optional[str] = None
    # Client-side execution instructions
    execute_on_client: Optional[bool] = None
    action: Optional[str] = None
    url: Optional[str] = None


@app.get("/health")
async def health():
    """Health check endpoint."""
    return {
        "status": "healthy",
        "service": "orchestrator",
        "version": "1.0.0",
        "timestamp": datetime.utcnow().isoformat(),
    }


class IntelligentResponse(BaseModel):
    """Enhanced response from intelligent processing."""

    response: str
    real_intent: str  # LLM's understanding of true intent
    reasoning: str  # Why LLM chose this path
    tools_selected: list[str] = []
    execution_plan: Optional[list[Dict[str, Any]]] = None
    executed: bool = False
    execute_on_client: Optional[bool] = None
    action: Optional[str] = None
    url: Optional[str] = None
    metadata: Optional[Dict[str, Any]] = None
    error: Optional[str] = None


async def get_conversation_context(session_id: str) -> Optional[list[Dict[str, str]]]:
    """Fetch conversation history from Context Manager (M8)."""
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.get(f"{CONTEXT_MANAGER_URL}/context/{session_id}")

            if response.status_code == 200:
                data = response.json()
                return data.get("messages", [])
            else:
                logger.warning(f"Context Manager returned {response.status_code}")
                return []

    except Exception as e:
        logger.error(f"Error fetching context: {e}")
        return []


async def get_user_memory(user_id: str) -> Dict[str, Any]:
    """Fetch user preferences and memories from Memory Service (M10)."""
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.get(f"{MEMORY_SERVICE_URL}/memory/{user_id}")

            if response.status_code == 200:
                return response.json()
            else:
                return {"preferences": {}, "memories": []}

    except Exception as e:
        logger.error(f"Error fetching memory: {e}")
        return {"preferences": {}, "memories": []}


async def get_available_tools() -> list[Dict[str, Any]]:
    """Fetch available tools from Tool Registry (M5)."""
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.get(f"{TOOL_REGISTRY_URL}/tools")

            if response.status_code == 200:
                data = response.json()
                return data.get("tools", [])
            else:
                # Return basic toolset
                return [
                    {
                        "name": "web_search",
                        "description": "Search the web for information",
                    },
                    {"name": "browser_opener", "description": "Open websites and apps"},
                    {
                        "name": "youtube_automation",
                        "description": "Play videos on YouTube",
                    },
                ]

    except Exception as e:
        logger.error(f"Error fetching tools: {e}")
        return [
            {"name": "web_search", "description": "Search the web"},
            {"name": "browser_opener", "description": "Open websites"},
        ]


async def call_llm_with_full_context(
    user_message: str,
    conversation_history: list,
    user_memory: Dict,
    available_tools: list,
) -> Dict[str, Any]:
    """
    Call LLM Service (M4) with enriched context for intelligent decision making.

    This is the BRAIN that understands real intent, context, and plans execution.
    """
    # Build enriched prompt for LLM
    system_prompt = f"""You are Aether, an intelligent voice assistant. You understand real user intent, not just literal commands.

AVAILABLE TOOLS:
{chr(10).join([f"- {tool['name']}: {tool['description']}" for tool in available_tools])}

USER PREFERENCES:
{user_memory.get("preferences", {})}

RECENT MEMORIES:
{user_memory.get("memories", [])[:3]}

YOUR TASK:
1. Understand the user's REAL intent (shopping, learning, entertainment, etc.)
2. Choose appropriate tool(s) to fulfill intent
3. Create multi-step execution plan if needed
4. Respond naturally and helpfully

RESPONSE FORMAT (JSON):
{{
    "real_intent": "shopping_research|learning|information|entertainment|navigation|...)",
    "reasoning": "Why you interpreted it this way",
    "tool_to_use": "web_search|youtube_automation|browser_opener|...",
    "execution_plan": [
        {{"step": 1, "action": "search", "query": "...", "filters": "..."}},
        {{"step": 2, "action": "open", "url": "..."}}
    ],
    "response_message": "Natural language response to user",
    "urgency": "high|medium|low"
}}

EXAMPLES:
User: "now search latest macbooks"
→ Intent: shopping_research (high urgency)
→ Tool: web_search
→ Plan: Search prices, reviews, specs
→ Response: "Finding latest MacBooks with prices and reviews..."

User: "mujhe MacBook lena hai"
→ Intent: purchase_intent
→ Tool: web_search + browser_opener
→ Plan: Compare prices, show buying options
→ Response: "I'll help you compare MacBook models and prices..."

User: "Python kaise sikhe"
→ Intent: learning
→ Tool: web_search
→ Plan: Find tutorials for beginners
→ Response: "Looking for Python beginner tutorials..."
"""

    # Add conversation history
    conversation_context = "\n".join(
        [
            f"{msg.get('role', 'user')}: {msg.get('content', '')}"
            for msg in conversation_history[-5:]  # Last 5 messages
        ]
    )

    full_prompt = f"""{system_prompt}

RECENT CONVERSATION:
{conversation_context}

USER MESSAGE: {user_message}

YOUR RESPONSE (JSON):"""

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.post(
                f"{LLM_SERVICE_URL}/generate",
                json={
                    "prompt": full_prompt,
                    "context": {
                        "user_message": user_message,
                        "tools": available_tools,
                        "memory": user_memory,
                    },
                    "max_tokens": 500,
                    "temperature": 0.7,
                },
            )

            if response.status_code == 200:
                data = response.json()
                # LLM service returns "text" field, not "response"
                llm_response_text = data.get("text", data.get("response", "{}"))

                logger.info(f"LLM raw response: {llm_response_text[:200]}")

                # Try to parse JSON from LLM response
                try:
                    import json

                    # Extract JSON if wrapped in markdown code blocks
                    if "```json" in llm_response_text:
                        json_start = llm_response_text.find("```json") + 7
                        json_end = llm_response_text.find("```", json_start)
                        llm_response_text = llm_response_text[
                            json_start:json_end
                        ].strip()
                    elif "```" in llm_response_text:
                        json_start = llm_response_text.find("```") + 3
                        json_end = llm_response_text.find("```", json_start)
                        llm_response_text = llm_response_text[
                            json_start:json_end
                        ].strip()

                    # Try direct JSON parse
                    llm_decision = json.loads(llm_response_text)
                    logger.info(
                        f"✅ Parsed LLM decision: {llm_decision.get('real_intent', 'unknown')}"
                    )
                    return llm_decision

                except (json.JSONDecodeError, ValueError) as e:
                    # Fallback: LLM service is placeholder - simulate intelligent response
                    logger.warning(
                        f"LLM response not JSON ({str(e)}), generating fallback response"
                    )

                    # Analyze user message for intent
                    user_lower = user_message.lower()

                    # Shopping/Research intent
                    if any(
                        word in user_lower
                        for word in [
                            "search",
                            "find",
                            "latest",
                            "best",
                            "price",
                            "buy",
                            "lena",
                            "purchase",
                        ]
                    ):
                        return {
                            "real_intent": "shopping_research",
                            "reasoning": "User wants to research/buy something (detected keywords: search/find/latest/buy)",
                            "tool_to_use": "web_search",
                            "execution_plan": [
                                {"step": 1, "action": "search", "query": user_message}
                            ],
                            "response_message": f"Searching for: {user_message}",
                            "urgency": "high",
                        }

                    # Learning intent
                    elif any(
                        word in user_lower
                        for word in ["learn", "tutorial", "how to", "sikhe", "kaise"]
                    ):
                        return {
                            "real_intent": "learning",
                            "reasoning": "User wants to learn something (detected keywords: learn/tutorial/kaise)",
                            "tool_to_use": "web_search",
                            "execution_plan": [
                                {
                                    "step": 1,
                                    "action": "search",
                                    "query": f"{user_message} tutorial",
                                }
                            ],
                            "response_message": f"Finding tutorials for: {user_message}",
                            "urgency": "medium",
                        }

                    # Entertainment/YouTube
                    elif any(
                        word in user_lower
                        for word in [
                            "play",
                            "video",
                            "watch",
                            "youtube",
                            "song",
                            "music",
                        ]
                    ):
                        return {
                            "real_intent": "entertainment",
                            "reasoning": "User wants entertainment (detected keywords: play/video/watch)",
                            "tool_to_use": "youtube_automation",
                            "execution_plan": [
                                {"step": 1, "action": "play", "query": user_message}
                            ],
                            "response_message": f"Playing: {user_message}",
                            "urgency": "medium",
                        }

                    # Default: web search
                    else:
                        return {
                            "real_intent": "general_query",
                            "reasoning": "General query, defaulting to web search",
                            "tool_to_use": "web_search",
                            "execution_plan": [
                                {"step": 1, "action": "search", "query": user_message}
                            ],
                            "response_message": f"Searching for: {user_message}",
                            "urgency": "medium",
                        }
            else:
                logger.warning(f"LLM service returned {response.status_code}")
                return {
                    "real_intent": "error",
                    "reasoning": "LLM service unavailable",
                    "response_message": "I'm having trouble understanding right now.",
                }

    except Exception as e:
        logger.error(f"Error calling LLM with context: {e}")
        return {
            "real_intent": "error",
            "reasoning": str(e),
            "response_message": "Sorry, I encountered an error processing your request.",
        }


@app.post("/process-intelligent", response_model=IntelligentResponse)
async def process_intelligent(request: ProcessRequest):
    """
    🧠 INTELLIGENT PROCESSING - LLM as Brain

    This is the NEW way: LLM understands real intent, uses context + memory,
    creates multi-step plans, and responds naturally.

    Flow:
    1. Fetch conversation context (M8)
    2. Fetch user memory (M10)
    3. Fetch available tools (M5)
    4. LLM analyzes with FULL context (M4)
    5. Execute LLM's plan (M7)
    6. Return intelligent response
    """
    try:
        logger.info(
            f"🧠 Intelligent processing: '{request.text}' from user: {request.user_id}"
        )

        # Step 1: Gather context
        session_id = request.session_id or request.user_id or "default"
        conversation_history = await get_conversation_context(session_id)

        # Step 2: Gather user memory
        user_id = request.user_id or "anonymous"
        user_memory = await get_user_memory(user_id)

        # Step 3: Get available tools
        available_tools = await get_available_tools()

        # Step 4: LLM decides what to do (BRAIN)
        llm_decision = await call_llm_with_full_context(
            request.text, conversation_history, user_memory, available_tools
        )

        logger.info(
            f"LLM decision: {llm_decision.get('real_intent')} - {llm_decision.get('reasoning')}"
        )

        # Step 5: Execute based on LLM's decision
        tool_to_use = llm_decision.get("tool_to_use", "none")
        response_message = llm_decision.get("response_message", "")
        execution_plan = llm_decision.get("execution_plan", [])

        # Execute search if needed
        if tool_to_use == "web_search":
            search_query = request.text
            if execution_plan and len(execution_plan) > 0:
                search_query = execution_plan[0].get("query", request.text)

            import urllib.parse

            query_encoded = urllib.parse.quote(search_query)

            return IntelligentResponse(
                response=response_message,
                real_intent=llm_decision.get("real_intent", "search"),
                reasoning=llm_decision.get("reasoning", ""),
                tools_selected=[tool_to_use],
                execution_plan=execution_plan,
                executed=True,
                execute_on_client=True,
                action="open_url",
                url=f"https://www.google.com/search?q={query_encoded}",
                metadata=llm_decision,
            )

        # Execute browser opener if needed
        elif tool_to_use == "browser_opener":
            target_url = "https://www.google.com"
            if execution_plan and len(execution_plan) > 0:
                target_url = execution_plan[0].get("url", target_url)

            return IntelligentResponse(
                response=response_message,
                real_intent=llm_decision.get("real_intent", "navigation"),
                reasoning=llm_decision.get("reasoning", ""),
                tools_selected=[tool_to_use],
                execution_plan=execution_plan,
                executed=True,
                execute_on_client=True,
                action="open_url",
                url=target_url,
                metadata=llm_decision,
            )

        # Execute YouTube automation if needed
        elif tool_to_use == "youtube_automation":
            import urllib.parse

            # Extract clean search query (remove "play", "on youtube", etc.)
            topic = extract_search_query(request.text, platform="youtube")

            # Override with execution plan if available
            if execution_plan and len(execution_plan) > 0:
                plan_query = execution_plan[0].get("query", "")
                if plan_query and plan_query != request.text:
                    # LLM provided a cleaner query
                    topic = extract_search_query(plan_query, platform="youtube")

            query = urllib.parse.quote(topic)

            return IntelligentResponse(
                response=response_message,
                real_intent=llm_decision.get("real_intent", "entertainment"),
                reasoning=llm_decision.get("reasoning", ""),
                tools_selected=[tool_to_use],
                execution_plan=execution_plan,
                executed=True,
                execute_on_client=True,
                action="youtube_play",
                url=f"https://www.youtube.com/results?search_query={query}",
                metadata={
                    **llm_decision,
                    "type": "multi_step",
                    "steps": [
                        {
                            "action": "open_tab",
                            "url": f"https://www.youtube.com/results?search_query={query}",
                            "message": "🔍 Searching YouTube...",
                        },
                        {
                            "action": "wait_for_selector",
                            "selector": "ytd-video-renderer",
                            "delay": 2000,
                            "message": "⏳ Loading results...",
                        },
                        {
                            "action": "click",
                            "selector": "ytd-video-renderer:first-child a#thumbnail",
                            "message": "🎬 Opening video...",
                        },
                        {
                            "action": "wait_for_selector",
                            "selector": ".html5-video-player",
                            "delay": 3000,
                            "message": "⏳ Loading video player...",
                        },
                        {
                            "action": "click",
                            "selector": "button.ytp-large-play-button, .ytp-play-button",
                            "message": "▶️ Starting playback...",
                            "optional": True,
                        },
                    ],
                    "topic": topic,
                },
            )

        # No execution needed - just respond
        else:
            return IntelligentResponse(
                response=response_message,
                real_intent=llm_decision.get("real_intent", "conversation"),
                reasoning=llm_decision.get("reasoning", ""),
                tools_selected=[],
                executed=False,
                metadata=llm_decision,
            )

    except Exception as e:
        logger.error(f"Error in intelligent processing: {e}", exc_info=True)
        return IntelligentResponse(
            response="I encountered an error while processing your request intelligently. Please try again.",
            real_intent="error",
            reasoning=str(e),
            error=str(e),
            executed=False,
        )


@app.post("/process", response_model=ProcessResponse)
async def process_message(request: ProcessRequest):
    """
    Process a user message through the full pipeline.

    Pipeline:
    1. Classify intent
    2. Select appropriate tool
    3. Execute command
    4. Generate response
    """
    try:
        logger.info(
            f"Processing message: '{request.text}' from user: {request.user_id}"
        )

        # Step 1: Classify intent
        intent = await classify_intent(request.text)
        logger.info(f"Intent classified: {intent}")

        # Step 2: Check for executable commands
        if intent in [
            "open_application",
            "web_navigation",
            "system_control",
            "weather_query",
            "youtube_play",
            "open_youtube_channel",
        ]:
            # Execute command
            result = await execute_command(request.text, intent)

            if result["success"]:
                return ProcessResponse(
                    response=result["message"],
                    intent=intent,
                    tool_used=result.get("tool"),
                    executed=True,
                    execute_on_client=result.get("execute_on_client"),
                    action=result.get("action"),
                    url=result.get("url"),
                )
            else:
                return ProcessResponse(
                    response=f"I tried to execute your command but encountered an issue: {result.get('error')}",
                    intent=intent,
                    executed=False,
                    error=result.get("error"),
                )

        # Step 3: For conversational intents, use LLM
        elif intent in ["question", "chat", "information"]:
            llm_response = await get_llm_response(request.text, request.context)
            return ProcessResponse(
                response=llm_response,
                intent=intent,
                executed=False,
            )

        # Default response
        else:
            return ProcessResponse(
                response=f"I understood your message: '{request.text}'. How can I help you with that?",
                intent=intent,
                executed=False,
            )

    except Exception as e:
        logger.error(f"Error processing message: {e}", exc_info=True)
        return ProcessResponse(
            response="I encountered an error while processing your request. Please try again.",
            error=str(e),
            executed=False,
        )


# Popular sites mapping for quick resolution
POPULAR_SITES = {
    "youtube": "https://www.youtube.com",
    "discord": "https://discord.com/app",
    "spotify": "https://open.spotify.com",
    "google": "https://www.google.com",
    "gmail": "https://mail.google.com",
    "github": "https://github.com",
    "twitter": "https://twitter.com",
    "facebook": "https://facebook.com",
    "instagram": "https://instagram.com",
    "reddit": "https://reddit.com",
    "netflix": "https://netflix.com",
    "amazon": "https://amazon.com",
    "whatsapp": "https://web.whatsapp.com",
    "linkedin": "https://linkedin.com",
    "twitch": "https://twitch.tv",
    "stackoverflow": "https://stackoverflow.com",
    "medium": "https://medium.com",
    "wikipedia": "https://wikipedia.org",
    "maps": "https://maps.google.com",
    "translate": "https://translate.google.com",
}


async def classify_intent(text: str) -> str:
    """Classify user intent using pattern matching and intent service."""
    text_lower = text.lower()

    # YouTube play sequence - "youtube play [topic]" or "open youtube and play [topic]"
    if re.search(
        r"\byoutube\b.*\b(play|search|find|dhundo|chalao|dikha)\b",
        text_lower,
    ) and not re.search(r"\b(how to|tutorial|guide)\b", text_lower):
        # Matches: "youtube play machayenge", "open youtube and play X", "youtube search X"
        return "youtube_play"

    # Open/navigation commands - comprehensive variations
    # Handles: "open youtube", "opening discord", "youtube khol do", "discord open karo"
    if re.search(
        r"\b(open|opening|launch|launching|start|starting|run|running|show|showing|"
        + r"redirect|redirecting|take me|bring|pull up|get me|go to|going to|visit|"
        + r"navigate|load|let\'s go|wanna go|need|trying to open|can we go|"
        + r"kholo|khol|kholdo|chalo|chalao|dikha|dikhao|karo|kardo|करो|कर दो|शुरू|खोलो|चलाओ|दिखाओ)\b",
        text_lower,
    ):
        # More liberal matching - if it mentions an action word, assume open_application
        # unless it's clearly a search or question
        if not re.search(
            r"\b(search|find|lookup|what|why|how|when|where)\b", text_lower
        ):
            return "open_application"

    # YouTube channel specific
    if (
        re.search(r"\b(channel|creator|youtuber)\b", text_lower)
        and "youtube" not in text_lower
    ):
        return "open_youtube_channel"

    # Weather queries
    if re.search(
        r"\b(weather|temperature|forecast|rain|sunny|climate|mausam)\b", text_lower
    ):
        return "weather_query"

    # Web search/navigation
    if re.search(
        r"\b(search|find|look up|google|lookup|search for|find me|show me)\b",
        text_lower,
    ):
        return "web_navigation"

    # Questions
    if re.search(
        r"\b(what|when|where|who|how|why|kya|kab|kahan|kaun|kaise|kyun)\b", text_lower
    ):
        return "question"

    if re.search(r"\b(hello|hi|hey|sup|yo|namaste|नमस्ते)\b", text_lower):
        return "greeting"

    # Default to chat
    return "chat"


async def execute_command(text: str, intent: str) -> Dict[str, Any]:
    """
    Execute a command based on intent and text.
    Returns execution instructions for the client to perform.
    """
    text_lower = text.lower()

    try:
        # YouTube play sequence - Multi-step automation
        if intent == "youtube_play":
            # Extract search topic from patterns like "open youtube and play carryminati"
            topic = extract_play_topic(text_lower)
            if topic:
                import urllib.parse

                query = urllib.parse.quote(topic)
                return {
                    "success": True,
                    "message": f"🎬 Opening YouTube and playing '{topic}'...",
                    "tool": "youtube_automation",
                    "action": "youtube_play",
                    "url": f"https://www.youtube.com/results?search_query={query}",
                    "execute_on_client": True,
                    "metadata": {
                        "type": "multi_step",
                        "steps": [
                            {
                                "action": "open_tab",
                                "url": f"https://www.youtube.com/results?search_query={query}",
                                "message": "🔍 Searching YouTube...",
                            },
                            {
                                "action": "wait_for_selector",
                                "selector": "ytd-video-renderer",
                                "delay": 2000,
                                "message": "⏳ Loading results...",
                            },
                            {
                                "action": "click",
                                "selector": "ytd-video-renderer:first-child a#thumbnail",
                                "message": "🎬 Opening video...",
                            },
                            {
                                "action": "wait_for_selector",
                                "selector": ".html5-video-player",
                                "delay": 3000,
                                "message": "⏳ Loading video player...",
                            },
                            {
                                "action": "click",
                                "selector": "button.ytp-large-play-button, .ytp-play-button",
                                "message": "▶️ Starting playback...",
                                "optional": True,
                            },
                        ],
                        "topic": topic,
                    },
                }
            else:
                return {
                    "success": False,
                    "error": "Could not extract topic to play",
                    "message": "What would you like me to play on YouTube?",
                }

        # Open application commands - Smart resolution
        if intent == "open_application":
            # Extract target from various patterns
            target = extract_target_site(text_lower)

            if target:
                # Check popular sites first (fast path)
                if target in POPULAR_SITES:
                    url = POPULAR_SITES[target]
                    return {
                        "success": True,
                        "message": f"✅ Opening {target.title()}...",
                        "tool": "browser_opener",
                        "action": "open_url",
                        "url": url,
                        "execute_on_client": True,
                    }

                # Try direct .com resolution
                else:
                    url = f"https://{target}.com"
                    return {
                        "success": True,
                        "message": f"✅ Opening {target.title()}...",
                        "tool": "browser_opener",
                        "action": "open_url",
                        "url": url,
                        "execute_on_client": True,
                    }

            # Fallback: open Google
            return {
                "success": True,
                "message": "✅ Opening browser...",
                "tool": "browser_opener",
                "action": "open_url",
                "url": "https://www.google.com",
                "execute_on_client": True,
            }

        # YouTube channel specific
        elif intent == "open_youtube_channel":
            channel_name = extract_channel_name(text_lower)
            if channel_name:
                # Search for channel on YouTube
                import urllib.parse

                query = urllib.parse.quote(f"{channel_name} channel")
                return {
                    "success": True,
                    "message": f"✅ Opening {channel_name}'s channel...",
                    "tool": "browser_opener",
                    "action": "open_url",
                    "url": f"https://www.youtube.com/results?search_query={query}",
                    "execute_on_client": True,
                }

        # Weather queries
        elif intent == "weather_query":
            # Extract location if present
            location = "your location"  # Could extract from text
            return {
                "success": True,
                "message": f"🌤️ Checking weather for {location}...",
                "tool": "weather_api",
                "action": "open_url",
                "url": "https://www.google.com/search?q=weather",
                "execute_on_client": True,
            }

        # Web navigation commands
        elif intent == "web_navigation":
            # First check if user wants to open a popular site (catch-all fallback)
            target = extract_target_site(text_lower)
            if target and target in POPULAR_SITES:
                url = POPULAR_SITES[target]
                return {
                    "success": True,
                    "message": f"✅ Opening {target.title()}...",
                    "tool": "browser_opener",
                    "action": "open_url",
                    "url": url,
                    "execute_on_client": True,
                }

            # Otherwise do web search
            search_terms = extract_search_terms(text)
            if search_terms:
                import urllib.parse

                query = urllib.parse.quote(search_terms)
                search_url = f"https://www.google.com/search?q={query}"
                return {
                    "success": True,
                    "message": f"🔍 Searching for '{search_terms}'...",
                    "tool": "web_search",
                    "action": "open_url",
                    "url": search_url,
                    "query": search_terms,
                    "execute_on_client": True,
                }

        # If we reach here, command recognized but not yet implemented
        return {
            "success": False,
            "error": "Command recognized but execution not yet implemented",
            "message": f"I recognized your command (intent: {intent}), but the execution module is still being developed.",
        }

    except Exception as e:
        logger.error(f"Error executing command: {e}")
        return {
            "success": False,
            "error": str(e),
            "message": "An error occurred while trying to execute your command.",
        }


def extract_target_site(text: str) -> Optional[str]:
    """Extract target site from command text."""
    # Check all popular sites first
    for site in POPULAR_SITES.keys():
        if site in text:
            return site

    # Try to extract from patterns like "open X" or "take me to X"
    # More liberal patterns to catch voice variations like "youtube khol do", "discord open karo"
    patterns = [
        # Standard patterns
        r"(?:open|opening|launch|redirect|take me to|go to|visit|navigate to|load|show|bring|pull up|get me to)\s+(?:up\s+)?([a-z0-9]+)",
        # Hinglish patterns: "youtube khol do", "discord kholo", "youtube kholdo" (no space)
        r"([a-z0-9]+)\s+(?:kholo|khol|kholdo|chalo|chalao|dikha|dikhao)(?:\s+(?:do|karo|de|दो|करो|दे))?",
        # Pattern: "discord open karo", "youtube start karo"
        r"([a-z0-9]+)\s+(?:open|start|launch)\s+(?:karo|kardo|kar do|करो|कर दो)",
        # Additional patterns
        r"(?:wanna go to|let'?s go to|need|trying to open)\s+([a-z0-9]+)",
    ]

    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE)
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


def extract_channel_name(text: str) -> Optional[str]:
    """Extract YouTube channel name from text."""
    # Patterns like "carryminati channel", "open xyz channel"
    patterns = [
        r"([a-z0-9_]+)\s+(?:channel|creator|youtuber|ka channel)",
        r"(?:open|show|dikha)\s+([a-z0-9_]+)\s+(?:channel|creator)",
    ]

    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            return match.group(1)

    return None


def extract_play_topic(text: str) -> Optional[str]:
    """Extract topic to play from 'open youtube and play X' commands."""
    # Patterns: "open youtube and play carryminati", "youtube play machayenge"
    patterns = [
        r"(?:play|search|find|dhundo|chalao)(?:\s+(?:for|me))?\s+(.+?)(?:\s+(?:on|in)\s+youtube)?$",
        r"youtube.*(?:and|then|aur)\s+(?:play|search|find)\s+(.+)$",
        r"(?:open|launch)\s+youtube.*(?:play|search)\s+(.+)$",
    ]

    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            topic = match.group(1).strip()
            # Clean up common trailing words
            topic = re.sub(
                r"\s+(please|pls|karo|do|dena)$", "", topic, flags=re.IGNORECASE
            )
            if topic and len(topic) > 1:
                return topic

    # Fallback: use robust extraction
    return extract_search_query(text, platform="youtube")


def extract_search_terms(text: str) -> Optional[str]:
    """Extract search terms from text."""
    # Remove common command words
    text_lower = text.lower()
    for phrase in [
        "search for",
        "find",
        "look up",
        "google",
        "search",
        "find me",
        "show me",
    ]:
        text_lower = text_lower.replace(phrase, "")

    return text_lower.strip() if text_lower.strip() else None


async def get_llm_response(text: str, context: Optional[Dict] = None) -> str:
    """Get response from LLM service."""
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(
                f"{LLM_SERVICE_URL}/generate",
                json={"prompt": text, "context": context or {}},
            )

            if response.status_code == 200:
                data = response.json()
                return data.get("response", "I'm not sure how to respond to that.")
            else:
                logger.warning(f"LLM service returned status {response.status_code}")
                return "I'm having trouble generating a response right now."

    except Exception as e:
        logger.error(f"Error calling LLM service: {e}")
        return "I'm processing your request, but my language model is temporarily unavailable."


@app.post("/process-llm", response_model=IntelligentResponse)
async def process_with_llm_engine(request: ProcessRequest):
    """
    🚀 LLM ENGINE PROCESSING - Pure LLM-Driven Orchestration

    This endpoint uses the new LLM engine with Mistral-7B for:
    - Pure LLM-driven decision making (no rule-based logic)
    - Multi-step tool planning
    - Adaptive re-planning on failures
    - Smart URL resolution
    - Memory-aware context

    Flow:
    1. Load LLM orchestrator
    2. Process command with full context
    3. LLM generates tool execution plan
    4. Execute tools sequentially
    5. Return comprehensive results
    """
    try:
        logger.info(
            f"🚀 LLM Engine processing: '{request.text}' from user: {request.user_id}"
        )

        # Import LLM engine
        import sys
        import os

        # Add parent directory to path for imports
        sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

        from llm_engine import get_orchestrator

        # Get orchestrator instance
        orchestrator = get_orchestrator()

        # Build session context
        session_context = request.context or {}
        if request.session_id:
            session_context["session_id"] = request.session_id

        # Process command through LLM engine
        result = await orchestrator.process_command(
            user_input=request.text,
            user_id=request.user_id or "default",
            session_context=session_context,
        )

        logger.info(f"LLM Engine result: {result.get('response')[:100]}...")

        # Check if execution includes client-side instructions
        execute_on_client = False
        action = None
        url = None
        metadata = None

        # Extract browser_open results for client execution
        for tool_result in result.get("results", []):
            if tool_result.get("tool") == "browser_open":
                execute_on_client = True
                action = "open_url"
                url = tool_result.get("url")
                break

        return IntelligentResponse(
            response=result.get("response", "Task completed"),
            real_intent=result.get("reasoning", "LLM determined intent"),
            reasoning=result.get("reasoning", ""),
            tools_selected=result.get("tools_selected", []),
            execution_plan=result.get("execution_plan"),
            executed=result.get("executed", False),
            execute_on_client=execute_on_client,
            action=action,
            url=url,
            metadata=metadata,
        )

    except ImportError as e:
        logger.error(f"LLM Engine not available: {e}")
        return IntelligentResponse(
            response="LLM engine is not available. Using fallback processing.",
            real_intent="error",
            reasoning="LLM dependencies not installed",
            error=str(e),
            executed=False,
        )

    except Exception as e:
        logger.error(f"LLM Engine error: {e}", exc_info=True)
        return IntelligentResponse(
            response="I encountered an error with the LLM engine. Please try again.",
            real_intent="error",
            reasoning=str(e),
            error=str(e),
            executed=False,
        )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8001)
