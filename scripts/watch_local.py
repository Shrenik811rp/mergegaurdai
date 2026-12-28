"""Autonomous local git-diff watcher that triggers MergeGuard AI reviews over HTTP + SSE."""

import argparse
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

import httpx


def compute_diff_hash(diff_text: str) -> str:
    """Return SHA-256 hex digest for diff deduplication."""
    return hashlib.sha256(diff_text.encode("utf-8")).hexdigest()


def collect_local_git_diff(repo_path: Path) -> tuple[str, str, str]:
    """Return (branch, status_summary, combined_diff_text) from a local git repository."""
    branch_proc = subprocess.run(
        ["git", "rev-parse", "--abbrev-ref", "HEAD"],
        cwd=repo_path,
        capture_output=True,
        text=True,
        check=False,
    )
    branch = branch_proc.stdout.strip() or "HEAD"

    status_proc = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=repo_path,
        capture_output=True,
        text=True,
        check=False,
    )
    status_lines = [line for line in status_proc.stdout.splitlines() if line.strip()]

    diff_proc = subprocess.run(
        ["git", "diff", "HEAD"],
        cwd=repo_path,
        capture_output=True,
        text=True,
        check=False,
    )
    diff_text = diff_proc.stdout
    return branch, f"{len(status_lines)} changed file(s)", diff_text


def run_local_review_once(
    repo_path: Path,
    api_base: str,
    last_hash: str | None = None,
) -> str | None:
    """Check git diff once; if changed, submit to /reviews/start-local and stream SSE logs."""
    branch, summary, diff_text = collect_local_git_diff(repo_path)
    if not diff_text.strip():
        print(f"[watch_local] No uncommitted diff in {repo_path.name} ({branch}).")
        return last_hash

    diff_hash = compute_diff_hash(diff_text)
    if diff_hash == last_hash:
        return last_hash

    base = api_base.rstrip("/")
    start_url = f"{base}/reviews/start-local"
    print(f"[watch_local] Change detected ({summary} on {branch}) -> POST {start_url}")

    with httpx.Client(timeout=120.0) as client:
        resp = client.post(
            start_url,
            json={
                "repo_name": repo_path.name,
                "branch": branch,
                "diff_text": diff_text,
                "commit_summary": f"Local watch ({summary})",
            },
        )
        resp.raise_for_status()
        started = resp.json()
        review_id = str(started["review_id"])
        stream_path = str(started["stream_url"])
        if stream_path.startswith("http"):
            stream_url = stream_path
        elif base.endswith("/api/v1") and stream_path.startswith("/api/v1"):
            stream_url = base[:-7] + stream_path
        else:
            stream_url = f"{base}{stream_path}"

        print(f"[watch_local] Streaming review {review_id[:8]}...")
        with client.stream("GET", stream_url) as sse:
            sse.raise_for_status()
            current_event = "message"
            for line in sse.iter_lines():
                if line.startswith("event: "):
                    current_event = line[7:].strip()
                elif line.startswith("data: "):
                    raw_data = line[6:].strip()
                    try:
                        parsed = json.loads(raw_data)
                    except json.JSONDecodeError:
                        parsed = {"raw": raw_data}
                    msg = parsed.get("summary") or parsed.get("error") or current_event
                    print(f"  [{current_event}] {msg}")
                    if current_event in {"hitl_paused", "completed", "error"}:
                        break

    print(
        f"[watch_local] Review {review_id[:8]} ready in HITL Queue "
        f"(open the MergeGuard UI -> HITL Queue to inspect & approve)."
    )
    return diff_hash


def main() -> int:
    """CLI entrypoint for MergeGuard AI local autonomous watcher."""
    parser = argparse.ArgumentParser(description="MergeGuard AI Local Project Watcher")
    parser.add_argument("--repo", required=True, help="Path to local git repository")
    parser.add_argument(
        "--api",
        required=True,
        help="Backend API base URL (e.g. https://<backend>/api/v1 or local dev API URL)",
    )
    parser.add_argument("--interval", type=int, default=5, help="Polling interval in seconds")
    parser.add_argument("--once", action="store_true", help="Run a single check and exit")
    args = parser.parse_args()

    repo_path = Path(args.repo).resolve()
    if not (repo_path / ".git").exists():
        print(f"Error: '{repo_path}' is not a git repository.", file=sys.stderr)
        return 1

    last_hash: str | None = None
    while True:
        try:
            last_hash = run_local_review_once(repo_path, args.api, last_hash)
        except (httpx.HTTPError, OSError, ValueError) as exc:
            print(f"[watch_local] Error: {exc}", file=sys.stderr)
        if args.once:
            break
        time.sleep(max(1, args.interval))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
