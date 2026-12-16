"""
LLM Engine for AetherOS Orchestrator

Handles LLM-driven decision making using Mistral-7B model.
Plans tool executions, adapts to failures, and generates natural responses.
"""

import json
import logging
from typing import Dict, Any, List, Optional
import asyncio
import httpx

from prompts.system_prompt import build_system_prompt, build_user_prompt

logger = logging.getLogger(__name__)


class LLMOrchestrator:
    """
    LLM-based orchestrator for command processing.

    Uses Mistral-7B to understand intent, plan tool execution,
    and generate natural language responses.
    """

    def __init__(
        self,
        model_path: str = "/models/mistral-7b-instruct-v0.2.Q4_K_M.gguf",
        memory_service_url: str = "http://memory-service:8010",
        search_service_url: str = "http://search-executor:8009",
        browser_service_url: str = "http://browser-executor:8007",
        os_service_url: str = "http://os-executor:8008",
    ):
        """
        Initialize LLM orchestrator.

        Args:
            model_path: Path to GGUF model file
            memory_service_url: Memory service URL
            search_service_url: Search service URL
            browser_service_url: Browser service URL
            os_service_url: OS executor service URL
        """
        self.model_path = model_path
        self.memory_service_url = memory_service_url
        self.search_service_url = search_service_url
        self.browser_service_url = browser_service_url
        self.os_service_url = os_service_url

        self.llm = None
        self._initialize_llm()

    def _initialize_llm(self):
        """Initialize the LLM model (lazy loading)."""
        try:
            from llama_cpp import Llama

            logger.info(f"Loading LLM model from: {self.model_path}")

            self.llm = Llama(
                model_path=self.model_path,
                n_ctx=4096,  # Context window
                n_threads=8,  # CPU threads
                n_gpu_layers=0,  # CPU only (set >0 if GPU available)
                verbose=False,
            )

            logger.info("LLM model loaded successfully")

        except ImportError:
            logger.warning("llama-cpp-python not installed, using mock LLM")
            self.llm = None

        except Exception as e:
            logger.error(f"Failed to load LLM model: {e}")
            self.llm = None

    async def process_command(
        self,
        user_input: str,
        user_id: str = "default",
        session_context: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Process user command using LLM reasoning.

        Flow:
        1. Fetch context from memory
        2. Build LLM prompt
        3. LLM generates plan
        4. Execute tools sequentially
        5. Return results

        Args:
            user_input: User's command
            user_id: User identifier
            session_context: Additional context

        Returns:
            Dict with response, reasoning, tools, results
        """
        # Step 1: Fetch memory context
        memory_data = await self._fetch_memory(user_id)

        # Step 2: Build prompt
        prompt = self._build_prompt(user_input, memory_data, session_context)

        # Step 3: LLM generates plan
        plan = await self._generate_plan(prompt)

        if not plan:
            # Fallback if LLM fails
            return {
                "reasoning": "LLM unavailable, using fallback",
                "response": "I'm processing your request with limited capabilities.",
                "tools_selected": [],
                "executed": False,
            }

        # Step 4: Execute tools
        results = []
        for i, tool_call in enumerate(plan.get("tools", [])):
            try:
                result = await self._execute_tool(tool_call, user_id)
                results.append(result)

                logger.info(
                    f"Tool {i + 1}/{len(plan['tools'])}: {tool_call['name']} -> {result.get('status')}"
                )

                # Adaptive execution: If tool fails, could re-plan here
                if result.get("status") == "failed" and not tool_call.get(
                    "optional", False
                ):
                    logger.warning(f"Critical tool failed: {tool_call['name']}")
                    # Could call _replan() here

            except Exception as e:
                logger.error(f"Tool execution failed: {tool_call['name']} - {e}")
                results.append(
                    {
                        "tool": tool_call["name"],
                        "status": "error",
                        "error": str(e),
                    }
                )

        # Step 5: Return comprehensive result
        return {
            "reasoning": plan.get("reasoning", ""),
            "response": plan.get("response", "Task completed"),
            "tools_selected": [t["name"] for t in plan.get("tools", [])],
            "execution_plan": plan.get("tools", []),
            "results": results,
            "executed": True,
        }

    async def _fetch_memory(self, user_id: str) -> Dict[str, Any]:
        """Fetch user memories and preferences."""
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                response = await client.get(
                    f"{self.memory_service_url}/memory/{user_id}",
                )

                if response.status_code == 200:
                    return response.json()

        except Exception as e:
            logger.debug(f"Memory fetch failed: {e}")

        return {
            "preferences": {},
            "recent_context": [],
        }

    def _build_prompt(
        self,
        user_input: str,
        memory_data: Dict[str, Any],
        session_context: Optional[Dict[str, Any]],
    ) -> str:
        """Build complete LLM prompt."""
        system_prompt = build_system_prompt()

        # Recent messages from context
        recent_messages = ""
        if session_context and "recent_messages" in session_context:
            recent_messages = "\n".join(
                f"{msg.get('role', 'user')}: {msg.get('content', '')}"
                for msg in session_context["recent_messages"][-5:]
            )

        user_prompt = build_user_prompt(
            user_input=user_input,
            recent_messages=recent_messages,
            user_preferences=memory_data.get("preferences", {}),
        )

        # Mistral format: <s>[INST] system + user [/INST]
        return f"<s>[INST] {system_prompt}\n\n{user_prompt} [/INST]"

    async def _generate_plan(self, prompt: str) -> Optional[Dict[str, Any]]:
        """Generate execution plan using LLM."""
        if not self.llm:
            logger.warning("LLM not available, using mock plan")
            return self._mock_plan(prompt)

        try:
            # Run LLM inference (synchronous, but fast with quantized model)
            response = await asyncio.to_thread(
                self.llm,
                prompt,
                max_tokens=1024,
                temperature=0.3,  # Low temp for consistent planning
                stop=["</s>", "USER:", "[INST]"],
            )

            generated_text = response["choices"][0]["text"]
            logger.debug(f"LLM output: {generated_text[:200]}...")

            # Parse JSON response
            plan = self._parse_llm_output(generated_text)
            return plan

        except Exception as e:
            logger.error(f"LLM generation failed: {e}")
            return self._mock_plan(prompt)

    def _parse_llm_output(self, text: str) -> Optional[Dict[str, Any]]:
        """Parse JSON from LLM output."""
        # Try to find JSON block
        json_start = text.find("{")
        json_end = text.rfind("}") + 1

        if json_start >= 0 and json_end > json_start:
            json_str = text[json_start:json_end]

            try:
                return json.loads(json_str)
            except json.JSONDecodeError as e:
                logger.error(f"JSON parse error: {e}")
                logger.debug(f"Raw JSON: {json_str}")

        return None

    def _mock_plan(self, prompt: str) -> Dict[str, Any]:
        """Generate mock plan when LLM unavailable (for testing)."""
        # Simple keyword-based fallback
        prompt_lower = prompt.lower()

        if "youtube" in prompt_lower or "play" in prompt_lower:
            return {
                "reasoning": "User wants YouTube video (mock plan)",
                "tools": [
                    {"name": "web_search", "params": {"query": "youtube video"}},
                ],
                "response": "I'll help you with that (mock mode)",
            }

        elif "search" in prompt_lower:
            return {
                "reasoning": "User wants web search (mock plan)",
                "tools": [
                    {"name": "web_search", "params": {"query": "search query"}},
                ],
                "response": "Searching for information (mock mode)",
            }

        else:
            return {
                "reasoning": "General command (mock plan)",
                "tools": [],
                "response": "I understand your request (mock mode)",
            }

    async def _execute_tool(
        self,
        tool_call: Dict[str, Any],
        user_id: str,
    ) -> Dict[str, Any]:
        """Execute a single tool call."""
        tool_name = tool_call.get("name")
        params = tool_call.get("params", {})

        logger.info(f"Executing tool: {tool_name} with params: {params}")

        if tool_name == "web_search":
            return await self._tool_web_search(params)

        elif tool_name == "browser_open":
            return await self._tool_browser_open(params)

        elif tool_name == "browser_click":
            return await self._tool_browser_click(params)

        elif tool_name == "os_command":
            return await self._tool_os_command(params)

        elif tool_name == "memory_recall":
            return await self._tool_memory_recall(user_id, params)

        elif tool_name == "memory_store":
            return await self._tool_memory_store(user_id, params)

        else:
            return {
                "tool": tool_name,
                "status": "error",
                "error": f"Unknown tool: {tool_name}",
            }

    async def _tool_web_search(self, params: Dict[str, Any]) -> Dict[str, Any]:
        """Execute web search tool."""
        query = params.get("query", "")

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.post(
                    f"{self.search_service_url}/search",
                    json={"query": query, "max_results": 5},
                )

                if response.status_code == 200:
                    data = response.json()
                    return {
                        "tool": "web_search",
                        "status": "success",
                        "results": data.get("results", []),
                    }

        except Exception as e:
            logger.error(f"Web search failed: {e}")

        return {
            "tool": "web_search",
            "status": "failed",
            "error": "Search service unavailable",
        }

    async def _tool_browser_open(self, params: Dict[str, Any]) -> Dict[str, Any]:
        """Execute browser open tool."""
        url = params.get("url", "")

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.post(
                    f"{self.browser_service_url}/open",
                    json={"url": url},
                )

                if response.status_code == 200:
                    return {
                        "tool": "browser_open",
                        "status": "success",
                        "url": url,
                    }

        except Exception as e:
            logger.error(f"Browser open failed: {e}")

        return {
            "tool": "browser_open",
            "status": "failed",
            "error": "Browser service unavailable",
        }

    async def _tool_browser_click(self, params: Dict[str, Any]) -> Dict[str, Any]:
        """Execute browser click tool."""
        selector = params.get("selector", "")

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.post(
                    f"{self.browser_service_url}/click",
                    json={"selector": selector},
                )

                if response.status_code == 200:
                    return {
                        "tool": "browser_click",
                        "status": "success",
                    }

        except Exception as e:
            logger.error(f"Browser click failed: {e}")

        return {
            "tool": "browser_click",
            "status": "failed",
            "error": "Click failed",
        }

    async def _tool_os_command(self, params: Dict[str, Any]) -> Dict[str, Any]:
        """Execute OS command tool."""
        command = params.get("command", "")
        args = params.get("args", [])

        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.post(
                    f"{self.os_service_url}/execute",
                    json={"command": command, "args": args},
                )

                if response.status_code == 200:
                    data = response.json()
                    return {
                        "tool": "os_command",
                        "status": "success",
                        "stdout": data.get("stdout", ""),
                        "stderr": data.get("stderr", ""),
                        "exit_code": data.get("exit_code", 0),
                    }

        except Exception as e:
            logger.error(f"OS command failed: {e}")

        return {
            "tool": "os_command",
            "status": "failed",
            "error": "OS executor unavailable",
        }

    async def _tool_memory_recall(
        self,
        user_id: str,
        params: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Execute memory recall tool."""
        query = params.get("query", "")

        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                response = await client.get(
                    f"{self.memory_service_url}/memory/{user_id}",
                    params={"query": query} if query else {},
                )

                if response.status_code == 200:
                    data = response.json()
                    return {
                        "tool": "memory_recall",
                        "status": "success",
                        "preferences": data.get("preferences", {}),
                        "episodes": data.get("episodes", []),
                    }

        except Exception as e:
            logger.error(f"Memory recall failed: {e}")

        return {
            "tool": "memory_recall",
            "status": "failed",
            "error": "Memory service unavailable",
        }

    async def _tool_memory_store(
        self,
        user_id: str,
        params: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Execute memory store tool."""
        content = params.get("content", "")
        memory_type = params.get("type", "episodic")

        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                response = await client.post(
                    f"{self.memory_service_url}/memory/{user_id}",
                    json={"content": content, "type": memory_type},
                )

                if response.status_code == 200:
                    data = response.json()
                    return {
                        "tool": "memory_store",
                        "status": "success",
                        "memory_id": data.get("memory_id", ""),
                    }

        except Exception as e:
            logger.error(f"Memory store failed: {e}")

        return {
            "tool": "memory_store",
            "status": "failed",
            "error": "Memory service unavailable",
        }


# Global orchestrator instance
_orchestrator_instance = None


def get_orchestrator() -> LLMOrchestrator:
    """Get or create global orchestrator instance."""
    global _orchestrator_instance

    if _orchestrator_instance is None:
        _orchestrator_instance = LLMOrchestrator()

    return _orchestrator_instance
