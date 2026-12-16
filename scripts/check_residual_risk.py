"""Reject new or changed unresolved high findings relative to a reviewed release candidate.

A baseline is evidence, not automatic acceptance of risk. The base image policy
must also pass. Missing baseline, malformed input or changed findings fail closed.
"""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path


def identity(row):
    keys = ("class", "type", "id", "package", "installed_version")
    values = tuple(row.get(key) for key in keys)
    if not all(isinstance(value, str) and value for value in values):
        raise ValueError("Incomplete finding identity")
    return values


def conditional_reviews(report, baseline, evidence):
    """Allow only reviewed identities with fresh, image-specific absence evidence."""
    reviews = baseline.get("component_absence_reviews", [])
    if not isinstance(reviews, list):
        raise ValueError("Invalid component absence reviews")
    if not reviews:
        return Counter()
    if evidence is None:
        return Counter()
    image_id = evidence.get("image_id")
    checks = evidence.get("component_absent")
    if (
        evidence.get("schema") != 1
        or not isinstance(image_id, str)
        or not re.fullmatch(r"sha256:[0-9a-f]{64}", image_id)
        or report.get("Metadata", {}).get("ImageID") != image_id
        or not isinstance(checks, dict)
        or set(checks) != {"sqlite-cli", "dpkg-source"}
        or not all(isinstance(value, bool) for value in checks.values())
    ):
        raise ValueError("Invalid or mismatched component absence evidence")
    reviewed = Counter()
    for row in reviews:
        key = identity(row)
        check = row.get("absence_check")
        if check not in checks:
            raise ValueError("Unknown component absence check")
        if checks[check] is True:
            reviewed[key] += 1
    return reviewed


def compare(report, baseline, version, evidence=None):
    if baseline.get("schema") != 1 or baseline.get("version") != version:
        raise ValueError("Baseline schema/version mismatch")
    findings = baseline.get("findings")
    if not isinstance(findings, list):
        raise ValueError("Invalid baseline findings")
    allowed = Counter(identity(row) for row in findings)
    actual = Counter()
    results = report.get("Results")
    if not isinstance(results, list) or not results:
        raise ValueError("Missing scan results")
    for result in results:
        for vuln in result.get("Vulnerabilities") or []:
            if vuln.get("Severity") != "HIGH" or (vuln.get("FixedVersion") or "").strip():
                continue
            actual[identity({
                "class": result.get("Class"), "type": result.get("Type"),
                "id": vuln.get("VulnerabilityID"), "package": vuln.get("PkgName"),
                "installed_version": vuln.get("InstalledVersion"),
            })] += 1
    reviewed = conditional_reviews(report, baseline, evidence)
    uncovered = actual - allowed
    covered_by_absence = uncovered & reviewed
    new = uncovered - reviewed
    return {"version": version, "baseline_count": sum(allowed.values()),
            "observed_count": sum(actual.values()), "new_or_changed_count": sum(new.values()),
            "component_absence_review_count": sum(covered_by_absence.values()),
            "component_absence_reviewed": [
                {"identity": list(key), "count": count}
                for key, count in sorted(covered_by_absence.items())
            ],
            "new_or_changed": [{"identity": list(key), "count": count}
                               for key, count in sorted(new.items())],
            "passed": not new}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("--version", required=True)
    parser.add_argument("--component-evidence", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        report = json.loads(args.report.read_text(encoding="utf-8"))
        baseline = json.loads(args.baseline.read_text(encoding="utf-8"))
        evidence = (
            json.loads(args.component_evidence.read_text(encoding="utf-8"))
            if args.component_evidence is not None else None
        )
        result = compare(report, baseline, args.version, evidence)
        args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(result))
        return 0 if result["passed"] else 1
    except (ValueError, TypeError, AttributeError, OSError) as exc:
        print(f"Residual-risk comparison failed: {exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
