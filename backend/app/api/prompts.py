"""Prompt Lab API for listing, versioning, and strictly rendering prompt templates."""

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from jinja2 import UndefinedError
from pydantic import BaseModel, Field

from app.api.deps import get_llm_router
from app.db.mongodb import get_prompt_templates_collection
from app.prompts.registry import (
    TEMPLATES_DIR,
    PromptTemplateSpec,
    compute_template_hash,
    get_prompt_template,
    load_template_from_yaml,
    render_prompt,
)
from app.services.llm_router import LLMCompletionRequest, LLMMessage, LLMRouter

router = APIRouter(prefix="/api/v1/prompts", tags=["prompts"])


class PromptRenderRequest(BaseModel):
    """Request payload to render (and optionally test-execute) a prompt template."""

    variables: dict[str, Any] = Field(default_factory=dict)
    execute_llm: bool = False
    model_tier: str | None = None


@router.get("")
async def list_prompts() -> dict[str, Any]:
    """List available prompt templates from MongoDB with YAML fallback."""
    coll = get_prompt_templates_collection()
    docs = await coll.find({}).sort([("name", 1), ("version", -1)]).to_list(length=100)

    templates: list[dict[str, Any]] = []
    if docs:
        for doc in docs:
            templates.append(
                {
                    "name": doc.get("name"),
                    "version": doc.get("version"),
                    "description": doc.get("description"),
                    "default_tier": doc.get("default_tier"),
                    "required_variables": doc.get("required_variables", []),
                }
            )
    else:
        for yaml_path in sorted(TEMPLATES_DIR.glob("*.yaml")):
            spec = load_template_from_yaml(yaml_path)
            templates.append(
                {
                    "name": spec.name,
                    "version": spec.version,
                    "description": spec.description,
                    "default_tier": spec.default_tier,
                    "required_variables": spec.required_variables,
                }
            )

    return {"count": len(templates), "templates": templates}


@router.get("/{template_name}")
async def get_prompt(template_name: str) -> PromptTemplateSpec:
    """Return full template specification."""
    try:
        return await get_prompt_template(template_name)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("", status_code=status.HTTP_201_CREATED)
async def upsert_prompt(spec: PromptTemplateSpec) -> dict[str, Any]:
    """Validate and upsert a versioned prompt template into MongoDB."""
    coll = get_prompt_templates_collection()
    content_hash = compute_template_hash(spec)
    doc = spec.model_dump()
    doc["content_hash"] = content_hash
    doc["updated_at"] = datetime.now(UTC)

    await coll.update_one(
        {"name": spec.name, "version": spec.version},
        {"$set": doc},
        upsert=True,
    )
    return {
        "status": "saved",
        "content_hash": content_hash,
        "template": spec.model_dump(),
    }


@router.post("/{template_name}/render")
async def render_prompt_endpoint(
    template_name: str,
    req: PromptRenderRequest,
    llm_router: LLMRouter = Depends(get_llm_router),  # noqa: B008
) -> dict[str, Any]:
    """Render a template with StrictUndefined and optionally invoke LLMRouter."""
    try:
        spec = await get_prompt_template(template_name)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    try:
        rendered_system, rendered_user = render_prompt(spec, req.variables)
    except UndefinedError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Missing required template variable: {exc}",
        ) from exc

    llm_output: str | None = None
    telemetry: dict[str, Any] | None = None

    if req.execute_llm:
        tier = req.model_tier or spec.default_tier
        resp = await llm_router.complete(
            LLMCompletionRequest(
                model=tier,
                messages=[
                    LLMMessage(role="system", content=rendered_system),
                    LLMMessage(role="user", content=rendered_user),
                ],
                temperature=0.0,
                max_tokens=768,
            )
        )
        llm_output = resp.content
        telemetry = {
            "provider": resp.provider,
            "model_id": resp.model_id,
            "tier_requested": resp.tier_requested,
            "latency_ms": resp.latency_ms,
            "estimated_cost_usd": resp.estimated_cost_usd,
        }

    return {
        "name": spec.name,
        "version": spec.version,
        "rendered_system": rendered_system,
        "rendered_user": rendered_user,
        "llm_output": llm_output,
        "telemetry": telemetry,
    }
