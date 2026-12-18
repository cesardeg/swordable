"""Desktop (`sworcery.dat` + `sworcery.dat.cat`) localization build pipeline."""

from __future__ import annotations

import logging
import shutil
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .archive import SevenZipArchive
from .assets import stage_localization_assets
from .catalog import set_zip_locale_comment, write_catalog
from .exceptions import ValidationError
from .locales import BUILD_DIR, DATA_DIR, get_locale

logger = logging.getLogger(__name__)

MANUAL_README_CONTENT: dict[str, tuple[str, str]] = {
    "es": (
        "LEEME.txt",
        """================================================================
Superbrothers: Sword & Sworcery EP — Traducción al español
Instalación manual (Windows / macOS / Linux)
================================================================

1. ABRE LA CARPETA DEL JUEGO
   - Steam: haz clic derecho en el juego en tu biblioteca ->
     Administrar -> Ver archivos locales.
   - Epic Games: en tu biblioteca, pulsa "..." junto al juego ->
     Administrar -> ícono de carpeta en Instalación.
   - Otras tiendas (Humble / Heroic / Mac App Store): abre la
     carpeta donde instalaste el juego.

2. BUSCA DÓNDE ESTÁ EL ARCHIVO ORIGINAL "sworcery.dat"
   - Windows y Linux (incluido Steam Deck):
     Abre la carpeta "res" (si tu versión antigua no tiene
     carpeta "res", el archivo está directo en la raíz).
   - macOS:
     Haz clic derecho sobre el icono de la app del juego
     ("swordandsworcery_pc.app" o "Superbrothers Sword &
     Sworcery EP.app") -> "Mostrar contenido del paquete" ->
     abre "Contents/Resources/Game" (en versiones antiguas puede
     estar en "Contents/Resources" o "Contents/Resources/res").

3. INSTALA LA TRADUCCIÓN
   - (Opcional) Guarda en otro lugar una copia de los archivos
     originales "sworcery.dat" y "sworcery.dat.cat".
   - Copia los archivos "sworcery.dat" y "sworcery.dat.cat" de
     este .zip dentro de esa carpeta y elige Reemplazar.

4. ¡A JUGAR!
   Abre el juego (o reinícialo si estaba abierto) para jugarlo
   en español.

----------------------------------------------------------------
¿Cómo volver al idioma original?
Restaura tu copia de seguridad o usa la opción "Verificar
integridad de los archivos" en Steam / "Verificar" en Epic Games.
----------------------------------------------------------------
""",
    ),
    "pt": (
        "LEIA-ME.txt",
        """================================================================
Superbrothers: Sword & Sworcery EP — Tradução em português
Instalação manual (Windows / macOS / Linux)
================================================================

1. ABRA A PASTA DO JOGO
   - Steam: clique com o botão direito no jogo na biblioteca ->
     Gerenciar -> Explorar arquivos locais.
   - Epic Games: na biblioteca, clique em "..." no jogo ->
     Gerenciar -> ícone de pasta em Instalação.
   - Outras lojas (Humble / Heroic / Mac App Store): abra a
     pasta onde o jogo está instalado.

2. ENCONTRE O ARQUIVO ORIGINAL "sworcery.dat"
   - Windows e Linux (incluindo Steam Deck):
     Abra a pasta "res" (se a sua versão antiga não tiver a
     pasta "res", o arquivo fica direto na raiz).
   - macOS:
     Clique com o botão direito no app do jogo
     ("swordandsworcery_pc.app" ou "Superbrothers Sword &
     Sworcery EP.app") -> "Mostrar Conteúdo do Pacote" ->
     abra "Contents/Resources/Game" (em versões antigas pode
     estar em "Contents/Resources" ou "Contents/Resources/res").

3. INSTALE A TRADUÇÃO
   - (Opcional) Guarde em outro lugar uma cópia dos arquivos
     originais "sworcery.dat" e "sworcery.dat.cat".
   - Copie os arquivos "sworcery.dat" e "sworcery.dat.cat" deste
     .zip para essa pasta e escolha Substituir.

4. HORA DE JOGAR!
   Abra o jogo (ou reinicie-o se estiver aberto) para jogar em
   português.

----------------------------------------------------------------
Como voltar ao idioma original?
Restaure sua cópia de segurança ou use "Verificar integridade
dos arquivos" no Steam / "Verificar" na Epic Games.
----------------------------------------------------------------
""",
    ),
}

DEFAULT_MANUAL_README: tuple[str, str] = (
    "README.txt",
    """================================================================
Superbrothers: Sword & Sworcery EP — Manual Localization Pack
Windows / macOS / Linux
================================================================

1. OPEN YOUR GAME FOLDER
   - Steam: right-click the game -> Manage -> Browse local files.
   - Epic Games: click "..." next to the game -> Manage ->
     folder icon next to Installation.

2. LOCATE THE EXISTING "sworcery.dat"
   - Windows & Linux (including Steam Deck):
     Open the "res" folder (or the game root on legacy builds).
   - macOS:
     Right-click the game's ".app" bundle -> "Show Package
     Contents" -> open "Contents/Resources/Game" (or
     "Contents/Resources" / "Contents/Resources/res").

3. REPLACE THE FILES
   - (Optional) Back up the original "sworcery.dat" and
     "sworcery.dat.cat" first.
   - Copy "sworcery.dat" and "sworcery.dat.cat" from this zip
     into that folder and overwrite the existing files.

4. LAUNCH THE GAME
   Start (or restart) the game to play with the translation.
""",
)


@dataclass(frozen=True)
class DesktopBuildResult:
    """Output paths and metadata produced by `build_desktop`."""

    locale_code: str
    dat_path: Path
    cat_path: Path
    updated_files: tuple[str, ...]
    manual_zip_path: Optional[Path] = None


