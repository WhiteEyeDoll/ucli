"""Check built Python archives with pip in fresh environments, outside the checkout.

Installation may download runtime and build dependencies. CLI probes stay local and
never use credentials or contact a UniFi console.
"""

import argparse
import os
import subprocess
import tempfile
import tomllib
import venv
from collections.abc import Sequence
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def project_version(root: Path) -> str:
    """The version ``pyproject.toml`` in ``root`` declares."""
    project = tomllib.loads((root / "pyproject.toml").read_text())["project"]
    return project["version"]


def check_install(artifact: Path, work: Path, version: str) -> None:
    """Install ``artifact`` into a fresh environment in ``work`` and probe its CLI,
    which must report ``version``."""
    environment = work / "venv"
    venv.EnvBuilder(with_pip=True).create(environment)
    python = environment / "bin/python"
    ucli = environment / "bin/ucli"
    # Nothing from the checkout's Python, and none of the developer's ucli
    # settings, which would change what the probes see.
    env = {
        name: value
        for name, value in os.environ.items()
        if name not in {"PYTHONPATH", "PYTHONHOME"} and not name.startswith("UCLI_")
    }
    pip = [
        str(python),
        "-I",
        "-m",
        "pip",
        "--isolated",
        "--no-input",
        "--disable-pip-version-check",
        "--cache-dir",
        str(work / "pip-cache"),
    ]
    for arguments in (["install", str(artifact)], ["check"]):
        subprocess.run([*pip, *arguments], cwd=work, env=env, check=True, timeout=180)
    subprocess.run([str(ucli), "--help"], cwd=work, env=env, check=True, timeout=30)
    report = subprocess.run(
        [str(ucli), "--version"],
        cwd=work,
        env=env,
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    # The release name after the version, such as " (Mallard)", is the CLI's
    # own; this script runs outside the checkout and cannot import it.
    shown = report.stdout.removesuffix("\n").partition(" (")[0]
    if shown != f"ucli v{version}" or report.stderr:
        raise RuntimeError("Installed CLI did not report the project's version")
    print(f"Verified pip installation: {artifact.name}")


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifacts", nargs="+", type=Path)
    args = parser.parse_args(argv)
    version = project_version(ROOT)
    for artifact in args.artifacts:
        with tempfile.TemporaryDirectory(prefix="ucli-package-check-") as temporary:
            check_install(artifact.resolve(strict=True), Path(temporary), version)


if __name__ == "__main__":
    main()
