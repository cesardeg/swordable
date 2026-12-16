"""Integrity, schema, CSV-quoting, and bitmap-font glyph validator for locale TSV files."""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Optional, Sequence

from .assets import resolve_platform_font_sources
from .exceptions import ValidationError
from .locales import DATA_DIR, LocaleSpec, Platform, get_locale, get_supported_locales

logger = logging.getLogger(__name__)

CHAR_ID_PATTERN = re.compile(r'char\s+id="(\d+)"')
UTF8_BOM = b"\xef\xbb\xbf"

REQUIRED_HEADERS: dict[str, tuple[str, ...]] = {
    "strings.tsv": ("id", "English"),
    "dialog.tsv": ("id", "user", "icon", "portrait", "English"),
}

TEXT_COLUMN_INDEX: dict[str, int] = {
    "strings.tsv": 1,
    "dialog.tsv": 4,
}

METADATA_COLUMNS: dict[str, tuple[tuple[int, str], ...]] = {
    "strings.tsv": ((0, "id"),),
    "dialog.tsv": ((0, "id"), (1, "user"), (2, "icon"), (3, "portrait")),
}


def load_locale_font_glyph_tables(
    locale: LocaleSpec,
    *,
    data_root: Path = DATA_DIR,
) -> dict[str, set[int]]:
    """Loads per-font supported Unicode codepoints across both `desktop` and `mobile` targets.

    Keeping each `.fnt` table separate (rather than taking a union across fonts) ensures characters
    missing from a specific font family (e.g. `arial_narrow` vs `conduit_itc`) or DPI scale
    (`1x`, `2x`, `4x`/`_ipad`) are caught instead of masked by another font file.
    """
    tables: dict[str, set[int]] = {}
    parsed_cache: dict[Path, set[int]] = {}
    platforms: tuple[Platform, ...] = ("desktop", "mobile")

    for platform in platforms:
        font_map = resolve_platform_font_sources(
            locale,
            platform,
            data_root=data_root,
            include_originals=True,
        )
        for fname, path in sorted(font_map.items()):
            if not fname.endswith(".fnt") or not path.is_file():
                continue
            resolved = path.resolve()
            glyphs = parsed_cache.get(resolved)
            if glyphs is None:
                text = resolved.read_text(encoding="utf-8")
                glyphs = {9, 10, 13} | {
                    int(match.group(1)) for match in CHAR_ID_PATTERN.finditer(text)
                }
                parsed_cache[resolved] = glyphs
            tables[f"{platform}:{fname}"] = glyphs

    return tables


def load_locale_glyph_codepoints(
    locale: LocaleSpec,
    *,
    data_root: Path = DATA_DIR,
) -> set[int]:
    """Returns Unicode codepoints guaranteed to exist in every `.fnt` file for `locale`."""
    tables = load_locale_font_glyph_tables(locale, data_root=data_root)
    if not tables:
        return set()
    return set.intersection(*tables.values())


def _has_unbalanced_csv_quotes(cell: str) -> bool:
    """Checks whether a TSV cell starting with `"` has unbalanced CSV outer/escaped quotes."""
    if not cell.startswith('"'):
        return False
    if len(cell) < 2 or not cell.endswith('"'):
        return True
    inner = cell[1:-1].replace('""', "")
    return '"' in inner


def _read_and_check_tsv_lines(tsv_path: Path, filename: str) -> tuple[list[list[str]], list[str]]:
    """Reads `tsv_path` as strict UTF-8 without BOM and validates header & uniform column counts."""
    errors: list[str] = []
    if not tsv_path.is_file():
        return [], [f"{tsv_path}: file not found"]

    raw = tsv_path.read_bytes()
    if raw.startswith(UTF8_BOM):
        errors.append(f"{tsv_path}:1: file must not start with a UTF-8 BOM (\\ufeff)")

    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        return [], [f"{tsv_path}: invalid UTF-8 encoding at byte {exc.start}: {exc.reason}"]

    lines = text.splitlines()
    if not lines:
        return [], [f"{tsv_path}: file is empty"]

    rows = [line.split("\t") for line in lines]
    expected_cols = len(rows[0])

    required_prefix = REQUIRED_HEADERS.get(filename)
    if required_prefix:
        actual_prefix = tuple(rows[0][: len(required_prefix)])
        if actual_prefix != required_prefix:
            errors.append(
                f"{tsv_path}:1: invalid header {rows[0][:len(required_prefix)]!r}; "
                f"expected prefix {list(required_prefix)!r}"
            )

    for line_no, cells in enumerate(rows[1:], start=2):
        if len(cells) != expected_cols:
            errors.append(
                f"{tsv_path}:{line_no}: expected {expected_cols} tab-separated columns, "
                f"found {len(cells)} (check for stray tabs or unescaped line breaks)"
            )

    return rows, errors


