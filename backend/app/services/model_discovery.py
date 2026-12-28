"""Dynamic multi-provider LLM model discovery and cost/capability enrichment."""

import asyncio
from datetime import UTC, datetime
from typing import Any, Literal

import httpx
from pydantic import BaseModel, Field

from app.core.config import CapabilityTier, Settings, get_settings
from app.core.logging import get_logger

ModelStatus = Literal["DISCOVERED", "VERIFIED", "RATE_LIMITED", "UNAVAILABLE"]
ModelModality = Literal["chat", "embedding"]

_EXCLUDED_KEYWORDS: tuple[str, ...] = (
    "audio",
    "image",
    "vision-only",
    "tts",
    "whisper",
    "moderation",
    "dall-e",
    "sora",
    "realtime",
    "deprecated",
    "transcribe",
    "speech",
    "veo",
    "imagen",
    "robotics",
)

_EXCLUDED_MODES: frozenset[str] = frozenset(
    {"image_generation", "audio_transcription", "audio_speech", "moderation"}
)


class DiscoveredModel(BaseModel):
    """Normalized metadata for a dynamically discovered LLM or embedding model."""

    provider: str
    model_id: str
    canonical_id: str
    modality: ModelModality = "chat"
    context_window: int = 32768
    max_output_tokens: int | None = None
    input_cost_per_1m: float | None = None
    output_cost_per_1m: float | None = None
    supports_function_calling: bool = False
    is_free: bool = False
    status: ModelStatus = "DISCOVERED"


class TierResolution(BaseModel):
    """Resolved primary model and ordered fallback chain for a capability tier."""

    tier: CapabilityTier
    primary: DiscoveredModel | None = None
    fallback_chain: list[DiscoveredModel] = Field(default_factory=list)


class ModelCatalogSnapshot(BaseModel):
    """Point-in-time snapshot of all discovered models and tier assignments."""

    discovered_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    status: Literal["ok", "degraded", "empty"] = "ok"
    active_providers: list[str] = Field(default_factory=list)
    models: list[DiscoveredModel] = Field(default_factory=list)
    tiers: dict[CapabilityTier, TierResolution] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)


def _is_excluded_name(model_id: str) -> bool:
    lowered = model_id.lower()
    return any(keyword in lowered for keyword in _EXCLUDED_KEYWORDS)


def _is_embedding_name(model_id: str) -> bool:
    lowered = model_id.lower()
    return "embed" in lowered


def _to_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


