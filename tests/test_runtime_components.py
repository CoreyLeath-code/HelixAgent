"""Verify source-package component checks fail closed."""

import subprocess
from types import SimpleNamespace

import pytest

from scripts import check_runtime_components as components

IMAGE = "sha256:" + "c" * 64


@pytest.fixture
def inventory(monkeypatch):
    state = {"packages": "dpkg\tinstalled\nlibsqlite3-0:amd64\tinstalled\n"}
    monkeypatch.setattr(
        components.subprocess, "run",
        lambda *args, **kwargs: SimpleNamespace(stdout=state["packages"]),
    )
    monkeypatch.setattr(components.shutil, "which", lambda _name: None)
    monkeypatch.setattr(components.os.path, "lexists", lambda _path: False)
    return state


def test_minimal_image_records_verified_component_absence(inventory):
    assert components.inspect(IMAGE) == {
        "schema": 1, "image_id": IMAGE,
        "component_absent": {"sqlite-cli": True, "dpkg-source": True},
    }


@pytest.mark.parametrize("package,check", [
    ("sqlite3", "sqlite-cli"), ("dpkg-dev", "dpkg-source"), ("libdpkg-perl", "dpkg-source"),
])
def test_installed_vulnerable_component_blocks(inventory, package, check):
    inventory["packages"] += f"{package}\tinstalled\n"
    assert components.inspect(IMAGE)["component_absent"][check] is False


def test_copied_executable_blocks_even_when_package_missing(inventory, monkeypatch):
    monkeypatch.setattr(components.shutil, "which", lambda name: "/opt/bin/sqlite3" if name == "sqlite3" else None)
    assert components.inspect(IMAGE)["component_absent"]["sqlite-cli"] is False


def test_quilt_module_blocks_even_when_package_missing(inventory, monkeypatch):
    monkeypatch.setattr(components.os.path, "lexists", lambda path: path.endswith("Quilt.pm"))
    assert components.inspect(IMAGE)["component_absent"]["dpkg-source"] is False


def test_missing_or_failed_inventory_is_not_absence(inventory, monkeypatch):
    inventory["packages"] = ""
    with pytest.raises(ValueError):
        components.inspect(IMAGE)

    def failed(*_args, **_kwargs):
        raise subprocess.CalledProcessError(1, "dpkg-query")

    monkeypatch.setattr(components.subprocess, "run", failed)
    with pytest.raises(subprocess.CalledProcessError):
        components.inspect(IMAGE)
