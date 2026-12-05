"""Clean wrapper around 7-Zip (`7za` / `7z` / `7zz`) for PKZIP + ZipCrypto `.dat` archives.

Why 7-Zip instead of `py7zr` or stdlib `zipfile`?
  - `sworcery.dat` is a PKZIP container (`PK\\x03\\x04`) encrypted with PKWARE `ZipCrypto` + `Deflate`.
  - `py7zr` only supports the `.7z` format (`7z\\xBC\\xAF...`) and raises `Bad7zFile` on `.dat`.
  - Python's stdlib `zipfile` can decrypt `ZipCrypto`, but cannot write encrypted entries and
    appends duplicates instead of updating existing entries in place.
  - `7za` / `7z` updates modified entries in place in <0.2s while keeping untouched entries intact.
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Optional, Sequence

from .exceptions import ArchiveError, MissingDependencyError, ValidationError

logger = logging.getLogger(__name__)


def find_7zip_binary(explicit_binary: Optional[str] = None) -> str:
    """Locates a working 7-Zip CLI executable (`7za`, `7z`, or `7zz`)."""
    candidates: list[str] = []
    env_bin = explicit_binary or os.getenv("SWORCERY_7Z_BIN")
    if env_bin:
        candidates.append(env_bin)

    for name in ("7za", "7z", "7zz"):
        resolved = shutil.which(name)
        if resolved:
            candidates.append(resolved)

    if sys.platform == "win32":
        candidates.extend(
            [
                r"C:\Program Files\7-Zip\7z.exe",
                r"C:\Program Files\7-Zip\7za.exe",
                r"C:\Program Files (x86)\7-Zip\7z.exe",
                r"C:\Program Files (x86)\7-Zip\7za.exe",
            ]
        )
    elif sys.platform == "darwin":
        candidates.extend(
            [
                "/opt/homebrew/bin/7za",
                "/opt/homebrew/bin/7z",
                "/usr/local/bin/7za",
                "/usr/local/bin/7z",
            ]
        )

    for candidate in candidates:
        if Path(candidate).is_file():
            return candidate

    raise MissingDependencyError(
        "7-Zip CLI ('7za' or '7z') was not found on PATH. "
        "Install it via 'brew install p7zip' (macOS), 'sudo apt install p7zip-full' (Linux), "
        "or 'choco install 7zip' (Windows), or set SWORCERY_7Z_BIN."
    )


def _redact_args(args: Sequence[str]) -> str:
    """Formats command arguments safely without leaking `-p<password>` values."""
    safe = ["-p***" if arg.startswith("-p") else arg for arg in args]
    return " ".join(safe)


def _require_password(password: Optional[str]) -> str:
    resolved = os.getenv("SWORCERY_PASSWORD") if password is None else password
    if not resolved:
        raise ValidationError(
            "Archive password is required. Set SWORCERY_PASSWORD or pass --password."
        )
    return resolved


class SevenZipArchive:
    """Performs ZipCrypto `.dat` unpack, in-place update, and archive creation via 7-Zip."""

    def __init__(self, binary: Optional[str] = None) -> None:
        self.binary = find_7zip_binary(binary)

    def _run(self, args: list[str], *, cwd: Optional[Path] = None) -> str:
        cmd = [self.binary, *args]
        logger.debug("Running: %s", _redact_args(cmd))
        result = subprocess.run(
            cmd,
            cwd=str(cwd) if cwd else None,
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            stderr = (result.stderr or result.stdout or "").strip()
            raise ArchiveError(
                f"7-Zip command failed (exit {result.returncode}): {_redact_args(cmd)}\n{stderr}"
            )
        return result.stdout

    def unpack(
        self,
        dat_path: Path,
        output_dir: Path,
        password: Optional[str] = None,
        *,
        files: Optional[Sequence[str]] = None,
    ) -> None:
        """Extracts all entries (or `files` subset) from `dat_path` into `output_dir`."""
        resolved_dat = dat_path.resolve()
        if not resolved_dat.is_file():
            raise ValidationError(f"Archive file does not exist: {dat_path}")

        pwd = _require_password(password)
        output_dir.mkdir(parents=True, exist_ok=True)

        if files:
            with tempfile.TemporaryDirectory(prefix="sworcery-list-") as tmp:
                listfile = Path(tmp) / "include.txt"
                listfile.write_bytes(("\n".join(files) + "\n").encode("utf-8"))
                self._run(
                    [
                        "x",
                        "-tzip",
                        "-aoa",
                        "-y",
                        str(resolved_dat),
                        f"-i@{listfile}",
                        f"-o{output_dir.resolve()}",
                        f"-p{pwd}",
                    ]
                )
        else:
            self._run(
                [
                    "x",
                    "-tzip",
                    "-aoa",
                    "-y",
                    str(resolved_dat),
                    f"-o{output_dir.resolve()}",
                    f"-p{pwd}",
                ]
            )

    def update(
        self,
        dat_path: Path,
        staging_dir: Path,
        rel_files: Sequence[str],
        password: Optional[str] = None,
    ) -> None:
        """Updates `rel_files` inside an existing `dat_path` using PKZIP + ZipCrypto."""
        resolved_dat = dat_path.resolve()
        if not resolved_dat.is_file():
            raise ValidationError(f"Archive file does not exist: {dat_path}")
        if not staging_dir.is_dir():
            raise ValidationError(f"Staging directory does not exist: {staging_dir}")
        if not rel_files:
            raise ValidationError("No files provided to update in archive.")

        pwd = _require_password(password)
        normalized = [p.replace("\\", "/") for p in rel_files]

        with tempfile.TemporaryDirectory(prefix="sworcery-list-") as tmp:
            listfile = Path(tmp) / "update.txt"
            listfile.write_bytes(("\n".join(normalized) + "\n").encode("utf-8"))
            self._run(
                [
                    "u",
                    "-tzip",
                    "-mem=ZipCrypto",
                    "-y",
                    str(resolved_dat),
                    f"@{listfile}",
                    f"-p{pwd}",
                ],
                cwd=staging_dir.resolve(),
            )

    def create_from_directory(
        self,
        source_dir: Path,
        output_dat_path: Path,
        password: Optional[str] = None,
    ) -> Path:
        """Creates a new PKZIP + ZipCrypto `sworcery.dat` archive from all files in `source_dir`."""
        resolved_src = source_dir.resolve()
        if not resolved_src.is_dir():
            raise ValidationError(f"Source directory does not exist: {source_dir}")

        pwd = _require_password(password)
        rel_files = sorted(
            p.relative_to(resolved_src).as_posix()
            for p in resolved_src.rglob("*")
            if p.is_file()
        )
        if not rel_files:
            raise ValidationError(f"Source directory is empty: {source_dir}")

        resolved_out = output_dat_path.resolve()
        resolved_out.parent.mkdir(parents=True, exist_ok=True)
        if resolved_out.exists():
            resolved_out.unlink()

        with tempfile.TemporaryDirectory(prefix="sworcery-list-") as tmp:
            listfile = Path(tmp) / "create.txt"
            listfile.write_bytes(("\n".join(rel_files) + "\n").encode("utf-8"))
            self._run(
                [
                    "a",
                    "-tzip",
                    "-mem=ZipCrypto",
                    "-y",
                    str(resolved_out),
                    f"@{listfile}",
                    f"-p{pwd}",
                ],
                cwd=resolved_src,
            )

        return resolved_out
