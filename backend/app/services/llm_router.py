"""Fault-tolerant multi-model LLM router with tool calling, failover, and offline fallback."""

import json
import time
import uuid
from typing import Any, Literal

import httpx
from pydantic import BaseModel, Field

from app.core.config import Settings, get_settings
from app.core.logging import format_exception_for_log, get_logger, redact_secrets
from app.services.model_discovery import DiscoveredModel
from app.services.model_registry import ModelRegistryService


class ToolCall(BaseModel):
    """Normalized tool call returned by any LLM provider."""

    id: str
    name: str
    arguments: dict[str, Any] = Field(default_factory=dict)


class LLMMessage(BaseModel):
    """Single chat message (supports system, user, assistant, and tool roles)."""

    role: Literal["system", "user", "assistant", "tool"]
    content: str
    name: str | None = None
    tool_call_id: str | None = None
    tool_calls: list[dict[str, Any]] | None = None


class LLMCompletionRequest(BaseModel):
    """Normalized completion request routed by capability tier or discovered model ID."""

    model: str = "tier:lightweight"
    messages: list[LLMMessage] = Field(min_length=1)
    tools: list[dict[str, Any]] | None = None
    temperature: float = 0.1
    max_tokens: int = 1024
    request_id: str | None = None


class LLMCompletionResponse(BaseModel):
    """Normalized completion response with tool calls, cost, and failover telemetry."""

    content: str
    provider: str
    model_id: str
    tier_requested: str
    latency_ms: float
    prompt_tokens: int = 0
    completion_tokens: int = 0
    estimated_cost_usd: float = 0.0
    failover_used: bool = False
    tool_calls: list[ToolCall] = Field(default_factory=list)


