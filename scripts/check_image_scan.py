"""Enforce release image policy against a complete Trivy JSON scan.

Exit 1: policy violation. Exit 2: missing/malformed or mismatched scan.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path


def evaluate(report: dict, image_id: str) -> dict:
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", image_id):
        raise ValueError("Invalid expected image ID")
    if report.get("SchemaVersion") != 2:
        raise ValueError("Unsupported Trivy report schema")
    if report.get("ArtifactType") != "container_image":
        raise ValueError("Not a container image report")
    metadata = report.get("Metadata")
    if not isinstance(metadata, dict) or metadata.get("ImageID") != image_id:
        raise ValueError("Scan does not identify the expected image")
    results = report.get("Results")
    if not isinstance(results, list) or not results:
        raise ValueError("Missing scan results")
    if not any(isinstance(row, dict) and row.get("Class") == "os-pkgs" for row in results):
        raise ValueError("Missing OS package scan")
    counts = {key: 0 for key in ("UNKNOWN", "LOW", "MEDIUM", "HIGH", "CRITICAL")}
    blocked = []
    unresolved_high = []
    for row in results:
        if not isinstance(row, dict) or not isinstance(row.get("Target"), str):
            raise ValueError("Invalid result target")
        vulns = row.get("Vulnerabilities")
        if vulns is None:
            vulns = []
        if not isinstance(vulns, list):
            raise ValueError("Invalid vulnerability list")
        for vuln in vulns:
            if not isinstance(vuln, dict):
                raise ValueError("Invalid vulnerability record")
            severity = vuln.get("Severity")
            identifier = vuln.get("VulnerabilityID")
            package = vuln.get("PkgName")
            fixed = vuln.get("FixedVersion") or ""
            if (
                severity not in counts or not isinstance(identifier, str)
                or not identifier or not isinstance(package, str) or not package
                or not isinstance(fixed, str)
            ):
                raise ValueError("Invalid vulnerability metadata")
            counts[severity] += 1
            record = {"id": identifier, "package": package, "target": row["Target"],
                      "severity": severity, "fixed_version": fixed}
            if severity == "CRITICAL" or (severity == "HIGH" and fixed.strip()):
                blocked.append(record)
            elif severity == "HIGH":
                unresolved_high.append(record)
    return {"image_id": image_id, "counts": counts, "blocked": blocked,
            "unresolved_high": unresolved_high, "passed": not blocked}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--image-id", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        report = json.loads(args.report.read_text(encoding="utf-8"))
        if not isinstance(report, dict):
            raise ValueError("Invalid Trivy report")
        summary = evaluate(report, args.image_id)
        args.output.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"counts": summary["counts"], "blocked": len(summary["blocked"]),
                          "unresolved_high": len(summary["unresolved_high"])}))
        return 0 if summary["passed"] else 1
    except (OSError, ValueError, TypeError) as exc:
        print(f"Image scan validation failed: {exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
