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
