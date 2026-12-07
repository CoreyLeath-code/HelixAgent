"""Container promotion rejects critical, fixable high and malformed reports."""

import copy

import pytest

from scripts.check_image_scan import evaluate

IMAGE = "sha256:" + "a" * 64


def report(*findings):
    return {
        "SchemaVersion": 2,
        "ArtifactType": "container_image",
        "Metadata": {"ImageID": IMAGE},
        "Results": [{"Class": "os-pkgs", "Target": "debian", "Vulnerabilities": list(findings)}],
    }


def finding(severity, fixed=""):
    return {"VulnerabilityID": "TEST-001", "PkgName": "example",
            "Severity": severity, "FixedVersion": fixed}


@pytest.mark.parametrize("severity,fixed", [("CRITICAL", ""), ("CRITICAL", "2"), ("HIGH", "2")])
def test_blocks(severity, fixed):
    summary = evaluate(report(finding(severity, fixed)), IMAGE)
    assert not summary["passed"]
    assert len(summary["blocked"]) == 1


def test_discloses_unfixed_high_and_other_findings():
    summary = evaluate(report(finding("HIGH"), finding("MEDIUM", "2")), IMAGE)
    assert summary["passed"]
    assert summary["counts"]["HIGH"] == 1
    assert len(summary["unresolved_high"]) == 1
    assert summary["counts"]["MEDIUM"] == 1


@pytest.mark.parametrize("field,value", [
    ("SchemaVersion", 1), ("ArtifactType", "filesystem"), ("Metadata", {}),
    ("Results", []), ("Results", [{"Class": "lang-pkgs", "Target": "python"}]),
    ("Results", [{"Class": "os-pkgs", "Target": "os", "Vulnerabilities": {}}]),
])
def test_malformed_or_incomplete_report_fails_closed(field, value):
    data = copy.deepcopy(report())
    data[field] = value
    with pytest.raises(ValueError):
        evaluate(data, IMAGE)


def test_mismatched_image_rejected():
    with pytest.raises(ValueError):
        evaluate(report(), "sha256:" + "b" * 64)
