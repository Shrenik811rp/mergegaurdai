"""FastAPI endpoints for dynamic model discovery and capability tier inspection."""

from typing import Any

from fastapi import APIRouter, Depends, Query

from app.core.config import CapabilityTier
from app.services.model_discovery import DiscoveredModel, TierResolution
from app.services.model_registry import ModelRegistryService

router = APIRouter(prefix="/api/v1/models", tags=["models"])


def get_model_registry() -> ModelRegistryService:
    """Provide a ModelRegistryService instance (overridable in tests)."""
    return ModelRegistryService()


@router.get("/available")
async def list_available_models(
    registry: ModelRegistryService = Depends(get_model_registry),  # noqa: B008
) -> dict[str, Any]:
    """Return cached or freshly discovered models with live status and pricing."""
    snapshot = await registry.get_snapshot()
    models_out: list[dict[str, Any]] = []
    for m in snapshot.models:
        in_cooldown = await registry.is_in_cooldown(m.provider, m.model_id)
        effective_status = "RATE_LIMITED" if in_cooldown else m.status
        item = DiscoveredModel(
            provider=m.provider,
            model_id=m.model_id,
            canonical_id=m.canonical_id,
            modality=m.modality,
            context_window=m.context_window,
            max_output_tokens=m.max_output_tokens,
            input_cost_per_1m=m.input_cost_per_1m,
            output_cost_per_1m=m.output_cost_per_1m,
            supports_function_calling=m.supports_function_calling,
            is_free=m.is_free,
            status=effective_status,
        )
        models_out.append(item.model_dump())

    return {
        "status": snapshot.status,
        "discovered_at": snapshot.discovered_at.isoformat(),
        "active_providers": snapshot.active_providers,
        "count": len(models_out),
        "models": models_out,
        "warnings": snapshot.warnings,
    }


@router.get("/tiers")
async def list_model_tiers(
    registry: ModelRegistryService = Depends(get_model_registry),  # noqa: B008
) -> dict[str, Any]:
    """Return current dynamic resolution for all capability tiers."""
    snapshot = await registry.get_snapshot()
    tiers_out: dict[CapabilityTier, TierResolution] = snapshot.tiers
    return {
        "status": snapshot.status,
        "discovered_at": snapshot.discovered_at.isoformat(),
        "tiers": {k: v.model_dump() for k, v in tiers_out.items()},
    }


@router.post("/refresh")
async def refresh_models(
    run_smoke_tests: bool = Query(default=True),
    registry: ModelRegistryService = Depends(get_model_registry),  # noqa: B008
) -> dict[str, Any]:
    """Force immediate re-discovery, update Redis cache, and return summary."""
    snapshot = await registry.refresh_registry(run_smoke_tests=run_smoke_tests)
    return {
        "status": snapshot.status,
        "discovered_at": snapshot.discovered_at.isoformat(),
        "active_providers": snapshot.active_providers,
        "total_models": len(snapshot.models),
        "tiers": {k: v.model_dump() for k, v in snapshot.tiers.items()},
        "warnings": snapshot.warnings,
    }
