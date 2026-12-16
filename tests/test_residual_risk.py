"""Release residual findings must remain within the reviewed package identities."""
import copy

import pytest

from scripts.check_residual_risk import compare


BASELINE = {"schema": 1, "version": "v1.2.0", "findings": [{
    "class": "os-pkgs", "type": "debian", "id": "TEST-01", "package": "example",
    "installed_version": "1",
}]}
REPORT = {"Results": [{"Class": "os-pkgs", "Type": "debian", "Vulnerabilities": [{
    "Severity": "HIGH", "VulnerabilityID": "TEST-01", "PkgName": "example",
    "InstalledVersion": "1",
}]}]}


def test_identical_or_reduced_residuals_pass():
    assert compare(REPORT, BASELINE, "v1.2.0")["passed"]
    report = copy.deepcopy(REPORT)
    report["Results"][0]["Vulnerabilities"] = []
    assert compare(report, BASELINE, "v1.2.0")["passed"]


@pytest.mark.parametrize("field,value", [
    ("VulnerabilityID", "TEST-02"), ("PkgName", "other"), ("InstalledVersion", "2"),
])
def test_new_or_changed_findings_block(field, value):
    report = copy.deepcopy(REPORT)
    report["Results"][0]["Vulnerabilities"][0][field] = value
    assert not compare(report, BASELINE, "v1.2.0")["passed"]


def test_excess_duplicate_blocks():
    report = copy.deepcopy(REPORT)
    report["Results"][0]["Vulnerabilities"] *= 2
    assert not compare(report, BASELINE, "v1.2.0")["passed"]


def test_wrong_version_and_missing_identity_fail():
    with pytest.raises(ValueError):
        compare(REPORT, BASELINE, "v1.3.0")
    report = copy.deepcopy(REPORT)
    del report["Results"][0]["Vulnerabilities"][0]["InstalledVersion"]
    with pytest.raises(ValueError):
        compare(report, BASELINE, "v1.2.0")


IMAGE = "sha256:" + "a" * 64
ABSENCE = {"schema": 1, "image_id": IMAGE,
           "component_absent": {"sqlite-cli": True, "dpkg-source": True}}


def reviewed_case():
    baseline = copy.deepcopy(BASELINE)
    report = copy.deepcopy(REPORT)
    report["Metadata"] = {"ImageID": IMAGE}
    baseline["component_absence_reviews"] = [{
        "class": "os-pkgs", "type": "debian", "id": "CLI-ONLY", "package": "example",
        "installed_version": "1", "absence_check": "sqlite-cli",
    }]
    report["Results"][0]["Vulnerabilities"].append({
        "Severity": "HIGH", "VulnerabilityID": "CLI-ONLY", "PkgName": "example",
        "InstalledVersion": "1",
    })
    return report, baseline


def test_conditional_review_requires_current_image_absence_evidence():
    report, baseline = reviewed_case()
    assert not compare(report, baseline, "v1.2.0")["passed"]
    result = compare(report, baseline, "v1.2.0", ABSENCE)
    assert result["passed"]
    assert result["baseline_count"] == 1
    assert result["observed_count"] == 2
    assert result["component_absence_review_count"] == 1
    present = copy.deepcopy(ABSENCE)
    present["component_absent"]["sqlite-cli"] = False
    assert not compare(report, baseline, "v1.2.0", present)["passed"]


@pytest.mark.parametrize("mutation", ["wrong_image", "wrong_type", "missing_check"])
def test_invalid_conditional_evidence_fails_closed(mutation):
    report, baseline = reviewed_case()
    evidence = copy.deepcopy(ABSENCE)
    if mutation == "wrong_image":
        evidence["image_id"] = "sha256:" + "b" * 64
    elif mutation == "wrong_type":
        evidence["component_absent"]["sqlite-cli"] = "true"
    else:
        del evidence["component_absent"]["sqlite-cli"]
    with pytest.raises(ValueError):
        compare(report, baseline, "v1.2.0", evidence)


@pytest.mark.parametrize("mutation", ["version", "duplicate", "new_cve"])
def test_conditional_review_never_covers_different_or_excess_findings(mutation):
    report, baseline = reviewed_case()
    findings = report["Results"][0]["Vulnerabilities"]
    if mutation == "version":
        findings[-1]["InstalledVersion"] = "2"
    elif mutation == "duplicate":
        findings.append(copy.deepcopy(findings[-1]))
    else:
        findings[-1]["VulnerabilityID"] = "OTHER"
    assert not compare(report, baseline, "v1.2.0", ABSENCE)["passed"]
