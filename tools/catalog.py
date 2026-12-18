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
import os
import struct
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .exceptions import ArchiveError, ValidationError

logger = logging.getLogger(__name__)

EOCD_SIGNATURE = b"PK\x05\x06"
CENTRAL_DIR_HEADER_SIGNATURE = 0x02014B50
CENTRAL_DIR_FIXED_SIZE = 46
EOCD_FIXED_SIZE = 22
EOCD_SEARCH_WINDOW = 65557  # 22-byte EOCD + max 65535-byte ZIP comment
PATCH_COMMENT_PREFIX = "sworcery-l10n:locale="


@dataclass(frozen=True)
class CatalogEntry:
    """Single indexed entry parsed from or written to `sworcery.dat.cat`."""

    path: str
    header_offset: int
    index: int


def normalize_patch_version(version: Optional[str]) -> Optional[str]:
    """Normalizes an optional patch version (e.g. `v1.0.0` -> `1.0.0`) for EOCD metadata."""
    if version is None:
        return None
    cleaned = version.strip()
    if not cleaned:
        return None
    if cleaned[0] in ("v", "V") and len(cleaned) > 1:
        cleaned = cleaned[1:].strip()
    if not cleaned or any(ch.isspace() or ch == ";" or ord(ch) >= 128 for ch in cleaned):
        raise ValidationError(f"Invalid patch version for PKZIP metadata stamp: {version!r}")
    return cleaned


def encode_locale_comment(locale_code: str, version: Optional[str] = None) -> bytes:
    """Formats the canonical ASCII PKZIP EOCD comment identifying a localized archive."""
    normalized = locale_code.strip().lower()
    if not normalized or any(ch.isspace() or ch == ";" or ord(ch) >= 128 for ch in normalized):
        raise ValidationError(f"Invalid locale code for PKZIP metadata stamp: {locale_code!r}")
    normalized_version = normalize_patch_version(version)
    if normalized_version is not None:
        return f"{PATCH_COMMENT_PREFIX}{normalized};version={normalized_version}".encode("ascii")
    return f"{PATCH_COMMENT_PREFIX}{normalized}".encode("ascii")


def parse_patch_comment(comment: bytes) -> tuple[Optional[str], Optional[str]]:
    """Extracts `(locale, version)` from a `sworcery-l10n:locale=<code>[;version=<ver>]` comment."""
    try:
        decoded = comment.decode("utf-8").strip()
    except UnicodeDecodeError:
        return None, None
    if not decoded.startswith(PATCH_COMMENT_PREFIX):
        return None, None
    parts = decoded[len(PATCH_COMMENT_PREFIX) :].split(";")
    raw_locale = parts[0].strip().lower()
    if not raw_locale or any(ch.isspace() or ord(ch) >= 128 for ch in raw_locale):
        return None, None

    parsed_version: Optional[str] = None
    for part in parts[1:]:
        token = part.strip()
        if token.lower().startswith("version="):
            raw_ver = token[len("version=") :].strip()
            if raw_ver and not any(ch.isspace() or ord(ch) >= 128 for ch in raw_ver):
                parsed_version = raw_ver
            break

    return raw_locale, parsed_version


def parse_locale_comment(comment: bytes) -> Optional[str]:
    """Extracts the locale code from a `sworcery-l10n:locale=<code>` PKZIP EOCD comment, if present."""
    return parse_patch_comment(comment)[0]


def find_eocd_offset(dat_bytes: bytes) -> int:
    """Locates the authentic ZIP End of Central Directory (`PK\\x05\\x06`) record offset."""
    total_len = len(dat_bytes)
    if total_len < EOCD_FIXED_SIZE:
        raise ArchiveError(
            "Invalid sworcery.dat archive: ZIP End of Central Directory (PK\\x05\\x06) not found."
        )

    search_start = max(0, total_len - EOCD_SEARCH_WINDOW)
    pos = dat_bytes.rfind(EOCD_SIGNATURE, search_start)
    while pos >= search_start:
        if pos + EOCD_FIXED_SIZE <= total_len:
            comment_len: int = struct.unpack_from("<H", dat_bytes, pos + 20)[0]
            if pos + EOCD_FIXED_SIZE + comment_len == total_len:
                return pos
        if pos == 0:
            break
        pos = dat_bytes.rfind(EOCD_SIGNATURE, search_start, pos)

    raise ArchiveError(
        "Invalid sworcery.dat archive: ZIP End of Central Directory (PK\\x05\\x06) not found."
    )


def _find_central_directory_bounds(dat_bytes: bytes) -> tuple[int, int]:
    eocd_pos = find_eocd_offset(dat_bytes)
    cd_offset: int = struct.unpack_from("<I", dat_bytes, eocd_pos + 16)[0]
    if cd_offset >= len(dat_bytes) or cd_offset > eocd_pos:
        raise ArchiveError(
            f"Invalid sworcery.dat archive: Central Directory offset {cd_offset} exceeds file size."
        )
    return cd_offset, eocd_pos


