"""Centralized repository paths, supported locales, and per-locale font specifications.

To add a new language:
1. Place its `dialog.tsv` and `strings.tsv` files in `data/locales/<directory>/`.
2. Place any custom font `.fnt` / `_0.png` files in `data/fonts/<font_folder>/`.
3. Register a new `LocaleSpec` entry in `SUPPORTED_LOCALES` below, specifying the
   exact font files via `font_family(...)` helpers and/or explicit `FontAsset(...)` entries.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Optional

from .exceptions import ValidationError

Platform = Literal["desktop", "mobile"]

TOOLS_DIR: Path = Path(__file__).resolve().parent
PROJECT_ROOT: Path = TOOLS_DIR.parent
DATA_DIR: Path = PROJECT_ROOT / "data"
BUILD_DIR: Path = PROJECT_ROOT / "build"


@dataclass(frozen=True)
class FontAsset:
    """Maps a source font file in `data/fonts/` to its archive path per platform.

    Attributes:
        source: Relative path inside `data/fonts/` (e.g. `"patched/conduit_itc_4x.fnt"`).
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


# Canonical list of all mobile font filenames in the game bundle, used by `ios-scp`
# to restore vanilla font files on a live device if unpacked locally under `data/fonts/original/`.
ALL_MOBILE_FONT_FILES: tuple[str, ...] = tuple(
    asset.mobile_target.removeprefix("fonts/")
    for stem in ("conduit_itc", "arial_narrow", "arial_narrow_bold", "arial_narrow_tiny")
    for asset in font_family("original", stem, include_textures=True)
    if asset.mobile_target is not None
)


# Reusable font presets
LATIN_PATCHED_FONTS: tuple[FontAsset, ...] = font_family(
    "patched",
    "conduit_itc",
    include_textures=False,
)

CYRILLIC_FONTS: tuple[FontAsset, ...] = (
    *font_family("cyrillic", "conduit_itc", include_textures=True),
    *font_family("cyrillic", "arial_narrow", include_textures=True),
    *font_family("cyrillic", "arial_narrow_bold", include_textures=True),
    *font_family("cyrillic", "arial_narrow_tiny", include_textures=True),
)


@dataclass(frozen=True)
class LocaleSpec:
    """Declarative specification for a supported target localization."""

    code: str
    directory: str
    display_name: str
    fonts: tuple[FontAsset, ...] = ()
    tsv_files: tuple[str, ...] = ("dialog.tsv", "strings.tsv")
    strict_reference: bool = True


SUPPORTED_LOCALES: dict[str, LocaleSpec] = {
    "es": LocaleSpec(
        code="es",
        directory="spanish",
        display_name="Spanish",
        fonts=LATIN_PATCHED_FONTS,
    ),
    "pt": LocaleSpec(
        code="pt",
        directory="portuguese",
        display_name="Portuguese",
        fonts=LATIN_PATCHED_FONTS,
    ),
    "ru": LocaleSpec(
        code="ru",
        directory="russian",
        display_name="Russian",
        fonts=CYRILLIC_FONTS,
        strict_reference=False,
    ),
}

DEFAULT_LOCALE: str = "es"


def get_locale(code: str) -> LocaleSpec:
    """Returns the `LocaleSpec` for `code` or raises `ValidationError`."""
    spec = SUPPORTED_LOCALES.get(code)
    if spec is None:
        valid = ", ".join(sorted(SUPPORTED_LOCALES))
        raise ValidationError(f"Unsupported locale {code!r}. Supported locales: {valid}")
    return spec
