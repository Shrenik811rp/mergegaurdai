"""CLI utility to clean up duplicate or stale pending HITL/Review records safely."""

from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.core.config import get_settings
from app.db.models import HitlQueueItem, Review
from app.db.mongodb import (
    get_agent_traces_collection,
    get_audit_logs_collection,
    get_pr_diffs_collection,
)
from app.db.postgres import get_session_factory


async def run_cleanup(args: argparse.Namespace) -> None:
    """Inspect and optionally delete stale pending HITL items and Reviews."""
    settings = get_settings()
    factory = get_session_factory()
    dry_run = not args.yes

    async with factory() as session:
        rows = (
            await session.execute(
                select(HitlQueueItem, Review)
                .join(Review, HitlQueueItem.review_id == Review.id)
                .where(HitlQueueItem.status == "pending")
                .order_by(HitlQueueItem.created_at.desc())
            )
        ).all()

    targets: list[tuple[HitlQueueItem, Review, str]] = []
    seen_pairs: set[tuple[str, int]] = set()

    for hitl, review in rows:
        reason: str | None = None
        if args.all_sample and review.repo_url.startswith("sample://"):
            reason = "sample_uri"
        elif args.delete_pr is not None and review.pr_number == args.delete_pr:
            reason = f"pr_number=={args.delete_pr}"
        elif args.dedupe:
            key = (review.repo_url, int(review.pr_number))
            if key in seen_pairs:
                reason = "duplicate_pending"
            else:
                seen_pairs.add(key)

        if reason:
            targets.append((hitl, review, reason))

    print(f"Found {len(targets)} stale pending item(s) (dry_run={dry_run}).")
    for hitl, review, reason in targets:
        print(
            f"  - hitl={hitl.id} review={review.id} repo={review.repo_url} "
            f"pr=#{review.pr_number} reason={reason}"
        )

    if dry_run or not targets:
        if dry_run and targets:
            print("Dry run only. Pass --yes to apply deletions.")
        return

    review_ids = [str(review.id) for _, review, _ in targets]
    async with factory() as session, session.begin():
        for hitl, review, _ in targets:
            db_hitl = await session.get(HitlQueueItem, hitl.id)
            if db_hitl is not None:
                await session.delete(db_hitl)
            db_review = await session.get(Review, review.id)
            if db_review is not None:
                await session.delete(db_review)

    await get_pr_diffs_collection(settings).delete_many({"review_id": {"$in": review_ids}})
    await get_agent_traces_collection(settings).delete_many({"review_id": {"$in": review_ids}})
    await get_audit_logs_collection(settings).insert_many(
        [
            {
                "action": "ITEM_DISMISSED",
                "hitl_item_id": str(hitl.id),
                "review_id": str(review.id),
                "repo_url": review.repo_url,
                "pr_number": review.pr_number,
                "reason": reason,
                "created_at": datetime.now(UTC),
            }
            for hitl, review, reason in targets
        ]
    )
    print(f"Deleted {len(targets)} stale item(s) and recorded ITEM_DISMISSED audit events.")


def main() -> None:
    """Parse CLI arguments and run cleanup."""
    parser = argparse.ArgumentParser(description="Clean up stale pending MergeGuard HITL items.")
    parser.add_argument("--dry-run", action="store_true", default=True, help="Preview only (default)")
    parser.add_argument("--dedupe", action="store_true", help="Keep only newest pending per repo/PR")
    parser.add_argument("--delete-pr", type=int, default=None, help="Delete pending items for PR #")
    parser.add_argument("--all-sample", action="store_true", help="Delete all pending sample:// items")
    parser.add_argument("--yes", action="store_true", help="Actually apply deletions")
    args = parser.parse_args()
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(run_cleanup(args))


if __name__ == "__main__":
    main()