@dataclass(frozen=True)
class PatchBundleResult:
    """Output paths and metadata produced by `build_patch_bundle`."""

    locale_code: str
    bundle_path: Path
    staged_files: tuple[str, ...]


def package_manual_zip(
    dat_path: Path,
    cat_path: Path,
    output_zip_path: Path,
    locale_code: str,
) -> Path:
    """Packages `sworcery.dat`, `sworcery.dat.cat`, and a localized instructions `.txt` into a zip."""
    if not dat_path.is_file():
        raise ValidationError(f"Cannot build manual zip: {dat_path} not found")
    if not cat_path.is_file():
        raise ValidationError(f"Cannot build manual zip: {cat_path} not found")

    readme_name, readme_text = MANUAL_README_CONTENT.get(locale_code, DEFAULT_MANUAL_README)
    resolved_zip = output_zip_path.resolve()
    resolved_zip.parent.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(resolved_zip, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.write(dat_path, "sworcery.dat")
        zf.write(cat_path, "sworcery.dat.cat")
        zf.writestr(readme_name, readme_text.lstrip("\n").encode("utf-8"))

    logger.info("Packaged manual installation zip: %s", resolved_zip)
    return resolved_zip


def build_desktop(
    source_dat_path: Path,
    locale_code: str = "es",
    *,
    password: Optional[str] = None,
    output_dir: Optional[Path] = None,
    copy_to: Optional[Path] = None,
    manual_zip: Optional[Path] = None,
    data_root: Path = DATA_DIR,
    seven_zip_binary: Optional[str] = None,
) -> DesktopBuildResult:
    """Builds localized `sworcery.dat` and `sworcery.dat.cat` atomically in a temporary workspace.

    Args:
        source_dat_path: Path to a clean original `sworcery.dat` file.
        locale_code: Supported locale code (e.g. `"es"`, `"pt"`, or via `SWORCERY_EXTRA_LOCALES`).
        password: Archive password (falls back to `SWORCERY_PASSWORD` env var).
        output_dir: Destination directory (defaults to `build/desktop/<locale_code>/`).
        copy_to: Optional secondary directory to copy the final `.dat` and `.cat` into
            (e.g. `patcher/src-tauri/assets`).
        manual_zip: Optional `.zip` output path bundling `.dat`, `.cat`, and a localized guide `.txt`.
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
        set_zip_locale_comment(work_dat, locale.code)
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

    created_zip: Optional[Path] = None
    if manual_zip is not None:
        created_zip = package_manual_zip(final_dat, final_cat, manual_zip, locale.code)

    logger.info("Desktop build completed for '%s': %s", locale.code, dest_dir)
    return DesktopBuildResult(
        locale_code=locale.code,
        dat_path=final_dat,
        cat_path=final_cat,
        updated_files=tuple(rel_files),
        manual_zip_path=created_zip,
    )


def build_patch_bundle(
    locale_code: str = "es",
    *,
    password: Optional[str] = None,
    output_dir: Optional[Path] = None,
    copy_to: Optional[Path] = None,
    patch_version: Optional[str] = None,
    data_root: Path = DATA_DIR,
    seven_zip_binary: Optional[str] = None,
) -> PatchBundleResult:
    """Builds a standalone pre-encrypted `sworcery.patch.zip` containing only localized entries.

    Unlike `build_desktop`, this does not require or redistribute `sworcery.dat`: it encrypts only
    the staged translation TSVs and font descriptors with `ZipCrypto` so the Rust patcher can
    splice them directly into a user's installed `sworcery.dat` without embedding `SWORCERY_PASSWORD`
    or original game assets.
    """
    locale = get_locale(locale_code)
    archive = SevenZipArchive(binary=seven_zip_binary)
    dest_dir = (
        output_dir.resolve()
        if output_dir is not None
        else (BUILD_DIR / "patch-bundle" / locale.code).resolve()
    )

    logger.info(
        "Building pre-encrypted patch bundle for '%s' (%s)...",
        locale.code,
        locale.display_name,
    )

    with tempfile.TemporaryDirectory(prefix=f"sworcery-bundle-{locale.code}-") as tmp:
        work_dir = Path(tmp)
        staging_dir = work_dir / "staging"
        staging_dir.mkdir(parents=True, exist_ok=True)

        rel_files = stage_localization_assets(
            staging_dir,
            locale,
            "desktop",
            data_root=data_root,
        )

        work_bundle = work_dir / "sworcery.patch.zip"
        archive.create_from_directory(staging_dir, work_bundle, password=password)
        set_zip_locale_comment(work_bundle, locale.code, version=patch_version)

        dest_dir.mkdir(parents=True, exist_ok=True)
        final_bundle = dest_dir / "sworcery.patch.zip"
        shutil.copy2(work_bundle, final_bundle)

    if copy_to is not None:
        target_copy = copy_to.resolve()
        target_copy.mkdir(parents=True, exist_ok=True)
        for legacy_name in ("sworcery.dat", "sworcery.dat.cat"):
            legacy_file = target_copy / legacy_name
            if legacy_file.is_file():
                legacy_file.unlink()
        shutil.copy2(final_bundle, target_copy / "sworcery.patch.zip")
        logger.info("Copied sworcery.patch.zip to %s", target_copy)

    logger.info(
        "Patch bundle completed for '%s': %s (%d bytes)",
        locale.code,
        final_bundle,
        final_bundle.stat().st_size,
    )
    return PatchBundleResult(
        locale_code=locale.code,
        bundle_path=final_bundle,
        staged_files=tuple(rel_files),
    )
