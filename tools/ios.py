"""iOS / iPadOS `.ipa` localization and `Info.plist` orientation-lock pipeline."""

from __future__ import annotations

import logging
import plistlib
import shutil
import tempfile
import zipfile
from pathlib import Path
from typing import Optional

from .assets import stage_localization_assets
from .exceptions import ArchiveError, ValidationError
from .locales import BUILD_DIR, DATA_DIR, LocaleSpec, get_locale

logger = logging.getLogger(__name__)


def patch_info_plist(plist_path: Path) -> None:
    """Enforces portrait orientation and full-screen mode on iPadOS in `Info.plist`."""
    if not plist_path.is_file():
        raise ValidationError(f"Info.plist not found: {plist_path}")

    with plist_path.open("rb") as fp:
        plist = plistlib.load(fp)

    plist["UISupportedInterfaceOrientations"] = ["UIInterfaceOrientationPortrait"]
    plist["UISupportedInterfaceOrientations~ipad"] = ["UIInterfaceOrientationPortrait"]
    plist["UIRequiresFullScreen"] = True
    plist.pop("UISupportedDevices", None)

    with plist_path.open("wb") as fp:
        plistlib.dump(plist, fp)

    logger.info("Patched Info.plist orientation settings at %s", plist_path)


def _collect_ipa_files(ipa_input: Path) -> list[Path]:
    if ipa_input.is_file():
        if ipa_input.suffix.lower() != ".ipa":
            raise ValidationError(f"Expected an .ipa file, got: {ipa_input}")
        return [ipa_input]

    if ipa_input.is_dir():
        found = sorted(p for p in ipa_input.rglob("*.ipa") if p.is_file())
        if not found:
            raise ValidationError(f"No .ipa files found in directory: {ipa_input}")
        return found

    raise ValidationError(f"IPA path does not exist: {ipa_input}")


def _patch_single_ipa(
    ipa_path: Path,
    locale: LocaleSpec,
    dest_dir: Path,
    *,
    data_root: Path,
) -> Path:
    with tempfile.TemporaryDirectory(prefix=f"sworcery-ios-{locale.code}-") as tmp:
        work_dir = Path(tmp)
        try:
            with zipfile.ZipFile(ipa_path, "r") as zf:
                zf.extractall(work_dir)
        except zipfile.BadZipFile as exc:
            raise ArchiveError(f"Invalid .ipa archive '{ipa_path}': {exc}") from exc

        payload_dir = work_dir / "Payload"
        app_dirs = (
            sorted(p for p in payload_dir.iterdir() if p.is_dir() and p.suffix == ".app")
            if payload_dir.is_dir()
            else []
        )
        if not app_dirs:
            raise ArchiveError(f"No Payload/*.app bundle found inside '{ipa_path}'.")

        app_dir = app_dirs[0]
        stage_localization_assets(app_dir, locale, "mobile", data_root=data_root)
        patch_info_plist(app_dir / "Info.plist")

        dest_dir.mkdir(parents=True, exist_ok=True)
        out_ipa = dest_dir / f"{ipa_path.stem}-{locale.code}.ipa"

        with zipfile.ZipFile(out_ipa, "w", zipfile.ZIP_DEFLATED) as new_ipa:
            for item in sorted(work_dir.rglob("*")):
                if item.is_file():
                    new_ipa.write(item, item.relative_to(work_dir).as_posix())

        logger.info("Built localized IPA: %s", out_ipa)
        return out_ipa


def build_ios(
    ipa_input: Path,
    locale_code: str = "es",
    *,
    output_dir: Optional[Path] = None,
    data_root: Path = DATA_DIR,
) -> list[Path]:
    """Patches a single `.ipa` file or all `.ipa` files inside a directory for `locale_code`."""
    locale = get_locale(locale_code)
    ipa_files = _collect_ipa_files(ipa_input)
    dest_dir = (
        output_dir.resolve()
        if output_dir is not None
        else (BUILD_DIR / "ios" / locale.code).resolve()
    )

    logger.info(
        "Starting iOS build for '%s' (%d IPA file(s))...",
        locale.code,
        len(ipa_files),
    )
    outputs = [
        _patch_single_ipa(ipa, locale, dest_dir, data_root=data_root) for ipa in ipa_files
    ]
    logger.info("iOS build completed for '%s': %s", locale.code, dest_dir)
    return outputs
