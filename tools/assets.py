"""Staging and validation of localized TSV tables and per-locale bitmap font files."""

from __future__ import annotations

import logging
import shutil
from pathlib import Path

from .exceptions import ValidationError
from .locales import DATA_DIR, VANILLA_FONT_ASSETS, LocaleSpec, Platform
from .tsv_filter import copy_with_rules

logger = logging.getLogger(__name__)


def resolve_platform_font_sources(
    locale: LocaleSpec,
    platform: Platform,
    *,
    data_root: Path = DATA_DIR,
    include_originals: bool = False,
) -> dict[str, Path]:
    """Builds the `{target_filename: local_source_path}` font map for `locale` on `platform`.

    By default (`include_originals=False`), includes only the font files explicitly declared by
    `locale` for `platform`. When `include_originals=True` and vanilla fonts exist locally under
    `data/fonts/_original/` (or `data/fonts/original/`), seeds the map with all vanilla platform
    fonts first before overlaying `locale`'s custom fonts.
    """
    fonts_root = data_root / "fonts"
    mapping: dict[str, Path] = {}

    if include_originals:
        orig_dir = (
            fonts_root / "_original"
            if (fonts_root / "_original").is_dir()
            else fonts_root / "original"
        )
        for vanilla_asset in VANILLA_FONT_ASSETS:
            target = vanilla_asset.target_for(platform)
            if target is None:
                continue
            target_fname = Path(target).name
            src_fname = Path(vanilla_asset.source).name
            for candidate_name in (target_fname, src_fname):
                candidate = orig_dir / candidate_name
                if candidate.is_file():
                    mapping[target_fname] = candidate
                    break

    for asset in locale.fonts:
        rel_target = asset.target_for(platform)
        if rel_target is None:
            continue
        fname = Path(rel_target).name
        src = fonts_root / asset.source
        if not src.is_file():
            raise ValidationError(
                f"Font file declared for locale '{locale.code}' not found: {src}"
            )
        mapping[fname] = src

    return mapping


def resolve_mobile_font_sources(
    locale: LocaleSpec,
    *,
    data_root: Path = DATA_DIR,
    include_originals: bool = False,
) -> dict[str, Path]:
    """Builds the `{target_filename: local_source_path}` map for mobile (`ios` / `ios-scp`)."""
    return resolve_platform_font_sources(
        locale,
        "mobile",
        data_root=data_root,
        include_originals=include_originals,
    )


def stage_localization_assets(
    target_dir: Path,
    locale: LocaleSpec,
    platform: Platform,
    *,
    data_root: Path = DATA_DIR,
) -> list[str]:
    """Copies a locale's TSV tables and platform-specific font files into `target_dir`.

    Validates that every declared TSV and font file exists on disk so missing HD (`_4x` / `_ipad`)
    assets are caught immediately rather than silently skipped.

    Returns:
        Ordered list of relative archive paths (POSIX `/` separators) written under `target_dir`.
    """
    locale_dir = data_root / "locales" / locale.directory
    if not locale_dir.is_dir():
        raise ValidationError(
            f"Locale directory for '{locale.code}' ({locale.display_name}) not found: {locale_dir}"
        )

    fonts_root = data_root / "fonts"
    staged_paths: list[str] = []

    # 1. Stage TSV localization tables (applying platform-specific DropRules)
    for tsv_name in locale.tsv_files:
        src_tsv = locale_dir / tsv_name
        if not src_tsv.is_file():
            raise ValidationError(
                f"Required localization table missing for '{locale.code}': {src_tsv}"
            )
        rel_dest = f"locales/{tsv_name}"
        dest_tsv = target_dir / rel_dest
        copy_with_rules(src_tsv, dest_tsv, platform, tsv_name)
        staged_paths.append(rel_dest)

    # 2. Stage per-locale font files mapped for the target platform
    for font in locale.fonts:
        rel_target = font.target_for(platform)
        if rel_target is None:
            continue

        src_font = fonts_root / font.source
        if not src_font.is_file():
            raise ValidationError(
                f"Font file declared for locale '{locale.code}' not found: {src_font}"
            )

        dest_font = target_dir / rel_target
        dest_font.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_font, dest_font)
        staged_paths.append(rel_target)

    logger.info(
        "Staged %d localized file(s) for '%s' (%s) into %s",
        len(staged_paths),
        locale.code,
        platform,
        target_dir,
    )
    return staged_paths
