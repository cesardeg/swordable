"""Binary generator and parser for `sworcery.dat.cat` index catalogs.

`sworcery.dat` is a standard PKZIP archive whose Central Directory entries are indexed in a
companion `sworcery.dat.cat` file. For each Central Directory File Header (`PK\\x01\\x02`),
the `.cat` file stores:
  - `uint32_le`: UTF-8 byte length of the lowercased entry path
  - `bytes`:     lowercased UTF-8 entry path
  - `uint32_le`: byte offset of the Central Directory File Header inside `sworcery.dat`
  - `uint32_le`: 0-based sequential entry index
"""

from __future__ import annotations

import logging
import struct
from dataclasses import dataclass
from pathlib import Path

from .exceptions import ArchiveError

logger = logging.getLogger(__name__)

EOCD_SIGNATURE = b"PK\x05\x06"
CENTRAL_DIR_HEADER_SIGNATURE = 0x02014B50
CENTRAL_DIR_FIXED_SIZE = 46
EOCD_SEARCH_WINDOW = 65557  # 22-byte EOCD + max 65535-byte ZIP comment


@dataclass(frozen=True)
class CatalogEntry:
    """Single indexed entry parsed from or written to `sworcery.dat.cat`."""

    path: str
    header_offset: int
    index: int


def _find_central_directory_offset(dat_bytes: bytes) -> int:
    search_start = max(0, len(dat_bytes) - EOCD_SEARCH_WINDOW)
    eocd_pos = dat_bytes.rfind(EOCD_SIGNATURE, search_start)
    if eocd_pos < 0 or eocd_pos + 22 > len(dat_bytes):
        raise ArchiveError(
            "Invalid sworcery.dat archive: ZIP End of Central Directory (PK\\x05\\x06) not found."
        )
    cd_offset: int = struct.unpack_from("<I", dat_bytes, eocd_pos + 16)[0]
    if cd_offset >= len(dat_bytes):
        raise ArchiveError(
            f"Invalid sworcery.dat archive: Central Directory offset {cd_offset} exceeds file size."
        )
    return cd_offset


def build_catalog_bytes(dat_bytes: bytes) -> bytes:
    """Builds the exact binary contents of `sworcery.dat.cat` from raw `sworcery.dat` bytes."""
    pos = _find_central_directory_offset(dat_bytes)
    out = bytearray()
    index = 0

    while pos + CENTRAL_DIR_FIXED_SIZE <= len(dat_bytes):
        sig = struct.unpack_from("<I", dat_bytes, pos)[0]
        if sig != CENTRAL_DIR_HEADER_SIGNATURE:
            break

        name_len, extra_len, comment_len = struct.unpack_from("<HHH", dat_bytes, pos + 28)
        name_start = pos + CENTRAL_DIR_FIXED_SIZE
        name_end = name_start + name_len
        if name_end > len(dat_bytes):
            raise ArchiveError(
                f"Truncated Central Directory entry at offset {pos} in sworcery.dat."
            )

        lowered_path = dat_bytes[name_start:name_end].decode("utf-8").lower().encode("utf-8")
        out += struct.pack("<I", len(lowered_path))
        out += lowered_path
        out += struct.pack("<II", pos, index)

        index += 1
        pos = name_end + extra_len + comment_len

    if index == 0:
        raise ArchiveError("No Central Directory entries found in sworcery.dat.")

    return bytes(out)


def write_catalog(dat_path: Path, cat_path: Path | None = None) -> Path:
    """Generates `sworcery.dat.cat` alongside `dat_path` (or at `cat_path` if specified)."""
    if not dat_path.is_file():
        raise ArchiveError(f"Archive file not found: {dat_path}")

    target_cat = cat_path if cat_path is not None else dat_path.with_name(f"{dat_path.name}.cat")
    cat_bytes = build_catalog_bytes(dat_path.read_bytes())
    target_cat.parent.mkdir(parents=True, exist_ok=True)
    target_cat.write_bytes(cat_bytes)
    logger.info("Generated catalog %s (%d bytes)", target_cat, len(cat_bytes))
    return target_cat


def parse_catalog(cat_bytes: bytes) -> list[CatalogEntry]:
    """Parses raw `sworcery.dat.cat` bytes into structured `CatalogEntry` records."""
    entries: list[CatalogEntry] = []
    pos = 0
    total = len(cat_bytes)

    while pos < total:
        if pos + 4 > total:
            raise ArchiveError("Truncated path length in .cat file.")
        path_len = struct.unpack_from("<I", cat_bytes, pos)[0]
        pos += 4

        if pos + path_len + 8 > total:
            raise ArchiveError("Truncated entry record in .cat file.")
        path = cat_bytes[pos : pos + path_len].decode("utf-8")
        pos += path_len

        header_offset, index = struct.unpack_from("<II", cat_bytes, pos)
        pos += 8
        entries.append(CatalogEntry(path=path, header_offset=header_offset, index=index))

    return entries
