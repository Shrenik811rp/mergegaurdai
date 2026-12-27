"""Phase 2 tests for dynamic model discovery, Redis registry, and LLM router."""

import json
from typing import Any

import httpx
import pytest
import redis.asyncio as aioredis

from app.api.models import get_model_registry
from app.core.config import Settings
from app.main import app
from app.services.llm_router import LLMCompletionRequest, LLMMessage, LLMRouter
from app.services.model_discovery import ModelDiscoveryService
from app.services.model_registry import ModelRegistryService


def _make_settings(**overrides: Any) -> Settings:
    defaults: dict[str, Any] = {
        "_env_file": None,
        "openai_api_key": "sk-test-openai-key",
        "gemini_api_key": "AIza-test-gemini-key",
        "anthropic_api_key": None,
        "openrouter_api_key": None,
        "model_registry_cache_key": "test:models:registry:active",
        "model_cooldown_key_prefix": "test:models:cooldown",
        "model_cooldown_sec": 60,
    }
    defaults.update(overrides)
    return Settings(**defaults)


def _mock_provider_payloads(
    cost_override: dict[str, dict[str, Any]] | None = None,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    openai_payload = {
        "data": [
            {"id": "acme-chat-lite"},
            {"id": "acme-chat-pro"},
            {"id": "acme-embed-1"},
            {"id": "acme-audio-tts"},
            {"id": "acme-image-gen"},
        ]
    }
    gemini_payload = {
        "models": [
            {
                "name": "models/g-flash-test",
                "supportedGenerationMethods": ["generateContent"],
                "inputTokenLimit": 128000,
                "outputTokenLimit": 8192,
            },
            {
                "name": "models/g-embed-test",
                "supportedGenerationMethods": ["embedContent"],
                "inputTokenLimit": 2048,
            },
            {
                "name": "models/g-imagen-test",
                "supportedGenerationMethods": ["generateImage"],
                "inputTokenLimit": 1024,
            },
        ]
    }
    cost_payload: dict[str, Any] = cost_override or {
        "openai/acme-chat-lite": {
            "mode": "chat",
            "input_cost_per_token": 0.0000001,
            "output_cost_per_token": 0.0000004,
            "max_input_tokens": 64000,
            "supports_function_calling": True,
        },
        "openai/acme-chat-pro": {
            "mode": "chat",
            "input_cost_per_token": 0.0000025,
            "output_cost_per_token": 0.0000100,
            "max_input_tokens": 128000,
            "supports_function_calling": True,
        },
        "openai/acme-embed-1": {
            "mode": "embedding",
            "input_cost_per_token": 0.00000002,
            "max_input_tokens": 8192,
        },
        "gemini/g-flash-test": {
            "mode": "chat",
            "input_cost_per_token": 0.000000075,
            "output_cost_per_token": 0.0000003,
            "max_input_tokens": 128000,
            "supports_function_calling": True,
        },
    }
    return openai_payload, gemini_payload, cost_payload


def _build_mock_transport(
    openai_payload: dict[str, Any],
    gemini_payload: dict[str, Any],
    cost_payload: dict[str, Any],
    smoke_failures: set[str] | None = None,
    completion_statuses: dict[str, list[int]] | None = None,
) -> httpx.MockTransport:
    failures = smoke_failures or set()
    comp_statuses = completion_statuses or {}

    def _handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if request.method == "GET":
            if url.endswith("/v1/models"):
                return httpx.Response(200, json=openai_payload)
            if "/v1beta/models" in url:
                return httpx.Response(200, json=gemini_payload)
            if "model_prices_and_context_window.json" in url:
                return httpx.Response(200, json=cost_payload)
            if "/api/tags" in url:
                return httpx.Response(503, json={"error": "ollama offline"})

        if request.method == "POST":
            body = json.loads(request.content.decode("utf-8")) if request.content else {}
            if ":generateContent" in url:
                model_id = url.split("/models/")[1].split(":generateContent")[0]
                if model_id in failures:
                    return httpx.Response(404, json={"error": "not found"})
                if model_id in comp_statuses and comp_statuses[model_id]:
                    code = comp_statuses[model_id].pop(0)
                    if code != 200:
                        return httpx.Response(code, json={"error": f"status {code}"})
                return httpx.Response(
                    200,
                    json={
                        "candidates": [{"content": {"parts": [{"text": f"ok:{model_id}"}]}}],
                        "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 5},
                    },
                )

            if url.endswith("/chat/completions"):
                model_id = str(body.get("model", ""))
                if model_id in failures:
                    return httpx.Response(429, json={"error": "rate limited"})
                if model_id in comp_statuses and comp_statuses[model_id]:
                    code = comp_statuses[model_id].pop(0)
                    if code != 200:
                        return httpx.Response(code, json={"error": f"status {code}"})
                return httpx.Response(
                    200,
                    json={
                        "choices": [{"message": {"content": f"ok:{model_id}"}}],
                        "usage": {"prompt_tokens": 12, "completion_tokens": 6},
                    },
                )

        return httpx.Response(404, json={"error": f"unhandled {request.method} {url}"})

    return httpx.MockTransport(_handler)


async def test_discovery_filters_unusable_modalities_and_joins_costs() -> None:
    """Only valid tool-capable chat and embedding models survive filtering with joined costs."""
    settings = _make_settings()
    openai_p, gemini_p, cost_p = _mock_provider_payloads()
    transport = _build_mock_transport(openai_p, gemini_p, cost_p)

    async with httpx.AsyncClient(transport=transport) as client:
        service = ModelDiscoveryService(settings=settings, http_client=client)
        snapshot = await service.discover()

    ids = {m.canonical_id for m in snapshot.models}
    assert "openai/acme-chat-lite" in ids
    assert "openai/acme-chat-pro" in ids
    assert "openai/acme-embed-1" in ids
    assert "gemini/g-flash-test" in ids
    assert "gemini/g-embed-test" in ids

    # Excluded modalities must never enter catalog
    assert "openai/acme-audio-tts" not in ids
    assert "openai/acme-image-gen" not in ids
    assert "gemini/g-imagen-test" not in ids

    lite = next(m for m in snapshot.models if m.canonical_id == "openai/acme-chat-lite")
    assert lite.input_cost_per_1m == pytest.approx(0.1)
    assert lite.output_cost_per_1m == pytest.approx(0.4)
    assert lite.context_window == 64000


async def test_dynamic_pricing_change_flips_lightweight_tier() -> None:
    """Swapping external cost JSON automatically flips tier:lightweight primary."""
    settings = _make_settings()
    openai_p, gemini_p, cost_p_1 = _mock_provider_payloads()

    # Run 1: gemini/g-flash-test is cheaper than openai/acme-chat-lite
    transport_1 = _build_mock_transport(openai_p, gemini_p, cost_p_1)
    async with httpx.AsyncClient(transport=transport_1) as client_1:
        reg_1 = ModelRegistryService(
            settings=settings,
            redis_client=aioredis.from_url(settings.redis_url, decode_responses=True),  # type: ignore[no-untyped-call]
            http_client=client_1,
        )
        snap_1 = await reg_1.refresh_registry(run_smoke_tests=False)
    assert snap_1.tiers["tier:lightweight"].primary is not None
    assert snap_1.tiers["tier:lightweight"].primary.canonical_id == "gemini/g-flash-test"

    # Run 2: external cost JSON now makes openai/acme-chat-lite cheaper
    cost_p_2 = dict(cost_p_1)
    cost_p_2["openai/acme-chat-lite"] = {
        "mode": "chat",
        "input_cost_per_token": 0.00000001,
        "output_cost_per_token": 0.00000002,
        "max_input_tokens": 64000,
        "supports_function_calling": True,
    }
    transport_2 = _build_mock_transport(openai_p, gemini_p, cost_p_2)
    async with httpx.AsyncClient(transport=transport_2) as client_2:
        reg_2 = ModelRegistryService(
            settings=settings,
            redis_client=aioredis.from_url(settings.redis_url, decode_responses=True),  # type: ignore[no-untyped-call]
            http_client=client_2,
        )
        snap_2 = await reg_2.refresh_registry(run_smoke_tests=False)
    assert snap_2.tiers["tier:lightweight"].primary is not None
    assert snap_2.tiers["tier:lightweight"].primary.canonical_id == "openai/acme-chat-lite"


async def test_smoke_test_gate_demotes_broken_model_and_promotes_next() -> None:
    """When candidate #1 fails smoke test (404), candidate #2 is promoted as VERIFIED primary."""
    settings = _make_settings()
    openai_p, gemini_p, cost_p = _mock_provider_payloads()
    # g-flash-test is cheapest for tier:lightweight, fail its smoke test with 404
    transport = _build_mock_transport(
        openai_p,
        gemini_p,
        cost_p,
        smoke_failures={"g-flash-test"},
    )
    redis = aioredis.from_url(settings.redis_url, decode_responses=True)  # type: ignore[no-untyped-call]
    await redis.delete(settings.model_registry_cache_key)

    try:
        async with httpx.AsyncClient(transport=transport) as client:
            registry = ModelRegistryService(
                settings=settings, redis_client=redis, http_client=client
            )
            snapshot = await registry.refresh_registry(run_smoke_tests=True)

        lw_primary = snapshot.tiers["tier:lightweight"].primary
        assert lw_primary is not None
        assert lw_primary.canonical_id == "openai/acme-chat-lite"
        assert lw_primary.status == "VERIFIED"

        broken = next(m for m in snapshot.models if m.canonical_id == "gemini/g-flash-test")
        assert broken.status == "UNAVAILABLE"
    finally:
        await redis.aclose()


async def test_llm_router_automatic_failover_and_redis_cooldown() -> None:
    """On HTTP 429, LLMRouter fails over to candidate #2 and puts #1 in Redis cooldown."""
    settings = _make_settings()
    openai_p, gemini_p, cost_p = _mock_provider_payloads()
    # Smoke test for g-flash-test returns 200; first router completion returns 429
    transport = _build_mock_transport(
        openai_p,
        gemini_p,
        cost_p,
        completion_statuses={"g-flash-test": [200, 429]},
    )
    redis = aioredis.from_url(settings.redis_url, decode_responses=True)  # type: ignore[no-untyped-call]
    await redis.delete(
        settings.model_registry_cache_key,
        f"{settings.model_cooldown_key_prefix}:gemini/g-flash-test",
    )

    try:
        async with httpx.AsyncClient(transport=transport) as client:
            registry = ModelRegistryService(
                settings=settings, redis_client=redis, http_client=client
            )
            await registry.refresh_registry(run_smoke_tests=True)

            router = LLMRouter(registry=registry, settings=settings, http_client=client)
            resp_1 = await router.complete(
                LLMCompletionRequest(
                    model="tier:lightweight",
                    messages=[LLMMessage(role="user", content="hello")],
                    request_id="req-failover-1",
                )
            )
            assert resp_1.failover_used is True
            assert resp_1.model_id == "acme-chat-lite"
            assert resp_1.content == "ok:acme-chat-lite"
            assert await registry.is_in_cooldown("gemini", "g-flash-test") is True

            # Second call skips g-flash-test immediately (failover_used=False on candidate list)
            resp_2 = await router.complete(
                LLMCompletionRequest(
                    model="tier:lightweight",
                    messages=[LLMMessage(role="user", content="hello again")],
                    request_id="req-failover-2",
                )
            )
            assert resp_2.failover_used is False
            assert resp_2.model_id == "acme-chat-lite"
    finally:
        await redis.delete(
            settings.model_registry_cache_key,
            f"{settings.model_cooldown_key_prefix}:gemini/g-flash-test",
        )
        await redis.aclose()


async def test_models_api_endpoints_and_refresh() -> None:
    """Verify /api/v1/models/{available,tiers,refresh} return valid 200 payloads."""
    settings = _make_settings(
        model_registry_cache_key="test:api:models:registry:active",
        model_cooldown_key_prefix="test:api:models:cooldown",
    )
    openai_p, gemini_p, cost_p = _mock_provider_payloads()
    transport = _build_mock_transport(openai_p, gemini_p, cost_p)
    redis = aioredis.from_url(settings.redis_url, decode_responses=True)  # type: ignore[no-untyped-call]
    await redis.delete(settings.model_registry_cache_key)

    try:
        async with httpx.AsyncClient(transport=transport) as mock_http:
            registry = ModelRegistryService(
                settings=settings, redis_client=redis, http_client=mock_http
            )
            app.dependency_overrides[get_model_registry] = lambda: registry

            api_transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=api_transport, base_url="http://testserver"
            ) as api_client:
                refresh_resp = await api_client.post("/api/v1/models/refresh")
                assert refresh_resp.status_code == 200
                refresh_data = refresh_resp.json()
                assert refresh_data["status"] == "ok"
                assert refresh_data["total_models"] >= 4

                avail_resp = await api_client.get("/api/v1/models/available")
                assert avail_resp.status_code == 200
                avail_data = avail_resp.json()
                assert avail_data["count"] == refresh_data["total_models"]

                tiers_resp = await api_client.get("/api/v1/models/tiers")
                assert tiers_resp.status_code == 200
                tiers_data = tiers_resp.json()
                assert "tier:lightweight" in tiers_data["tiers"]
                assert "tier:balanced" in tiers_data["tiers"]
                assert "tier:embedding" in tiers_data["tiers"]
    finally:
        app.dependency_overrides.clear()
        await redis.delete(settings.model_registry_cache_key)
        await redis.aclose()
