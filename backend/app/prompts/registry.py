"""Standardized YAML/Jinja2 prompt template registry with MongoDB backing."""

import hashlib
from pathlib import Path
from typing import Any

import yaml
from jinja2 import Environment, StrictUndefined
from pydantic import BaseModel, Field

from app.core.config import CapabilityTier
from app.db.mongodb import get_prompt_templates_collection

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"

_JINJA_ENV = Environment(undefined=StrictUndefined, autoescape=False)


class PromptTemplateSpec(BaseModel):
    """Typed schema for a versioned MergeGuard AI prompt template."""

    name: str
    version: str
    description: str
    default_tier: CapabilityTier
    required_variables: list[str] = Field(default_factory=list)
    system_prompt: str
    user_template: str
    output_schema_hint: dict[str, Any] = Field(default_factory=dict)


def compute_template_hash(spec: PromptTemplateSpec) -> str:
    """Compute a deterministic SHA-256 hash of a PromptTemplateSpec."""
    canonical = spec.model_dump_json()
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def load_template_from_yaml(path: Path) -> PromptTemplateSpec:
    """Load and validate a PromptTemplateSpec from a YAML file."""
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    return PromptTemplateSpec.model_validate(raw)


def render_prompt(
    spec: PromptTemplateSpec, variables: dict[str, Any]
) -> tuple[str, str]:
    """Render system_prompt and user_template using Jinja2 StrictUndefined."""
    template = _JINJA_ENV.from_string(spec.user_template)
    rendered_user = template.render(**variables)
    return spec.system_prompt.strip(), rendered_user.strip()


async def get_prompt_template(name: str) -> PromptTemplateSpec:
    """Fetch latest template version from MongoDB, falling back to local YAML."""
    try:
        coll = get_prompt_templates_collection()
        doc = await coll.find_one({"name": name}, sort=[("version", -1)])
        if doc is not None:
            doc.pop("_id", None)
            doc.pop("content_hash", None)
            doc.pop("updated_at", None)
            return PromptTemplateSpec.model_validate(doc)
    except Exception:
        pass

    direct_path = TEMPLATES_DIR / f"{name}.yaml"
    if direct_path.exists():
        return load_template_from_yaml(direct_path)

    for yaml_path in sorted(TEMPLATES_DIR.glob("*.yaml")):
        spec = load_template_from_yaml(yaml_path)
        if spec.name == name:
            return spec

    raise FileNotFoundError(f"Prompt template '{name}' not found in MongoDB or {TEMPLATES_DIR}")