def validate_locale(
    locale: LocaleSpec,
    *,
    data_root: Path = DATA_DIR,
    reference_dir_name: str = "english",
) -> list[str]:
    """Validates all TSV tables and font glyph coverage for a single `LocaleSpec`.

    Returns a list of human-readable error strings (empty list means valid).
    """
    errors: list[str] = []
    locale_dir = data_root / "locales" / locale.directory
    if not locale_dir.is_dir():
        return [f"Locale '{locale.code}': directory not found at {locale_dir}"]

    # Verify all configured font files exist across desktop & mobile and load per-font glyph tables
    try:
        font_tables = load_locale_font_glyph_tables(locale, data_root=data_root)
        supported_glyphs = (
            set.intersection(*font_tables.values()) if font_tables else set()
        )
    except ValidationError as exc:
        errors.append(str(exc))
        font_tables = {}
        supported_glyphs = set()

    ref_dir = data_root / "locales" / reference_dir_name
    if not ref_dir.is_dir() and not reference_dir_name.startswith("_"):
        prefixed_ref = data_root / "locales" / f"_{reference_dir_name}"
        if prefixed_ref.is_dir():
            ref_dir = prefixed_ref

    for filename in locale.tsv_files:
        loc_path = locale_dir / filename
        loc_rows, structural_errors = _read_and_check_tsv_lines(loc_path, filename)
        errors.extend(structural_errors)
        if structural_errors:
            continue

        text_col = TEXT_COLUMN_INDEX.get(filename)
        ref_rows: Optional[list[list[str]]] = None

        if locale.strict_reference and (ref_dir / filename).is_file():
            ref_rows, ref_errs = _read_and_check_tsv_lines(ref_dir / filename, filename)
            if ref_errs:
                errors.extend(ref_errs)
                ref_rows = None

        if ref_rows is not None and len(loc_rows) != len(ref_rows):
            errors.append(
                f"{loc_path}: expected {len(ref_rows)} rows (matching {reference_dir_name}/{filename}), "
                f"found {len(loc_rows)}"
            )

        for idx, cells in enumerate(loc_rows[1:], start=2):
            ref_cells = (
                ref_rows[idx - 1]
                if ref_rows is not None and (idx - 1) < len(ref_rows)
                else None
            )

            # 1. Row-by-row metadata column parity against English reference
            if ref_cells is not None:
                for col_idx, col_name in METADATA_COLUMNS.get(filename, ()):
                    if cells[col_idx] != ref_cells[col_idx]:
                        errors.append(
                            f"{loc_path}:{idx}: column '{col_name}' mismatch: "
                            f"found {cells[col_idx]!r}, expected {ref_cells[col_idx]!r}"
                        )

            if text_col is None or text_col >= len(cells):
                continue

            loc_text = cells[text_col]
            ref_text = (
                ref_cells[text_col]
                if ref_cells is not None and text_col < len(ref_cells)
                else None
            )

            # 2. Empty/non-empty parity with English reference
            if ref_text is not None and bool(ref_text.strip()) and not bool(loc_text.strip()):
                row_id = cells[0] or f"line {idx}"
                errors.append(
                    f"{loc_path}:{idx}: translation for '{row_id}' is empty, "
                    f"but reference text is non-empty"
                )

            # 3. Balanced CSV quotes
            if _has_unbalanced_csv_quotes(loc_text):
                errors.append(f"{loc_path}:{idx}: unbalanced CSV double quotes in text column")

            # 4. Bitmap font glyph coverage across every desktop & mobile .fnt file
            #    (skipping Switch `*_SPECIAL` registration-only rows, and ignoring characters
            #    already present in an optional local reference cell)
            is_special_charset_row = filename == "strings.tsv" and cells[0].endswith("_SPECIAL")
            if font_tables and not is_special_charset_row:
                ref_chars = set(ref_text) if ref_text else set()
                for ch in loc_text:
                    cp = ord(ch)
                    if cp not in supported_glyphs and ch not in ref_chars:
                        missing_fonts = sorted(
                            label for label, table in font_tables.items() if cp not in table
                        )
                        fonts_detail = ", ".join(missing_fonts[:4])
                        if len(missing_fonts) > 4:
                            fonts_detail += f", +{len(missing_fonts) - 4} more"
                        errors.append(
                            f"{loc_path}:{idx}: character {ch!r} (U+{cp:04X}) is not "
                            f"registered in '{locale.code}' bitmap fonts ({fonts_detail})"
                        )

    return errors


def validate_locales(
    locale_codes: Optional[Sequence[str]] = None,
    *,
    data_root: Path = DATA_DIR,
) -> None:
    """Validates target locales (or all present supported locales when `locale_codes` is None).

    Raises `ValidationError` summarizing all detected issues if any check fails.
    """
    if locale_codes:
        specs = [get_locale(code) for code in locale_codes]
    else:
        # Validate all registered locales whose directory exists on disk
        specs = [
            spec
            for spec in get_supported_locales().values()
            if (data_root / "locales" / spec.directory).is_dir()
        ]
        if not specs:
            raise ValidationError(f"No locale directories found under {data_root / 'locales'}")

    all_errors: list[str] = []
    for spec in specs:
        errs = validate_locale(spec, data_root=data_root)
        if errs:
            all_errors.extend(errs)
        else:
            logger.info("Locale '%s' (%s): OK", spec.code, spec.display_name)

    if all_errors:
        preview = "\n  - ".join(all_errors[:25])
        more = (
            f"\n  ... and {len(all_errors) - 25} more error(s)."
            if len(all_errors) > 25
            else ""
        )
        raise ValidationError(
            f"Locale validation failed with {len(all_errors)} error(s):\n  - {preview}{more}"
        )
