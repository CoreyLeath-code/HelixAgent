"""Measurement aggregation contracts (actual HTTP tests run separately in CI)."""

import pytest

from benchmarks.http_workload import percentile, summarize


def test_nearest_rank_and_empty_samples():
    assert percentile([3, 1, 2, 4], .50) == 2
    assert percentile([3, 1, 2, 4], .99) == 4
    assert percentile([], .95) is None


def test_workload_summary_counts_rejections_and_completion():
    rows = [
        {"completed_ms": 10, "accepted_ms": 2, "rejections": 1},
        {"completed_ms": 20, "accepted_ms": 3, "rejections": 0},
    ]
    result = summarize(rows, 2)
    assert result["completed"] == 2
    assert result["completed_runs_per_second"] == pytest.approx(1)
    assert result["admission_503s"] == 1
    assert result["completion_p95_ms"] == 20
    assert result["acceptance_p95_ms"] == 3