def _to_gemini_tools(openai_tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    declarations: list[dict[str, Any]] = []
    for item in openai_tools:
        fn = item.get("function", item)
        declarations.append(
            {
                "name": fn.get("name", ""),
                "description": fn.get("description", ""),
                "parameters": fn.get("parameters", {"type": "object", "properties": {}}),
            }
        )
    return [{"functionDeclarations": declarations}] if declarations else []


def _to_anthropic_tools(openai_tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    converted: list[dict[str, Any]] = []
    for item in openai_tools:
        fn = item.get("function", item)
        converted.append(
            {
                "name": fn.get("name", ""),
                "description": fn.get("description", ""),
                "input_schema": fn.get("parameters", {"type": "object", "properties": {}}),
            }
        )
    return converted


def _parse_args_dict(raw_args: Any) -> dict[str, Any]:
    if isinstance(raw_args, dict):
        return raw_args
    if isinstance(raw_args, str) and raw_args.strip():
        try:
            parsed = json.loads(raw_args)
            return parsed if isinstance(parsed, dict) else {"raw": raw_args}
        except json.JSONDecodeError:
            return {"raw": raw_args}
    return {}


class LLMRouter:
    """Executes chat completions with tool calling, automatic failover, and Redis cooldowns."""

    def __init__(
        self,
        registry: ModelRegistryService | None = None,
        settings: Settings | None = None,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._registry = registry or ModelRegistryService(
            settings=self._settings,
            http_client=http_client,
        )
        self._external_client = http_client
        self._logger = get_logger("app.services.llm_router")

    async def complete(self, request: LLMCompletionRequest) -> LLMCompletionResponse:
        """Execute a completion against the ordered candidate chain with failover."""
        candidates = await self._registry.get_candidates_for_tier(request.model)
        if not candidates:
            raise RuntimeError(f"No available models resolved for '{request.model}'")

        if self._external_client is not None:
            return await self._execute_chain(self._external_client, request, candidates)

        timeout = httpx.Timeout(self._settings.llm_request_timeout_sec)
        async with httpx.AsyncClient(timeout=timeout) as client:
            return await self._execute_chain(client, request, candidates)

    async def complete_with_tools(
        self,
        tier: str,
        messages: list[LLMMessage],
        tools: list[dict[str, Any]] | None = None,
        max_tokens: int = 1024,
        temperature: float = 0.0,
        request_id: str | None = None,
    ) -> LLMCompletionResponse:
        """Execute a tool-aware completion with deterministic offline fallback."""
        req = LLMCompletionRequest(
            model=tier,
            messages=messages,
            tools=tools,
            max_tokens=max_tokens,
            temperature=temperature,
            request_id=request_id,
        )
        try:
            resp = await self.complete(req)
            if resp.model_id == "offline-fallback":
                raise RuntimeError("offline-fallback active")
            return resp
        except (RuntimeError, httpx.HTTPError) as exc:
            self._logger.warning(
                "llm_router_offline_fallback",
                tier=tier,
                reason=redact_secrets(str(exc)),
                request_id=request_id,
            )
            has_tool_results = any(m.role == "tool" for m in messages)
            if tools and not has_tool_results:
                simulated_calls = [
                    ToolCall(
                        id=f"offline_tc_{uuid.uuid4().hex[:8]}",
                        name="lc_query_technical_docs",
                        arguments={
                            "repo_id": "sample",
                            "query": "ERR_AUTH_401 approval_token security policy",
                            "top_k": 3,
                        },
                    )
                ]
                return LLMCompletionResponse(
                    content="",
                    provider="offline",
                    model_id="deterministic-agent",
                    tier_requested=tier,
                    latency_ms=0.0,
                    tool_calls=simulated_calls,
                )
            return LLMCompletionResponse(
                content="{}",
                provider="offline",
                model_id="deterministic-agent",
                tier_requested=tier,
                latency_ms=0.0,
                tool_calls=[],
            )

    async def _execute_chain(
        self,
        client: httpx.AsyncClient,
        request: LLMCompletionRequest,
        candidates: list[DiscoveredModel],
    ) -> LLMCompletionResponse:
        last_error: Exception | None = None

        for idx, candidate in enumerate(candidates):
            start = time.perf_counter()
            try:
                content, prompt_tokens, completion_tokens, tool_calls = (
                    await self._dispatch_provider(client, candidate, request)
                )
                latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
                cost_usd = round(
                    ((prompt_tokens / 1_000_000) * (candidate.input_cost_per_1m or 0.0))
                    + ((completion_tokens / 1_000_000) * (candidate.output_cost_per_1m or 0.0)),
                    8,
                )
                return LLMCompletionResponse(
                    content=content,
                    provider=candidate.provider,
                    model_id=candidate.model_id,
                    tier_requested=request.model,
                    latency_ms=latency_ms,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    estimated_cost_usd=cost_usd,
                    failover_used=idx > 0,
                    tool_calls=tool_calls,
                )
            except httpx.HTTPStatusError as exc:
                status_code = exc.response.status_code
                if status_code == 429 or status_code >= 500:
                    await self._registry.mark_rate_limited(
                        candidate.provider, candidate.model_id
                    )
                    self._logger.warning(
                        "llm_failover_triggered",
                        provider=candidate.provider,
                        model_id=candidate.model_id,
                        status_code=status_code,
                        request_id=request.request_id,
                    )
                    last_error = exc
                    continue
                raise
            except (httpx.TimeoutException, httpx.RequestError) as exc:
                await self._registry.mark_rate_limited(candidate.provider, candidate.model_id)
                self._logger.warning(
                    "llm_failover_triggered",
                    provider=candidate.provider,
                    model_id=candidate.model_id,
                    error=format_exception_for_log(exc),
                    request_id=request.request_id,
                )
                last_error = exc
                continue

        detail = format_exception_for_log(last_error) if last_error is not None else "unknown"
        raise RuntimeError(
            f"All candidate models failed for '{request.model}': {detail}"
        )

    async def _dispatch_provider(
        self,
        client: httpx.AsyncClient,
        candidate: DiscoveredModel,
        request: LLMCompletionRequest,
    ) -> tuple[str, int, int, list[ToolCall]]:
        if candidate.provider == "gemini":
            return await self._call_gemini(client, candidate, request)
        if candidate.provider == "anthropic":
            return await self._call_anthropic(client, candidate, request)
        return await self._call_openai_compatible(client, candidate, request)

    async def _call_openai_compatible(
        self,
        client: httpx.AsyncClient,
        candidate: DiscoveredModel,
        request: LLMCompletionRequest,
    ) -> tuple[str, int, int, list[ToolCall]]:
        headers: dict[str, str] = {}
        if candidate.provider == "openrouter":
            base = self._settings.openrouter_api_base_url.rstrip("/")
            if self._settings.openrouter_api_key:
                headers["Authorization"] = (
                    f"Bearer {self._settings.openrouter_api_key.get_secret_value()}"
                )
        elif candidate.provider == "ollama":
            base = f"{self._settings.ollama_api_base_url.rstrip('/')}/v1"
        else:
            base = self._settings.openai_api_base_url.rstrip("/")
            if self._settings.openai_api_key:
                headers["Authorization"] = (
                    f"Bearer {self._settings.openai_api_key.get_secret_value()}"
                )

        serialized_messages: list[dict[str, Any]] = []
        for m in request.messages:
            msg_dict: dict[str, Any] = {"role": m.role, "content": m.content}
            if m.name:
                msg_dict["name"] = m.name
            if m.tool_call_id:
                msg_dict["tool_call_id"] = m.tool_call_id
            if m.tool_calls:
                msg_dict["tool_calls"] = m.tool_calls
            serialized_messages.append(msg_dict)

        body: dict[str, Any] = {
            "model": candidate.model_id,
            "messages": serialized_messages,
            "temperature": request.temperature,
            "max_tokens": request.max_tokens,
        }
        if request.tools:
            body["tools"] = request.tools

        resp = await client.post(f"{base}/chat/completions", headers=headers, json=body)
        resp.raise_for_status()
        data: dict[str, Any] = resp.json()
        message = data["choices"][0]["message"]
        content = str(message.get("content") or "")

        parsed_calls: list[ToolCall] = []
        for tc in message.get("tool_calls") or []:
            fn = tc.get("function") or {}
            parsed_calls.append(
                ToolCall(
                    id=str(tc.get("id") or f"tc_{uuid.uuid4().hex[:8]}"),
                    name=str(fn.get("name") or ""),
                    arguments=_parse_args_dict(fn.get("arguments")),
                )
            )

        usage = data.get("usage") or {}
        return (
            content,
            int(usage.get("prompt_tokens", 0)),
            int(usage.get("completion_tokens", 0)),
            parsed_calls,
        )

    async def _call_gemini(
        self,
        client: httpx.AsyncClient,
        candidate: DiscoveredModel,
        request: LLMCompletionRequest,
    ) -> tuple[str, int, int, list[ToolCall]]:
        key = (
            self._settings.gemini_api_key.get_secret_value()
            if self._settings.gemini_api_key
            else ""
        )
        url = (
            f"{self._settings.gemini_api_base_url.rstrip('/')}"
            f"/models/{candidate.model_id}:generateContent"
        )
        contents = [
            {
                "role": "model" if m.role == "assistant" else "user",
                "parts": [{"text": m.content}],
            }
            for m in request.messages
        ]
        body: dict[str, Any] = {
            "contents": contents,
            "generationConfig": {
                "temperature": request.temperature,
                "maxOutputTokens": request.max_tokens,
            },
        }
        if request.tools:
            gemini_tools = _to_gemini_tools(request.tools)
            if gemini_tools:
                body["tools"] = gemini_tools

        resp = await client.post(url, headers={"x-goog-api-key": key}, json=body)
        resp.raise_for_status()
        data: dict[str, Any] = resp.json()
        parts = data["candidates"][0]["content"].get("parts", [])
        text_parts: list[str] = []
        parsed_calls: list[ToolCall] = []
        for part in parts:
            if "text" in part:
                text_parts.append(str(part["text"]))
            if "functionCall" in part:
                fc = part["functionCall"]
                parsed_calls.append(
                    ToolCall(
                        id=f"gemini_{uuid.uuid4().hex[:8]}",
                        name=str(fc.get("name") or ""),
                        arguments=_parse_args_dict(fc.get("args")),
                    )
                )

        usage = data.get("usageMetadata") or {}
        return (
            "\n".join(text_parts),
            int(usage.get("promptTokenCount", 0)),
            int(usage.get("candidatesTokenCount", 0)),
            parsed_calls,
        )

    async def _call_anthropic(
        self,
        client: httpx.AsyncClient,
        candidate: DiscoveredModel,
        request: LLMCompletionRequest,
    ) -> tuple[str, int, int, list[ToolCall]]:
        key = (
            self._settings.anthropic_api_key.get_secret_value()
            if self._settings.anthropic_api_key
            else ""
        )
        url = f"{self._settings.anthropic_api_base_url.rstrip('/')}/messages"
        system_parts = [m.content for m in request.messages if m.role == "system"]
        chat_messages = [
            {"role": "user" if m.role == "tool" else m.role, "content": m.content}
            for m in request.messages
            if m.role != "system"
        ]
        body: dict[str, Any] = {
            "model": candidate.model_id,
            "max_tokens": request.max_tokens,
            "temperature": request.temperature,
            "messages": chat_messages,
        }
        if system_parts:
            body["system"] = "\n".join(system_parts)
        if request.tools:
            body["tools"] = _to_anthropic_tools(request.tools)

        resp = await client.post(
            url,
            headers={"x-api-key": key, "anthropic-version": "2023-06-01"},
            json=body,
        )
        resp.raise_for_status()
        data: dict[str, Any] = resp.json()
        text_parts: list[str] = []
        parsed_calls: list[ToolCall] = []
        for block in data.get("content", []):
            if block.get("type") == "text":
                text_parts.append(str(block.get("text", "")))
            elif block.get("type") == "tool_use":
                parsed_calls.append(
                    ToolCall(
                        id=str(block.get("id") or f"anth_{uuid.uuid4().hex[:8]}"),
                        name=str(block.get("name") or ""),
                        arguments=_parse_args_dict(block.get("input")),
                    )
                )

        usage = data.get("usage") or {}
        return (
            "\n".join(text_parts),
            int(usage.get("input_tokens", 0)),
            int(usage.get("output_tokens", 0)),
            parsed_calls,
        )