def _atomic_write_bytes(target_path: Path, payload: bytes) -> None:
    target_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{target_path.name}.",
        suffix=".tmp",
        dir=str(target_path.parent),
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as fp:
            fp.write(payload)
            fp.flush()
            os.fsync(fp.fileno())
        os.replace(tmp_path, target_path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def set_zip_locale_comment(
    zip_path: Path,
    locale_code: str,
    *,
    version: Optional[str] = None,
) -> None:
    """Stamps `sworcery-l10n:locale=<code>[;version=<ver>]` onto the PKZIP EOCD comment atomically."""
    if not zip_path.is_file():
        raise ArchiveError(f"Archive file not found: {zip_path}")

    comment = encode_locale_comment(locale_code, version=version)
    if len(comment) > 0xFFFF:
        raise ValidationError("PKZIP archive comment exceeds 65535-byte limit.")

    raw = zip_path.read_bytes()
    eocd_pos = find_eocd_offset(raw)
    updated = (
        raw[: eocd_pos + 20]
        + struct.pack("<H", len(comment))
        + comment
    )
    _atomic_write_bytes(zip_path, updated)


def read_zip_patch_metadata(zip_path: Path) -> tuple[Optional[str], Optional[str]]:
    """Reads only the tail of `zip_path` and returns its stamped `(locale, version)` metadata."""
    if not zip_path.is_file():
        raise ArchiveError(f"Archive file not found: {zip_path}")

    with zip_path.open("rb") as fp:
        fp.seek(0, os.SEEK_END)
        size = fp.tell()
        read_len = min(size, EOCD_SEARCH_WINDOW)
        fp.seek(size - read_len)
        tail = fp.read(read_len)

    eocd_rel = find_eocd_offset(tail)
    comment_len: int = struct.unpack_from("<H", tail, eocd_rel + 20)[0]
    comment = tail[eocd_rel + EOCD_FIXED_SIZE : eocd_rel + EOCD_FIXED_SIZE + comment_len]
    return parse_patch_comment(comment)


def read_zip_locale_comment(zip_path: Path) -> Optional[str]:
    """Reads only the tail of `zip_path` and returns its stamped locale code, if any."""
    return read_zip_patch_metadata(zip_path)[0]


def _encode_catalog_from_central_directory(cd_bytes: bytes, *, cd_offset: int) -> bytes:
    """Encodes `sworcery.dat.cat` records from a Central Directory byte slice and its file offset."""
    pos = 0
    cd_len = len(cd_bytes)
    out = bytearray()
    index = 0

    while pos + CENTRAL_DIR_FIXED_SIZE <= cd_len:
        sig = struct.unpack_from("<I", cd_bytes, pos)[0]
        if sig != CENTRAL_DIR_HEADER_SIGNATURE:
            break

        name_len, extra_len, comment_len = struct.unpack_from("<HHH", cd_bytes, pos + 28)
        name_start = pos + CENTRAL_DIR_FIXED_SIZE
        name_end = name_start + name_len
        if name_end > cd_len:
            raise ArchiveError(
                f"Truncated Central Directory entry at offset {cd_offset + pos} in sworcery.dat."
            )

        lowered_path = cd_bytes[name_start:name_end].decode("utf-8").lower().encode("utf-8")
        out += struct.pack("<I", len(lowered_path))
        out += lowered_path
        out += struct.pack("<II", cd_offset + pos, index)

        index += 1
        pos = name_end + extra_len + comment_len

    if index == 0:
        raise ArchiveError("No Central Directory entries found in sworcery.dat.")

    return bytes(out)


def build_catalog_bytes(dat_bytes: bytes) -> bytes:
    """Builds the exact binary contents of `sworcery.dat.cat` from raw `sworcery.dat` bytes."""
    cd_offset, eocd_pos = _find_central_directory_bounds(dat_bytes)
    return _encode_catalog_from_central_directory(
        dat_bytes[cd_offset:eocd_pos],
        cd_offset=cd_offset,
    )


def build_catalog_from_file(dat_path: Path) -> bytes:
    """Streams only the trailing Central Directory + EOCD (~55 KB) of `dat_path` to build `.cat`."""
    if not dat_path.is_file():
        raise ArchiveError(f"Archive file not found: {dat_path}")

    with dat_path.open("rb") as fp:
        fp.seek(0, os.SEEK_END)
        file_size = fp.tell()
        if file_size < EOCD_FIXED_SIZE:
            raise ArchiveError(
                "Invalid sworcery.dat archive: ZIP End of Central Directory (PK\\x05\\x06) not found."
            )

        tail_len = min(file_size, EOCD_SEARCH_WINDOW)
        tail_start = file_size - tail_len
        fp.seek(tail_start)
        tail = fp.read(tail_len)

        rel_eocd = find_eocd_offset(tail)
        abs_eocd = tail_start + rel_eocd
        cd_offset: int = struct.unpack_from("<I", tail, rel_eocd + 16)[0]
        if cd_offset >= file_size or cd_offset > abs_eocd:
            raise ArchiveError(
                f"Invalid sworcery.dat archive: Central Directory offset {cd_offset} exceeds file size."
            )

        cd_len = abs_eocd - cd_offset
        if cd_offset >= tail_start:
            rel_cd_start = cd_offset - tail_start
            cd_bytes = tail[rel_cd_start : rel_cd_start + cd_len]
        else:
            fp.seek(cd_offset)
            cd_bytes = fp.read(cd_len)
            if len(cd_bytes) != cd_len:
                raise ArchiveError("Unexpected EOF while reading Central Directory.")

    return _encode_catalog_from_central_directory(cd_bytes, cd_offset=cd_offset)


def write_catalog(dat_path: Path, cat_path: Optional[Path] = None) -> Path:
    """Generates `sworcery.dat.cat` alongside `dat_path` (or at `cat_path` if specified)."""
    target_cat = cat_path if cat_path is not None else dat_path.with_name(f"{dat_path.name}.cat")
    cat_bytes = build_catalog_from_file(dat_path)
    _atomic_write_bytes(target_cat, cat_bytes)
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
