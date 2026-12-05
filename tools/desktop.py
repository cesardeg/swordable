"""Desktop (`sworcery.dat` + `sworcery.dat.cat`) localization build pipeline."""

from __future__ import annotations

import logging
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .archive import SevenZipArchive
from .assets import stage_localization_assets
from .catalog import write_catalog
from .exceptions import ValidationError
from .locales import BUILD_DIR, DATA_DIR, get_locale

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class DesktopBuildResult:
    """Output paths and metadata produced by `build_desktop`."""

    locale_code: str
    dat_path: Path
    cat_path: Path
    updated_files: tuple[str, ...]


def build_desktop(
    source_dat_path: Path,
    locale_code: str = "es",
    *,
    password: Optional[str] = None,
    output_dir: Optional[Path] = None,
    copy_to: Optional[Path] = None,
    data_root: Path = DATA_DIR,
    seven_zip_binary: Optional[str] = None,
) -> DesktopBuildResult:
    """Builds localized `sworcery.dat` and `sworcery.dat.cat` atomically in a temporary workspace.

    Args:
        source_dat_path: Path to a clean original `sworcery.dat` file.
        locale_code: Supported locale code (e.g. `"es"`, `"pt"`, `"ru"`).
        password: Archive password (falls back to `SWORCERY_PASSWORD` env var).
        output_dir: Destination directory (defaults to `build/desktop/<locale_code>/`).
        copy_to: Optional secondary directory to copy the final `.dat` and `.cat` into
            (e.g. `patcher/src-tauri/assets`).
        data_root: Root `data/` directory containing `locales/` and `fonts/`.
        seven_zip_binary: Optional explicit path to `7za`/`7z`.
    """
    if not source_dat_path.is_file():
        raise ValidationError(f"Source sworcery.dat file not found: {source_dat_path}")

    locale = get_locale(locale_code)
    archive = SevenZipArchive(binary=seven_zip_binary)
    dest_dir = (
        output_dir.resolve()
        if output_dir is not None
        else (BUILD_DIR / "desktop" / locale.code).resolve()
    )

    logger.info("Starting desktop build for '%s' (%s)...", locale.code, locale.display_name)

    with tempfile.TemporaryDirectory(prefix=f"sworcery-desktop-{locale.code}-") as tmp:
        work_dir = Path(tmp)
        staging_dir = work_dir / "staging"
        staging_dir.mkdir(parents=True, exist_ok=True)

        work_dat = work_dir / "sworcery.dat"
        shutil.copy2(source_dat_path, work_dat)

        rel_files = stage_localization_assets(
            staging_dir,
            locale,
            "desktop",
            data_root=data_root,
        )

        archive.update(work_dat, staging_dir, rel_files, password=password)
        work_cat = write_catalog(work_dat)

        # Publish atomically into clean destination directory (only .dat and .cat)
        dest_dir.mkdir(parents=True, exist_ok=True)
        for leftover in dest_dir.iterdir():
            if leftover.name not in ("sworcery.dat", "sworcery.dat.cat"):
                if leftover.is_dir():
                    shutil.rmtree(leftover)
                else:
                    leftover.unlink()

        final_dat = dest_dir / "sworcery.dat"
        final_cat = dest_dir / "sworcery.dat.cat"
        shutil.copy2(work_dat, final_dat)
        shutil.copy2(work_cat, final_cat)

    if copy_to is not None:
        target_copy = copy_to.resolve()
        target_copy.mkdir(parents=True, exist_ok=True)
        shutil.copy2(final_dat, target_copy / "sworcery.dat")
        shutil.copy2(final_cat, target_copy / "sworcery.dat.cat")
        logger.info("Copied localized .dat and .cat to %s", target_copy)

    logger.info("Desktop build completed for '%s': %s", locale.code, dest_dir)
    return DesktopBuildResult(
        locale_code=locale.code,
        dat_path=final_dat,
        cat_path=final_cat,
        updated_files=tuple(rel_files),
    )
