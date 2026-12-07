"""Closed-loop HTTP workload against a disposable local HelixAgent API.

Measures durable acceptance through completed checkpoint, including polling.
No model inference or external network tools. Never target a production service.
"""

from __future__ import annotations

import argparse
import json
import math
import platform
import statistics
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

BASE = "http://127.0.0.1:18082"
OBJECTIVE = "summarize benchmark evidence"


def request(path, *, token, body=None, key=None):
    headers = {"Authorization": "Bearer " + token, "Content-Type": "application/json"}
    if key:
        headers["Idempotency-Key"] = key
    req = urllib.request.Request(
        BASE + path, headers=headers,
        data=None if body is None else json.dumps(body).encode(),
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as exc:
        return exc.code, json.load(exc)


def percentile(samples, fraction):
    if not samples:
        return None
    return round(sorted(samples)[max(0, math.ceil(len(samples) * fraction) - 1)], 3)


def one_run(token, key, deadline_seconds=45):
    start = time.perf_counter()
    deadline = start + deadline_seconds
    rejected = 0
    run_id = None
    accepted_ms = None
    while time.perf_counter() < deadline:
        code, state = request("/runs", token=token, body={"objective": OBJECTIVE}, key=key)
        if code == 202:
            run_id = state["id"]
            accepted_ms = (time.perf_counter() - start) * 1000
            break
        if code != 503:
            raise AssertionError(f"Unexpected submission status {code}")
        rejected += 1
        time.sleep(0.05)
    if run_id is None:
        raise AssertionError("Submission deadline exceeded")
    while time.perf_counter() < deadline:
        code, state = request("/runs/" + run_id, token=token)
        if code != 200:
            raise AssertionError(f"Unexpected checkpoint status {code}")
        if state["status"] == "completed":
            if state["tool_calls"] != 1 or state["owner"] != "benchmark-client":
                raise AssertionError("Unexpected execution budget or owner")
            return {
                "key": key, "run_id": run_id, "accepted_ms": accepted_ms,
                "completed_ms": (time.perf_counter() - start) * 1000,
                "rejections": rejected,
            }
        if state["status"] not in ("pending", "running"):
            raise AssertionError(f"Unexpected run state: {state['status']}")
        time.sleep(0.025)
    raise AssertionError("Completion deadline exceeded")


def summarize(rows, elapsed):
    completed = [row["completed_ms"] for row in rows]
    accepted = [row["accepted_ms"] for row in rows]
    return {
        "completed": len(rows),
        "elapsed_seconds": round(elapsed, 3),
        "completed_runs_per_second": round(len(rows) / elapsed, 3),
        "admission_503s": sum(row["rejections"] for row in rows),
        "acceptance_p95_ms": percentile(accepted, .95),
        "completion_mean_ms": round(statistics.fmean(completed), 3),
        "completion_p50_ms": percentile(completed, .50),
        "completion_p95_ms": percentile(completed, .95),
        "completion_p99_ms": percentile(completed, .99),
    }


def benchmark(token, count):
    prefix = uuid4().hex
    results = []
    receipts = []
    for i in range(4):
        one_run(token, f"{prefix}-warmup-{i}")
    for concurrency in (1, 4, 8):
        start = time.perf_counter()
        with ThreadPoolExecutor(max_workers=concurrency) as pool:
            rows = list(pool.map(
                lambda i: one_run(token, f"{prefix}-{concurrency}-{i}"),
                range(count),
            ))
        elapsed = time.perf_counter() - start
        if len({row["run_id"] for row in rows}) != count:
            raise AssertionError("Distinct requests reused a run ID")
        receipts.extend(rows)
        results.append({"concurrency": concurrency, **summarize(rows, elapsed)})
    if len({row["run_id"] for row in receipts}) != 3 * count:
        raise AssertionError("Unexpected cross-stage run ID reuse")
    return {
        "schema": 1,
        "scope": "closed-loop localhost HTTP; deterministic summarize; polling included",
        "environment": {"python": platform.python_version(), "platform": platform.platform()},
        "workload": {"runs_per_stage": count, "warmup_runs": 4, "deadline_seconds": 45},
        "stages": results,
        "receipts": [{"key": row["key"], "run_id": row["run_id"]} for row in receipts],
    }


def verify_restart(token, report):
    start = time.perf_counter()
    receipts = report["receipts"]
    for row in receipts:
        code, state = request("/runs/" + row["run_id"], token=token)
        if code != 200 or state["status"] != "completed" or state["tool_calls"] != 1:
            raise AssertionError("Completed checkpoint lost or changed after restart")
    # Verify deduplication with a sample from every concurrency stage.
    count = report["workload"]["runs_per_stage"]
    for row in receipts[::count]:
        code, state = request("/runs", token=token, body={"objective": OBJECTIVE}, key=row["key"])
        if code != 202 or state["id"] != row["run_id"] or state["tool_calls"] != 1:
            raise AssertionError("Idempotent replay changed after restart")
    return {"checkpoints_verified": len(receipts), "replays_verified": len(receipts[::count]),
            "verification_seconds": round(time.perf_counter() - start, 3)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--token-file", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--verify-restart", type=Path)
    args = parser.parse_args()
    if not 8 <= args.count <= 256:
        parser.error("count must be between 8 and 256")
    token = args.token_file.read_text(encoding="utf-8").strip()
    if args.verify_restart:
        result = verify_restart(token, json.loads(args.verify_restart.read_text(encoding="utf-8")))
    else:
        result = benchmark(token, args.count)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in result.items() if key != "receipts"}))


if __name__ == "__main__":
    main()
