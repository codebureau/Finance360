"""Local-only: every Importer must read the real exports kept in ``private/samples/<vendor>/``.

The folder is gitignored and absent in CI and in fresh clones, so this skips there. It exists
because an Importer built from a second-hand description (and fixtures invented to match) can pass
every test and still reject a real export. Nothing here asserts a value: it checks that the
registry's Importer claims each file, parses it, and finds a Stream and an account reference. On
failure only a row number and column are reported, never a value.

A column file read through an Import profile (ADR-0036) is checked the same way: a folder
``private/samples/<vendor>/`` that holds an ``import_profile.json`` has every ``*.csv`` beside it
read through that profile by the generic column-file Importer. Where the folder, the profile or the
exports are absent it skips. On failure only a row number and a reason are reported, never a cell.

The folder is found in the main checkout via git's common dir (so it works from an agent worktree),
or via ``FINANCE360_PRIVATE_SAMPLES``.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

from finance360.capabilities.imports import registry
from finance360.capabilities.imports.importer import STREAMS, UNRECOGNISED
from finance360.capabilities.imports.profile import load_profile
from finance360.plugins.importers.column_file import ColumnFileImporter
from finance360.plugins.importers.vanguard_pi import IMPORTER

VENDOR = "vanguard"  # the folder under private/samples/ holding this Importer's exports


def _samples_root() -> Path | None:
    if env := os.environ.get("FINANCE360_PRIVATE_SAMPLES"):
        return Path(env)
    here = Path(__file__).resolve().parent
    try:
        common = subprocess.run(  # noqa: S603
            ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],  # noqa: S607
            capture_output=True,
            text=True,
            check=True,
            cwd=here,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None
    return Path(common).parent / "private" / "samples"


def _exports() -> list[Path]:
    root = _samples_root()
    folder = root / VENDOR if root else None
    return sorted(folder.glob("*.csv")) if folder and folder.is_dir() else []


EXPORTS = _exports()


@pytest.mark.skipif(not EXPORTS, reason="no real exports in private/samples/vanguard")
@pytest.mark.parametrize("path", EXPORTS, ids=[f"export-{n}" for n in range(len(EXPORTS))])
def test_the_vanguard_importer_reads_a_real_export(path: Path) -> None:
    registry.register(IMPORTER)
    content, name = path.read_bytes(), path.name
    assert registry.claimants(content, name) == [IMPORTER], "no single Importer claims the file"
    assert IMPORTER.claims(content, ""), "recognition must not depend on the file name"
    parsed = IMPORTER.parse(content, {}, name)  # an ImporterError names only a row and column
    assert parsed.rows, "the file parsed to no rows"
    assert parsed.stream in STREAMS
    assert parsed.account_reference is not None, "no account reference found"
    assert parsed.coverage_from <= parsed.coverage_to


PROFILE_FILE = (
    "import_profile.json"  # beside the exports it describes, in the same gitignored folder
)


def _profiled_exports() -> list[tuple[Path, Path]]:
    root = _samples_root()
    if root is None or not root.is_dir():
        return []
    return [
        (profile, export)
        for profile in sorted(root.glob(f"*/{PROFILE_FILE}"))
        for export in sorted(profile.parent.glob("*.csv"))
    ]


PROFILED = _profiled_exports()


@pytest.mark.skipif(not PROFILED, reason="no real export with an import_profile.json beside it")
@pytest.mark.parametrize(
    ("profile_path", "path"), PROFILED, ids=[f"profiled-export-{n}" for n in range(len(PROFILED))]
)
def test_the_column_file_importer_reads_a_real_export_through_its_import_profile(
    profile_path: Path, path: Path
) -> None:
    profile = load_profile(json.loads(profile_path.read_text(encoding="utf-8")))  # the guard runs
    importer = ColumnFileImporter(lambda: [profile])
    content = path.read_bytes()
    assert importer.claims(content, ""), "the profile does not recognise the file by its header"
    parsed = importer.parse(content, {"profile": profile.key}, path.name)  # names rows, not cells
    assert parsed.stream in STREAMS
    assert parsed.coverage_from <= parsed.coverage_to
    unmapped = [r.row_no for r in parsed.rows if r.kind == UNRECOGNISED]
    assert not unmapped, f"{len(unmapped)} rows have a Type the profile does not map"
