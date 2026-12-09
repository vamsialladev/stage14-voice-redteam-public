"""Actions minutes used by this repository, from job durations.

The stage cap was 300 (ADR 0010); the owner raised it to 500 on 2026-12-04. Stop and ask above it.

GitHub's run-timing endpoint reports 0 billable milliseconds for this repository, so the minutes are computed from
each job's start and end, rounded up to the whole minute per job the way GitHub bills Linux jobs.

    python scripts/ci_minutes.py                    # every run of vamsialladev/stage14-voice-redteam
    python scripts/ci_minutes.py --since 2026-12-03

Needs the GitHub CLI (gh), signed in. Reads only.
"""

from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime

REPO = "vamsialladev/stage14-voice-redteam"
LIMIT_MINUTES = 500  # owner, 2026-12-04 (was 300)


@dataclass(frozen=True)
class Job:
    run_id: int
    workflow: str
    name: str
    started_at: str | None
    completed_at: str | None


def billed_minutes(job: Job) -> int:
    """Whole minutes, rounded up; a job that never started costs nothing."""
    if not job.started_at or not job.completed_at:
        return 0
    start = datetime.fromisoformat(job.started_at.replace("Z", "+00:00"))
    end = datetime.fromisoformat(job.completed_at.replace("Z", "+00:00"))
    seconds = max(0.0, (end - start).total_seconds())
    return math.ceil(seconds / 60) if seconds > 0 else 0


def _gh(path: str) -> list[dict[str, object]]:
    out = subprocess.run(["gh", "api", "--paginate", "--slurp", path], capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def fetch(repo: str, since: str | None) -> list[Job]:
    query = f"repos/{repo}/actions/runs?per_page=100" + (f"&created=>={since}" if since else "")
    jobs: list[Job] = []
    for page in _gh(query):
        for run in page.get("workflow_runs", []):  # type: ignore[union-attr]
            for job_page in _gh(f"repos/{repo}/actions/runs/{run['id']}/jobs?per_page=100"):
                for job in job_page.get("jobs", []):  # type: ignore[union-attr]
                    jobs.append(Job(run["id"], run["name"], job["name"], job["started_at"], job["completed_at"]))
    return jobs


def summarise(jobs: list[Job]) -> tuple[int, dict[str, int]]:
    by_workflow: dict[str, int] = {}
    for job in jobs:
        by_workflow[job.workflow] = by_workflow.get(job.workflow, 0) + billed_minutes(job)
    return sum(by_workflow.values()), by_workflow


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--repo", default=REPO)
    parser.add_argument("--since", help="YYYY-MM-DD")
    args = parser.parse_args(argv)
    jobs = fetch(args.repo, args.since)
    total, by_workflow = summarise(jobs)
    runs = len({job.run_id for job in jobs})
    for workflow, minutes in sorted(by_workflow.items()):
        print(f"{workflow}: {minutes} min")
    print(f"Total: {total} min over {runs} runs and {len(jobs)} jobs (limit {LIMIT_MINUTES}: stop and ask above it)")
    return 2 if total > LIMIT_MINUTES else 0


if __name__ == "__main__":
    sys.exit(main())
