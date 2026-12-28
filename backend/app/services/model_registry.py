"""Tier ranker, 5-token smoke-test gate, and Redis-backed model registry."""

import httpx
import redis.asyncio as aioredis

from app.core.config import CapabilityTier, Settings, get_settings
from app.core.logging import format_exception_for_log, get_logger
from app.db.redis import get_redis_client
from app.services.model_discovery import (
    DiscoveredModel,
    ModelCatalogSnapshot,
    ModelDiscoveryService,
    TierResolution,
)

_PRIMARY_PROVIDERS: frozenset[str] = frozenset({"gemini", "openai", "anthropic"})


def _total_cost(model: DiscoveredModel) -> float:
    if model.input_cost_per_1m is None and model.output_cost_per_1m is None:
        return 999_999.0
    return (model.input_cost_per_1m or 0.0) + (model.output_cost_per_1m or 0.0)


class ModelRegistryService:
    """Manages dynamic tier ranking, smoke testing, Redis caching, and cooldowns."""

    def __init__(
        self,
        settings: Settings | None = None,
        discovery_service: ModelDiscoveryService | None = None,
        redis_client: aioredis.Redis | None = None,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._discovery = discovery_service or ModelDiscoveryService(
            settings=self._settings,
            http_client=http_client,
        )
        self._redis = redis_client
        self._http_client = http_client
        self._logger = get_logger("app.services.model_registry")

    def _get_redis(self) -> aioredis.Redis:
        return self._redis or get_redis_client()

    def rank_tiers(self, models: list[DiscoveredModel]) -> dict[CapabilityTier, TierResolution]:
        """Rank discovered models into the four capability tiers purely from metadata."""
        chat_models = [
            m
            for m in models
            if m.modality == "chat"
            and m.supports_function_calling
            and m.status != "UNAVAILABLE"
        ]
        min_ctx = self._settings.min_lightweight_context_tokens

        lightweight_pool = sorted(
            [m for m in chat_models if m.context_window >= min_ctx],
            key=lambda m: (
                0 if m.is_free else 1,
                _total_cost(m),
                -m.context_window,
            ),
        )

        balanced_pool = sorted(
            [m for m in chat_models if m.context_window >= min_ctx],
            key=lambda m: (
                0 if m.provider in _PRIMARY_PROVIDERS else 1,
                -m.context_window,
                -(m.input_cost_per_1m or 0.0),
            ),
        )

        free_pool = sorted(
            [
                m
                for m in chat_models
                if m.is_free
                or m.provider == "ollama"
                or m.model_id.endswith(":free")
                or _total_cost(m) == 0.0
            ],
            key=lambda m: (
                0 if m.provider == "ollama" else 1,
                -m.context_window,
            ),
        )

        embedding_pool = sorted(
            [m for m in models if m.modality == "embedding" and m.status != "UNAVAILABLE"],
            key=lambda m: (
                m.input_cost_per_1m if m.input_cost_per_1m is not None else 999_999.0,
                -m.context_window,
            ),
        )

        def _make_resolution(
            tier: CapabilityTier, pool: list[DiscoveredModel]
        ) -> TierResolution:
            copies = [m.model_copy() for m in pool]
            return TierResolution(
                tier=tier,
                primary=copies[0] if copies else None,
                fallback_chain=copies[1:],
            )

        return {
            "tier:lightweight": _make_resolution("tier:lightweight", lightweight_pool),
            "tier:balanced": _make_resolution("tier:balanced", balanced_pool),
            "tier:free-fallback": _make_resolution("tier:free-fallback", free_pool),
            "tier:embedding": _make_resolution("tier:embedding", embedding_pool),
        }

    async def smoke_test_model(self, candidate: DiscoveredModel) -> bool:
        """Send a minimal 5-token probe to verify a candidate model responds HTTP 200."""
        if self._http_client is not None:
            return await self._probe_candidate(self._http_client, candidate)

        timeout = httpx.Timeout(self._settings.model_smoke_test_timeout_sec)
        async with httpx.AsyncClient(timeout=timeout) as client:
            return await self._probe_candidate(client, candidate)

    async def _probe_candidate(
        self, client: httpx.AsyncClient, candidate: DiscoveredModel
    ) -> bool:
        try:
            resp = await self._send_smoke_request(client, candidate)
            if resp.status_code == 200:
                candidate.status = "VERIFIED"
                return True
            if resp.status_code == 429:
                candidate.status = "RATE_LIMITED"
            else:
                candidate.status = "UNAVAILABLE"
            return False
        except Exception as exc:
            self._logger.warning(
                "smoke_test_failed",
                provider=candidate.provider,
                model_id=candidate.model_id,
                error=format_exception_for_log(exc),
            )
            candidate.status = "UNAVAILABLE"
            return False

    async def _send_smoke_request(
        self, client: httpx.AsyncClient, candidate: DiscoveredModel
    ) -> httpx.Response:
        provider = candidate.provider
        if provider == "gemini":
            key = (
                self._settings.gemini_api_key.get_secret_value()
                if self._settings.gemini_api_key
                else ""
            )
            url = (
                f"{self._settings.gemini_api_base_url.rstrip('/')}"
                f"/models/{candidate.model_id}:generateContent"
            )
            return await client.post(
                url,
                headers={"x-goog-api-key": key},
                json={
                    "contents": [{"parts": [{"text": "ping"}]}],
                    "generationConfig": {"maxOutputTokens": 5},
                },
            )

        if provider == "anthropic":
            key = (
                self._settings.anthropic_api_key.get_secret_value()
                if self._settings.anthropic_api_key
                else ""
            )
            url = f"{self._settings.anthropic_api_base_url.rstrip('/')}/messages"
            return await client.post(
                url,
                headers={"x-api-key": key, "anthropic-version": "2023-06-01"},
                json={
                    "model": candidate.model_id,
                    "max_tokens": 5,
                    "messages": [{"role": "user", "content": "ping"}],
                },
            )

        if provider == "ollama":
            url = f"{self._settings.ollama_api_base_url.rstrip('/')}/v1/chat/completions"
            return await client.post(
                url,
                json={
                    "model": candidate.model_id,
                    "max_tokens": 5,
                    "messages": [{"role": "user", "content": "ping"}],
                },
            )

        # OpenAI / OpenRouter compatible
        if provider == "openrouter":
            base = self._settings.openrouter_api_base_url.rstrip("/")
            key = (
                self._settings.openrouter_api_key.get_secret_value()
                if self._settings.openrouter_api_key
                else ""
            )
        else:
            base = self._settings.openai_api_base_url.rstrip("/")
            key = (
                self._settings.openai_api_key.get_secret_value()
                if self._settings.openai_api_key
                else ""
            )
        return await client.post(
            f"{base}/chat/completions",
            headers={"Authorization": f"Bearer {key}"},
            json={
                "model": candidate.model_id,
                "max_tokens": 5,
                "messages": [{"role": "user", "content": "ping"}],
            },
        )

    async def refresh_registry(self, run_smoke_tests: bool = True) -> ModelCatalogSnapshot:
        """Run discovery, rank tiers, optionally smoke-test primaries, and cache in Redis."""
        snapshot = await self._discovery.discover()
        tiers = self.rank_tiers(snapshot.models)

        if run_smoke_tests:
            smoke_cache: dict[str, bool] = {}
            status_map: dict[str, DiscoveredModel] = {
                m.canonical_id: m for m in snapshot.models
            }

            for tier_name, resolution in tiers.items():
                if tier_name == "tier:embedding":
                    continue
                candidates = ([resolution.primary] if resolution.primary else []) + list(
                    resolution.fallback_chain
                )
                verified_primary: DiscoveredModel | None = None
                remaining: list[DiscoveredModel] = []

                for cand in candidates:
                    if verified_primary is None:
                        if cand.canonical_id not in smoke_cache:
                            passed = await self.smoke_test_model(cand)
                            smoke_cache[cand.canonical_id] = passed
                            if cand.canonical_id in status_map:
                                status_map[cand.canonical_id].status = cand.status
                        else:
                            cand.status = status_map[cand.canonical_id].status

                        if smoke_cache[cand.canonical_id]:
                            cand.status = "VERIFIED"
                            verified_primary = cand
                        elif cand.status != "UNAVAILABLE":
                            remaining.append(cand)
                    else:
                        remaining.append(cand)

                resolution.primary = verified_primary
                resolution.fallback_chain = remaining

        snapshot.tiers = tiers
        await self._cache_snapshot(snapshot)
        return snapshot

    async def _cache_snapshot(self, snapshot: ModelCatalogSnapshot) -> None:
        try:
            redis = self._get_redis()
            await redis.set(
                self._settings.model_registry_cache_key,
                snapshot.model_dump_json(),
                ex=self._settings.model_discovery_ttl_sec,
            )
        except Exception as exc:
            self._logger.warning("redis_registry_cache_write_failed", error=str(exc))

    async def get_snapshot(
        self, force_refresh: bool = False, run_smoke_tests: bool = True
    ) -> ModelCatalogSnapshot:
        """Return cached ModelCatalogSnapshot from Redis or trigger discovery."""
        if not force_refresh:
            try:
                redis = self._get_redis()
                raw = await redis.get(self._settings.model_registry_cache_key)
                if raw:
                    return ModelCatalogSnapshot.model_validate_json(raw)
            except Exception as exc:
                self._logger.warning("redis_registry_cache_read_failed", error=str(exc))

        return await self.refresh_registry(run_smoke_tests=run_smoke_tests)

    def _cooldown_key(self, provider: str, model_id: str) -> str:
        return f"{self._settings.model_cooldown_key_prefix}:{provider}/{model_id}"

    async def mark_rate_limited(self, provider: str, model_id: str) -> None:
        """Place a model in Redis circuit-breaker cooldown."""
        redis = self._get_redis()
        await redis.set(
            self._cooldown_key(provider, model_id),
            "1",
            ex=self._settings.model_cooldown_sec,
        )

    async def is_in_cooldown(self, provider: str, model_id: str) -> bool:
        """Return True if a model is currently in Redis cooldown."""
        try:
            redis = self._get_redis()
            return bool(await redis.exists(self._cooldown_key(provider, model_id)))
        except Exception:
            return False

    async def get_candidates_for_tier(self, tier_or_model: str) -> list[DiscoveredModel]:
        """Return ordered non-cooldown candidates for a tier or explicit model ID."""
        snapshot = await self.get_snapshot()
        ordered: list[DiscoveredModel] = []

        if tier_or_model in snapshot.tiers:
            res = snapshot.tiers[tier_or_model]
            if res.primary is not None:
                ordered.append(res.primary)
            ordered.extend(res.fallback_chain)
        else:
            for model in snapshot.models:
                if model.canonical_id == tier_or_model or model.model_id == tier_or_model:
                    ordered.append(model)

        available: list[DiscoveredModel] = []
        for candidate in ordered:
            if candidate.status == "UNAVAILABLE":
                continue
            if await self.is_in_cooldown(candidate.provider, candidate.model_id):
                continue
            available.append(candidate)
        return available
