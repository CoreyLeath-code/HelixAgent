"""Reject new or changed unresolved high findings relative to a reviewed release candidate.

A baseline is evidence, not automatic acceptance of risk. The base image policy
must also pass. Missing baseline, malformed input or changed findings fail closed.
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path


def identity(row):
    keys = ("class", "type", "id", "package", "installed_version")
    values = tuple(row.get(key) for key in keys)
    if not all(isinstance(value, str) and value for value in values):
        raise ValueError("Incomplete finding identity")
    return values


def compare(report, baseline, version):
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
    new = actual - allowed
    return {"version": version, "baseline_count": sum(allowed.values()),
            "observed_count": sum(actual.values()), "new_or_changed_count": sum(new.values()),
            "new_or_changed": [{"identity": list(key), "count": count}
                               for key, count in sorted(new.items())],
            "passed": not new}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("--version", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        report = json.loads(args.report.read_text(encoding="utf-8"))
        baseline = json.loads(args.baseline.read_text(encoding="utf-8"))
        result = compare(report, baseline, args.version)
        args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(result))
        return 0 if result["passed"] else 1
    except (ValueError, TypeError, AttributeError, OSError) as exc:
        print(f"Residual-risk comparison failed: {exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
