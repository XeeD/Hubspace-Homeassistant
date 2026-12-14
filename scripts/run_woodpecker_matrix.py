"""Run the generated GitHub tox matrix in one Woodpecker job."""

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

from phcc_matrix import tox_env_to_python_version


def main() -> None:
    """Install absent interpreters and run the selected environments offline."""
    matrix = json.load(sys.stdin)
    if not matrix:
        raise SystemExit("The Home Assistant test matrix is empty")

    environments = []
    versions = set()
    for row in matrix:
        name = row["toxenv"]
        version = row["python"]
        if (
            not re.fullmatch(r"py[0-9]+-ha[0-9]{6}", name)
            or tox_env_to_python_version(name) != version
        ):
            raise SystemExit(f"Invalid Home Assistant matrix row: {row!r}")
        environments.append(name)
        versions.add(version)

    environment = {**os.environ, "PHCC_INDEX_OFFLINE": "1"}
    current = f"{sys.version_info.major}.{sys.version_info.minor}"
    additional = versions - {current}
    if additional:
        uv = Path(sys.executable).with_name("uv")
        bin_dir = subprocess.check_output([uv, "python", "dir", "--bin"], text=True)
        environment["PATH"] = os.pathsep.join(
            [bin_dir.strip(), environment.get("PATH", os.defpath)]
        )
        missing = sorted(
            version
            for version in additional
            if shutil.which(f"python{version}", path=environment["PATH"]) is None
        )
        if missing:
            subprocess.run([uv, "python", "install", *missing], check=True)

    subprocess.run(
        [
            sys.executable,
            "-m",
            "tox",
            "run-parallel",
            "-p",
            "2",
            "-o",
            "-e",
            ",".join(environments),
        ],
        check=True,
        env=environment,
    )


if __name__ == "__main__":
    main()
