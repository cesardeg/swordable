"""Sworcery localization and packaging toolkit."""

from __future__ import annotations

from .archive import SevenZipArchive, find_7zip_binary
from .assets import stage_localization_assets
from .catalog import CatalogEntry, build_catalog_bytes, parse_catalog, write_catalog
from .desktop import (
    DesktopBuildResult,
    PatchBundleResult,
    build_desktop,
    build_patch_bundle,
    package_manual_zip,
)
from .exceptions import (
    ArchiveError,
    MissingDependencyError,
    SworceryToolError,
    ValidationError,
)
from .ios import build_ios, patch_info_plist
from .locales import (
    CYRILLIC_FONTS,
    DEFAULT_LOCALE,
    EXTRA_LOCALES_ENV_VAR,
    FONT_PRESETS,
    LATIN_FONTS,
    SUPPORTED_LOCALES,
    FontAsset,
    LocaleSpec,
    font_family,
    get_locale,
    get_supported_locales,
    load_extra_locales,
)
from .release import generate_checksums, package_release_assets, release_base_name
from .tsv_filter import DROP_RULES, DropRule, copy_with_rules, filter_tsv, rules_for
from .validator import load_locale_glyph_codepoints, validate_locale, validate_locales

__all__ = [
    "ArchiveError",
    "CYRILLIC_FONTS",
    "CatalogEntry",
    "DEFAULT_LOCALE",
    "DROP_RULES",
    "DesktopBuildResult",
    "DropRule",
    "EXTRA_LOCALES_ENV_VAR",
    "FONT_PRESETS",
    "FontAsset",
    "LATIN_FONTS",
    "LocaleSpec",
    "MissingDependencyError",
    "PatchBundleResult",
    "SUPPORTED_LOCALES",
    "SevenZipArchive",
    "SworceryToolError",
    "ValidationError",
    "build_catalog_bytes",
    "build_desktop",
    "build_ios",
    "build_patch_bundle",
    "copy_with_rules",
    "filter_tsv",
    "find_7zip_binary",
    "font_family",
    "generate_checksums",
    "get_locale",
    "get_supported_locales",
    "load_extra_locales",
    "load_locale_glyph_codepoints",
    "package_manual_zip",
    "package_release_assets",
    "parse_catalog",
    "patch_info_plist",
    "release_base_name",
    "rules_for",
    "stage_localization_assets",
    "validate_locale",
    "validate_locales",
    "write_catalog",
]
