"""Centralized repository paths, supported locales, and per-locale font specifications.

Official locales are declared in `SUPPORTED_LOCALES`. Local or experimental locales can be
registered dynamically at runtime without editing repository source files by placing a gitignored
`data/locales/_locales.json` file (auto-loaded when present and non-empty), or by setting the
`SWORCERY_EXTRA_LOCALES` environment variable (inline JSON object or path to a JSON file, which
overrides `_locales.json`):

    export SWORCERY_EXTRA_LOCALES='{
      "xx": {
        "directory": "_custom",
        "display_name": "Custom",
        "font_preset": "cyrillic",
        "strict_reference": false
      }
    }'

To contribute a new official language:
1. Place its `dialog.tsv` and `strings.tsv` files in `data/locales/<directory>/`.
2. Place any custom font `.fnt` / `_0.png` files in `data/fonts/<font_folder>/`.
3. Register a new `LocaleSpec` entry in `SUPPORTED_LOCALES` below.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Optional

from .exceptions import ValidationError

Platform = Literal["desktop", "mobile"]

TOOLS_DIR: Path = Path(__file__).resolve().parent
PROJECT_ROOT: Path = TOOLS_DIR.parent
DATA_DIR: Path = PROJECT_ROOT / "data"
BUILD_DIR: Path = PROJECT_ROOT / "build"

EXTRA_LOCALES_ENV_VAR: str = "SWORCERY_EXTRA_LOCALES"
DEFAULT_EXTRA_LOCALES_FILE: Path = DATA_DIR / "locales" / "_locales.json"


@dataclass(frozen=True)
class FontAsset:
    """Maps a source font file in `data/fonts/` to its archive path per platform.

    Attributes:
        source: Relative path inside `data/fonts/` (e.g. `"latin/conduit_itc_4x.fnt"`).
        desktop_target: Destination path inside `sworcery.dat` (e.g. `"fonts/conduit_itc_ipad.fnt"`),
            or `None` if this file is not used on desktop builds (such as `_2x` assets).
        mobile_target: Destination path inside the iOS `.app` bundle (e.g. `"fonts/conduit_itc_4x.fnt"`),
            or `None` if this file is not used on mobile builds.
    """

    source: str
    desktop_target: Optional[str] = None
    mobile_target: Optional[str] = None

    def target_for(self, platform: Platform) -> Optional[str]:
        if platform == "desktop":
            return self.desktop_target
        if platform == "mobile":
            return self.mobile_target
        raise ValidationError(f"Unsupported platform: {platform!r}")


def font_family(
    folder: str,
    stem: str,
    *,
    include_textures: bool = False,
) -> tuple[FontAsset, ...]:
    """Expands a Sworcery bitmap font family across standard 1x / 2x / 4x (ipad) DPI scales.

    Sworcery uses three scales in `data/fonts/<folder>/`:
      - `<stem>.fnt`       -> `fonts/<stem>.fnt` on both desktop and mobile
      - `<stem>_2x.fnt`    -> `fonts/<stem>_2x.fnt` on mobile only
      - `<stem>_4x.fnt`    -> `fonts/<stem>_ipad.fnt` on desktop, `fonts/<stem>_4x.fnt` on mobile

    When `include_textures=True`, the corresponding `*_0.png` glyph atlas sheets are also included.
    """
    scales = (
        ("", "", True),
        ("_2x", "_2x", False),
        ("_4x", "_ipad", True),
    )
    assets: list[FontAsset] = []
    for src_suffix, desk_suffix, used_on_desktop in scales:
        fnt_name = f"{stem}{src_suffix}.fnt"
        desk_fnt = f"fonts/{stem}{desk_suffix}.fnt" if used_on_desktop else None
        mob_fnt = f"fonts/{fnt_name}"
        assets.append(
            FontAsset(
                source=f"{folder}/{fnt_name}",
                desktop_target=desk_fnt,
                mobile_target=mob_fnt,
            )
        )
        if include_textures:
            png_name = f"{stem}{src_suffix}_0.png"
            desk_png = f"fonts/{stem}{desk_suffix}_0.png" if used_on_desktop else None
            mob_png = f"fonts/{png_name}"
            assets.append(
                FontAsset(
                    source=f"{folder}/{png_name}",
                    desktop_target=desk_png,
                    mobile_target=mob_png,
                )
            )
    return tuple(assets)


# Canonical vanilla font asset matrix across desktop and mobile platforms, used to overlay
# locale fonts atop optional locally unpacked `data/fonts/_original/` files during validation.
VANILLA_FONT_ASSETS: tuple[FontAsset, ...] = tuple(
    asset
    for stem in ("conduit_itc", "arial_narrow", "arial_narrow_bold", "arial_narrow_tiny")
    for asset in font_family("original", stem, include_textures=True)
)

ALL_MOBILE_FONT_FILES: tuple[str, ...] = tuple(
    asset.mobile_target.removeprefix("fonts/")
    for asset in VANILLA_FONT_ASSETS
    if asset.mobile_target is not None
)


# Reusable font presets
LATIN_FONTS: tuple[FontAsset, ...] = font_family(
    "latin",
    "conduit_itc",
    include_textures=False,
)

CYRILLIC_FONTS: tuple[FontAsset, ...] = (
    *font_family("cyrillic", "conduit_itc", include_textures=True),
    *font_family("cyrillic", "arial_narrow", include_textures=True),
    *font_family("cyrillic", "arial_narrow_bold", include_textures=True),
    *font_family("cyrillic", "arial_narrow_tiny", include_textures=True),
)

FONT_PRESETS: dict[str, tuple[FontAsset, ...]] = {
    "latin": LATIN_FONTS,
    "cyrillic": CYRILLIC_FONTS,
    "none": (),
}


@dataclass(frozen=True)
class LocaleSpec:
    """Declarative specification for a supported target localization."""

    code: str
    directory: str
    display_name: str
    native_name: Optional[str] = None
    fonts: tuple[FontAsset, ...] = ()
    tsv_files: tuple[str, ...] = ("dialog.tsv", "strings.tsv")
    strict_reference: bool = True

    @property
    def effective_native_name(self) -> str:
        return self.native_name or self.display_name


# Official repository-tracked locales (automatically built & released per-language in CI)
SUPPORTED_LOCALES: dict[str, LocaleSpec] = {
    "es": LocaleSpec(
        code="es",
        directory="spanish",
        display_name="Spanish",
        native_name="Español",
        fonts=LATIN_FONTS,
    ),
    "pt": LocaleSpec(
        code="pt",
        directory="portuguese",
        display_name="Portuguese",
        native_name="Português",
        fonts=LATIN_FONTS,
    ),
}

DEFAULT_LOCALE: str = "es"


def _parse_extra_locale_entry(raw_code: str, entry: Any) -> LocaleSpec:
    code = raw_code.strip().lower()
    if not code or not isinstance(entry, dict):
        raise ValidationError(
            f"Invalid entry for locale {raw_code!r} in {EXTRA_LOCALES_ENV_VAR}: expected a JSON object."
        )

    directory = entry.get("directory")
    if not isinstance(directory, str) or not directory.strip():
        raise ValidationError(
            f"Locale {code!r} in {EXTRA_LOCALES_ENV_VAR} must define a non-empty 'directory' string."
        )

    display_name = entry.get("display_name") or code.upper()
    if not isinstance(display_name, str):
        raise ValidationError(
            f"Locale {code!r} in {EXTRA_LOCALES_ENV_VAR}: 'display_name' must be a string."
        )

    raw_native_name = entry.get("native_name")
    if raw_native_name is not None and not isinstance(raw_native_name, str):
        raise ValidationError(
            f"Locale {code!r} in {EXTRA_LOCALES_ENV_VAR}: 'native_name' must be a string."
        )

    fonts: list[FontAsset] = []
    preset_name = entry.get("font_preset", "none")
    if preset_name is not None:
        if not isinstance(preset_name, str) or preset_name not in FONT_PRESETS:
            valid_presets = ", ".join(sorted(FONT_PRESETS))
            raise ValidationError(
                f"Locale {code!r} in {EXTRA_LOCALES_ENV_VAR}: unknown font_preset {preset_name!r} "
                f"(valid presets: {valid_presets})."
            )
        fonts.extend(FONT_PRESETS[preset_name])

    for fam in entry.get("font_families", ()):
        if not isinstance(fam, dict) or "folder" not in fam or "stem" not in fam:
            raise ValidationError(
                f"Locale {code!r} in {EXTRA_LOCALES_ENV_VAR}: each 'font_families' item requires "
                "'folder' and 'stem'."
            )
        fonts.extend(
            font_family(
                str(fam["folder"]),
                str(fam["stem"]),
                include_textures=bool(fam.get("include_textures", False)),
            )
        )

    for raw_font in entry.get("fonts", ()):
        if not isinstance(raw_font, dict) or "source" not in raw_font:
            raise ValidationError(
                f"Locale {code!r} in {EXTRA_LOCALES_ENV_VAR}: each 'fonts' item requires 'source'."
            )
        fonts.append(
            FontAsset(
                source=str(raw_font["source"]),
                desktop_target=(
                    str(raw_font["desktop_target"])
                    if raw_font.get("desktop_target") is not None
                    else None
                ),
                mobile_target=(
                    str(raw_font["mobile_target"])
                    if raw_font.get("mobile_target") is not None
                    else None
                ),
            )
        )

    raw_tsvs = entry.get("tsv_files", ("dialog.tsv", "strings.tsv"))
    if not isinstance(raw_tsvs, (list, tuple)) or not all(isinstance(t, str) for t in raw_tsvs):
        raise ValidationError(
            f"Locale {code!r} in {EXTRA_LOCALES_ENV_VAR}: 'tsv_files' must be a list of strings."
        )

    strict_reference = bool(entry.get("strict_reference", True))

    return LocaleSpec(
        code=code,
        directory=directory.strip(),
        display_name=display_name.strip(),
        native_name=raw_native_name.strip() if isinstance(raw_native_name, str) and raw_native_name.strip() else None,
        fonts=tuple(fonts),
        tsv_files=tuple(raw_tsvs),
        strict_reference=strict_reference,
    )


def load_extra_locales(
    raw_spec: Optional[str] = None,
    *,
    default_file: Optional[Path] = None,
) -> dict[str, LocaleSpec]:
    """Loads extra local/private locale definitions from `SWORCERY_EXTRA_LOCALES` or `_locales.json`.

    Resolution order:
      1. Explicit `raw_spec` argument or non-empty `SWORCERY_EXTRA_LOCALES` environment variable:
         either an inline JSON object string (`'{"xx": {"directory": "_custom", ...}}'`) or a path
         to a UTF-8 JSON file (resolved relative to CWD or `PROJECT_ROOT`).
      2. If unset, automatically loads `default_file` (defaults to `DEFAULT_EXTRA_LOCALES_FILE`,
         i.e. `data/locales/_locales.json`) when that file exists and is non-empty.
    """
    value = (os.getenv(EXTRA_LOCALES_ENV_VAR, "") if raw_spec is None else raw_spec).strip()
    resolved_default = DEFAULT_EXTRA_LOCALES_FILE if default_file is None else default_file
    source_label = EXTRA_LOCALES_ENV_VAR

    if value:
        if value.startswith("{"):
            json_text = value
        else:
            candidate = Path(value)
            if not candidate.is_file():
                repo_relative = PROJECT_ROOT / value
                if repo_relative.is_file():
                    candidate = repo_relative
                else:
                    raise ValidationError(
                        f"{EXTRA_LOCALES_ENV_VAR} file not found: {value}"
                    )
            try:
                json_text = candidate.read_text(encoding="utf-8")
            except OSError as exc:
                raise ValidationError(
                    f"Failed to read {EXTRA_LOCALES_ENV_VAR} file '{candidate}': {exc}"
                ) from exc
    elif raw_spec is None and resolved_default.is_file():
        source_label = str(resolved_default)
        try:
            json_text = resolved_default.read_text(encoding="utf-8").strip()
        except OSError as exc:
            raise ValidationError(
                f"Failed to read local locales file '{resolved_default}': {exc}"
            ) from exc
        if not json_text:
            return {}
    else:
        return {}

    try:
        payload = json.loads(json_text)
    except json.JSONDecodeError as exc:
        raise ValidationError(
            f"Invalid JSON in {source_label}: {exc}"
        ) from exc

    if not isinstance(payload, dict):
        raise ValidationError(
            f"{source_label} must be a JSON object mapping locale codes to definitions."
        )

    return {
        spec.code: spec
        for raw_code, entry in payload.items()
        if not str(raw_code).startswith(("_", "$"))
        for spec in (_parse_extra_locale_entry(str(raw_code), entry),)
    }


def get_supported_locales() -> dict[str, LocaleSpec]:
    """Returns official `SUPPORTED_LOCALES` merged with any extra locales."""
    extra = load_extra_locales()
    if not extra:
        return dict(SUPPORTED_LOCALES)
    return {**SUPPORTED_LOCALES, **extra}


def get_locale(code: str) -> LocaleSpec:
    """Returns the `LocaleSpec` for `code` (official, `_locales.json`, or `SWORCERY_EXTRA_LOCALES`)."""
    all_locales = get_supported_locales()
    spec = all_locales.get(code.strip().lower())
    if spec is None:
        valid = ", ".join(sorted(all_locales))
        raise ValidationError(
            f"Unsupported locale {code!r}. Available locales: {valid} "
            f"(define local locales in data/locales/_locales.json or via {EXTRA_LOCALES_ENV_VAR})."
        )
    return spec