class ModelDiscoveryService:
    """Probes active LLM provider APIs and joins live cost/capability metadata."""

    def __init__(
        self,
        settings: Settings | None = None,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._external_client = http_client
        self._logger = get_logger("app.services.model_discovery")

    async def discover(self) -> ModelCatalogSnapshot:
        """Probe configured providers and local Ollama concurrently."""
        configured = self._settings.configured_providers()
        warnings: list[str] = []

        if self._external_client is not None:
            return await self._run_discovery(self._external_client, configured, warnings)

        timeout = httpx.Timeout(self._settings.model_discovery_timeout_sec)
        async with httpx.AsyncClient(timeout=timeout) as client:
            return await self._run_discovery(client, configured, warnings)

    async def _run_discovery(
        self,
        client: httpx.AsyncClient,
        configured: list[str],
        warnings: list[str],
    ) -> ModelCatalogSnapshot:
        tasks: list[tuple[str, Any]] = []
        if "gemini" in configured:
            tasks.append(("gemini", self._fetch_gemini(client)))
        if "openai" in configured:
            tasks.append(("openai", self._fetch_openai(client)))
        if "anthropic" in configured:
            tasks.append(("anthropic", self._fetch_anthropic(client)))
        if "openrouter" in configured:
            tasks.append(("openrouter", self._fetch_openrouter(client)))

        # Always probe local Ollama with a short timeout
        tasks.append(("ollama", self._fetch_ollama(client)))
        cost_task = self._fetch_cost_registry(client)

        results = await asyncio.gather(
            *(coro for _, coro in tasks),
            cost_task,
            return_exceptions=True,
        )

        provider_results = results[:-1]
        cost_result = results[-1]

        cost_registry: dict[str, dict[str, Any]]
        if isinstance(cost_result, BaseException):
            warnings.append(f"Cost registry unavailable: {cost_result}")
            cost_registry = {}
        else:
            cost_registry = cost_result

        raw_models: list[DiscoveredModel] = []
        active_providers: list[str] = []

        for (provider_name, _), result in zip(tasks, provider_results, strict=True):
            if isinstance(result, BaseException):
                if provider_name != "ollama":
                    warnings.append(f"{provider_name} discovery failed: {result}")
                self._logger.warning(
                    "provider_discovery_failed",
                    provider=provider_name,
                    error=str(result),
                )
                continue
            if result:
                active_providers.append(provider_name)
                raw_models.extend(result)

        enriched = self._enrich_and_filter(raw_models, cost_registry)

        if not enriched and not configured:
            warnings.append("No LLM provider API keys configured and local Ollama unreachable.")
            return ModelCatalogSnapshot(
                status="empty",
                active_providers=active_providers,
                models=[],
                warnings=warnings,
            )

        status: Literal["ok", "degraded", "empty"] = (
            "ok" if enriched and not warnings else ("degraded" if enriched else "empty")
        )
        return ModelCatalogSnapshot(
            status=status,
            active_providers=active_providers,
            models=enriched,
            warnings=warnings,
        )

    async def _fetch_gemini(self, client: httpx.AsyncClient) -> list[DiscoveredModel]:
        key = (
            self._settings.gemini_api_key.get_secret_value()
            if self._settings.gemini_api_key
            else ""
        )
        url = f"{self._settings.gemini_api_base_url.rstrip('/')}/models"
        resp = await client.get(url, headers={"x-goog-api-key": key})
        resp.raise_for_status()
        payload = resp.json()

        models: list[DiscoveredModel] = []
        for item in payload.get("models", []):
            raw_name = str(item.get("name", ""))
            model_id = raw_name.removeprefix("models/")
            if not model_id or _is_excluded_name(model_id):
                continue
            methods = set(item.get("supportedGenerationMethods", []))
            if "embedContent" in methods and "generateContent" not in methods:
                modality: ModelModality = "embedding"
                supports_tools = False
            elif "generateContent" in methods:
                modality = "chat"
                supports_tools = True
            else:
                continue

            models.append(
                DiscoveredModel(
                    provider="gemini",
                    model_id=model_id,
                    canonical_id=f"gemini/{model_id}",
                    modality=modality,
                    context_window=int(item.get("inputTokenLimit") or 32768),
                    max_output_tokens=(
                        int(item["outputTokenLimit"]) if item.get("outputTokenLimit") else None
                    ),
                    supports_function_calling=supports_tools,
                )
            )
        return models

    async def _fetch_openai(self, client: httpx.AsyncClient) -> list[DiscoveredModel]:
        key = (
            self._settings.openai_api_key.get_secret_value()
            if self._settings.openai_api_key
            else ""
        )
        url = f"{self._settings.openai_api_base_url.rstrip('/')}/models"
        resp = await client.get(url, headers={"Authorization": f"Bearer {key}"})
        resp.raise_for_status()
        payload = resp.json()

        models: list[DiscoveredModel] = []
        for item in payload.get("data", []):
            model_id = str(item.get("id", ""))
            if not model_id or _is_excluded_name(model_id):
                continue
            is_embed = _is_embedding_name(model_id)
            models.append(
                DiscoveredModel(
                    provider="openai",
                    model_id=model_id,
                    canonical_id=f"openai/{model_id}",
                    modality="embedding" if is_embed else "chat",
                    supports_function_calling=not is_embed,
                )
            )
        return models

    async def _fetch_anthropic(self, client: httpx.AsyncClient) -> list[DiscoveredModel]:
        key = (
            self._settings.anthropic_api_key.get_secret_value()
            if self._settings.anthropic_api_key
            else ""
        )
        url = f"{self._settings.anthropic_api_base_url.rstrip('/')}/models"
        resp = await client.get(
            url,
            headers={
                "x-api-key": key,
                "anthropic-version": "2023-06-01",
            },
        )
        resp.raise_for_status()
        payload = resp.json()

        models: list[DiscoveredModel] = []
        for item in payload.get("data", []):
            model_id = str(item.get("id", ""))
            if not model_id or _is_excluded_name(model_id):
                continue
            models.append(
                DiscoveredModel(
                    provider="anthropic",
                    model_id=model_id,
                    canonical_id=f"anthropic/{model_id}",
                    modality="chat",
                    supports_function_calling=True,
                )
            )
        return models

    async def _fetch_openrouter(self, client: httpx.AsyncClient) -> list[DiscoveredModel]:
        headers: dict[str, str] = {}
        if self._settings.openrouter_api_key:
            headers["Authorization"] = (
                f"Bearer {self._settings.openrouter_api_key.get_secret_value()}"
            )
        url = f"{self._settings.openrouter_api_base_url.rstrip('/')}/models"
        resp = await client.get(url, headers=headers)
        resp.raise_for_status()
        payload = resp.json()

        models: list[DiscoveredModel] = []
        for item in payload.get("data", []):
            model_id = str(item.get("id", ""))
            if not model_id or _is_excluded_name(model_id):
                continue
            pricing = item.get("pricing") or {}
            prompt_per_tok = _to_float(pricing.get("prompt"))
            comp_per_tok = _to_float(pricing.get("completion"))
            in_1m = round(prompt_per_tok * 1_000_000, 6) if prompt_per_tok is not None else None
            out_1m = round(comp_per_tok * 1_000_000, 6) if comp_per_tok is not None else None
            supported_params = set(item.get("supported_parameters") or [])
            is_embed = _is_embedding_name(model_id)
            is_free = model_id.endswith(":free") or (in_1m == 0.0 and out_1m == 0.0)

            models.append(
                DiscoveredModel(
                    provider="openrouter",
                    model_id=model_id,
                    canonical_id=f"openrouter/{model_id}",
                    modality="embedding" if is_embed else "chat",
                    context_window=int(item.get("context_length") or 32768),
                    input_cost_per_1m=in_1m,
                    output_cost_per_1m=out_1m,
                    supports_function_calling=(
                        "tools" in supported_params if supported_params else not is_embed
                    ),
                    is_free=is_free,
                )
            )
        return models

    async def _fetch_ollama(self, client: httpx.AsyncClient) -> list[DiscoveredModel]:
        url = f"{self._settings.ollama_api_base_url.rstrip('/')}/api/tags"
        try:
            resp = await client.get(
                url,
                timeout=min(2.0, self._settings.model_discovery_timeout_sec),
            )
            resp.raise_for_status()
        except Exception:
            return []

        payload = resp.json()
        models: list[DiscoveredModel] = []
        for item in payload.get("models", []):
            model_id = str(item.get("name", ""))
            if not model_id or _is_excluded_name(model_id):
                continue
            is_embed = _is_embedding_name(model_id)
            models.append(
                DiscoveredModel(
                    provider="ollama",
                    model_id=model_id,
                    canonical_id=f"ollama/{model_id}",
                    modality="embedding" if is_embed else "chat",
                    input_cost_per_1m=0.0,
                    output_cost_per_1m=0.0,
                    supports_function_calling=not is_embed,
                    is_free=True,
                )
            )
        return models

    async def _fetch_cost_registry(self, client: httpx.AsyncClient) -> dict[str, dict[str, Any]]:
        resp = await client.get(self._settings.model_cost_registry_url)
        resp.raise_for_status()
        data = resp.json()
        if isinstance(data, dict):
            return {str(k): v for k, v in data.items() if isinstance(v, dict)}
        return {}

    def _enrich_and_filter(
        self,
        models: list[DiscoveredModel],
        cost_registry: dict[str, dict[str, Any]],
    ) -> list[DiscoveredModel]:
        result: list[DiscoveredModel] = []
        for model in models:
            if _is_excluded_name(model.model_id):
                continue

            cost_entry = (
                cost_registry.get(model.canonical_id)
                or cost_registry.get(model.model_id)
                or cost_registry.get(f"{model.provider}/{model.model_id}")
            )
            if cost_entry:
                mode = str(cost_entry.get("mode", "")).lower()
                if mode in _EXCLUDED_MODES:
                    continue
                if mode == "embedding":
                    model.modality = "embedding"
                    model.supports_function_calling = False

                in_tok = _to_float(cost_entry.get("input_cost_per_token"))
                out_tok = _to_float(cost_entry.get("output_cost_per_token"))
                if model.input_cost_per_1m is None and in_tok is not None:
                    model.input_cost_per_1m = round(in_tok * 1_000_000, 6)
                if model.output_cost_per_1m is None and out_tok is not None:
                    model.output_cost_per_1m = round(out_tok * 1_000_000, 6)

                max_in = cost_entry.get("max_input_tokens") or cost_entry.get("max_tokens")
                if max_in:
                    model.context_window = int(max_in)

                if "supports_function_calling" in cost_entry:
                    model.supports_function_calling = bool(
                        cost_entry["supports_function_calling"]
                    )

                if (
                    model.input_cost_per_1m == 0.0
                    and (model.output_cost_per_1m is None or model.output_cost_per_1m == 0.0)
                ):
                    model.is_free = True

            if model.modality == "chat" and not model.supports_function_calling:
                continue

            result.append(model)
        return result
