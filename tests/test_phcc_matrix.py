"""Tests for phcc_matrix helpers (no PyPI)."""

from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys

_SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

from phcc_matrix import (  # noqa: E402
    PHCC_PROJECT,
    PYCARES_CONSTRAINT_LEGACY,
    PYCARES_CONSTRAINT_MODERN,
    pycares_constraint_for_ha_month,
    write_uv_pycares_override,
)


def test_pycares_constraint_for_ha_month():
    """Legacy pycares 4.x through HA 2026.1; modern 5.x from 2026.2 onward."""
    assert pycares_constraint_for_ha_month("2025.10") == PYCARES_CONSTRAINT_LEGACY
    assert pycares_constraint_for_ha_month("2026.1") == PYCARES_CONSTRAINT_LEGACY
    assert pycares_constraint_for_ha_month("2026.3") == PYCARES_CONSTRAINT_MODERN
    assert pycares_constraint_for_ha_month("2024.12") is None


def test_write_uv_pycares_override_replaces_existing(tmp_path, monkeypatch):
    """write_uv_pycares_override updates override-dependencies via regex."""
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text(
        "[project]\nname = 'x'\n\n[tool.uv]\n"
        'override-dependencies = ["pycares>=4.0.0,<5"]\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "phcc_matrix.PYPROJECT_PATH",
        pyproject,
    )
    monkeypatch.setattr(
        "phcc_matrix.dev_pycares_constraint",
        lambda refresh=False: PYCARES_CONSTRAINT_MODERN,
    )
    assert write_uv_pycares_override() == PYCARES_CONSTRAINT_MODERN
    text = pyproject.read_text(encoding="utf-8")
    assert f'override-dependencies = ["{PYCARES_CONSTRAINT_MODERN}"]' in text
    assert "pycares>=4" not in text


def test_write_uv_pycares_override_inserts_after_uv_section(tmp_path, monkeypatch):
    """write_uv_pycares_override inserts override-dependencies under [tool.uv]."""
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text("[tool.uv]\n\n[tool.uv.sources]\n", encoding="utf-8")
    monkeypatch.setattr("phcc_matrix.PYPROJECT_PATH", pyproject)
    monkeypatch.setattr(
        "phcc_matrix.dev_pycares_constraint",
        lambda refresh=False: PYCARES_CONSTRAINT_LEGACY,
    )
    write_uv_pycares_override()
    text = pyproject.read_text(encoding="utf-8")
    assert f'override-dependencies = ["{PYCARES_CONSTRAINT_LEGACY}"]' in text
    assert text.index("override-dependencies") < text.index("[tool.uv.sources]")


def test_parallel_offline_readers_do_not_rewrite_shared_index(tmp_path):
    """Two tox installers can read the same prepared index without writing it."""
    index = tmp_path / "phcc_version_index.json"
    payload = {
        "versions": {"1.0.0": "2026.7.0", "1.1.0": "2026.12.0"},
        "ha_python_requires": {"2026.7.0": ">=3.14.2", "2026.12.0": ">=3.14.2"},
    }
    original = (json.dumps(payload, indent=2) + "\n").encode()
    index.write_bytes(original)
    os.utime(index, ns=(1_000_000_000, 1_000_000_000))
    original_mtime = index.stat().st_mtime_ns
    env = {
        **os.environ,
        "PHCC_INDEX_OFFLINE": "1",
        "PHCC_INDEX_PATH": str(index),
    }

    with ThreadPoolExecutor(max_workers=2) as pool:
        readers = [
            pool.submit(
                subprocess.run,
                [sys.executable, "-B", str(_SCRIPTS / "phcc_matrix.py"), month],
                env=env,
                check=True,
                capture_output=True,
                text=True,
                timeout=20,
            )
            for month in ("2026.7", "2026.12")
        ]
    assert f"{PHCC_PROJECT}>=1.0.0,<1.1.0\n" in readers[0].result().stdout
    assert f"{PHCC_PROJECT}>=1.1.0\n" in readers[1].result().stdout
    assert index.read_bytes() == original
    assert index.stat().st_mtime_ns == original_mtime
