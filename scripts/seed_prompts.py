"""Idempotent seeder for standardized YAML prompt templates into MongoDB."""

import asyncio
import json
from datetime import UTC, datetime
from typing import Any

from app.core.config import get_settings
from app.db.mongodb import close_mongo, get_prompt_templates_collection, init_mongo
from app.prompts.registry import (
    TEMPLATES_DIR,
    compute_template_hash,
    load_template_from_yaml,
)


async def seed_prompt_templates() -> dict[str, Any]:
    """Upsert all YAML prompt templates into MongoDB prompt_templates idempotently."""
    coll = get_prompt_templates_collection()
    counts = {"inserted": 0, "updated": 0, "unchanged": 0}
    results: list[dict[str, str]] = []

    for yaml_path in sorted(TEMPLATES_DIR.glob("*.yaml")):
        spec = load_template_from_yaml(yaml_path)
        content_hash = compute_template_hash(spec)

        existing = await coll.find_one({"name": spec.name, "version": spec.version})
        if existing and existing.get("content_hash") == content_hash:
            status = "unchanged"
        elif existing:
            status = "updated"
        else:
            status = "inserted"

        if status != "unchanged":
            doc = spec.model_dump()
            doc["content_hash"] = content_hash
            doc["updated_at"] = datetime.now(UTC)
            await coll.update_one(
                {"name": spec.name, "version": spec.version},
                {"$set": doc},
                upsert=True,
            )

        counts[status] += 1
        results.append(
            {
                "name": spec.name,
                "version": spec.version,
                "status": status,
                "default_tier": spec.default_tier,
            }
        )

    return {"summary": counts, "templates": results}


async def _main() -> None:
    settings = get_settings()
    init_mongo(settings)
    try:
        report = await seed_prompt_templates()
        print(json.dumps(report, indent=2))
    finally:
        close_mongo()


if __name__ == "__main__":
    asyncio.run(_main())
