"""Release asset packaging and SHA-256 checksum generation for GitHub Releases."""

from __future__ import annotations

import hashlib
import logging
import platform
import re
import shutil
import stat
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import Any, Literal, Optional

from .desktop import package_manual_zip
from .exceptions import SworceryToolError, ValidationError
from .locales import BUILD_DIR, PROJECT_ROOT, SUPPORTED_LOCALES, LocaleSpec, get_locale

logger = logging.getLogger(__name__)

TargetOS = Literal["windows", "linux", "macos"]


def detect_target_os() -> TargetOS:
    if sys.platform == "win32":
        return "windows"
    if sys.platform == "darwin":
        return "macos"
    return "linux"


def normalize_arch(raw_arch: Optional[str] = None) -> str:
    machine = (raw_arch or platform.machine()).lower()
    if machine in ("amd64", "x86_64"):
        return "x64"
    if machine in ("aarch64", "arm64"):
        return "arm64"
    return machine or "x64"


def version_from_release_tag(locale_code: str, tag: Optional[str] = None) -> str:
    """Strips an optional `<locale>-` prefix from `tag` (e.g. `es-v1.0.0` -> `v1.0.0`)."""
    clean_tag = (tag or "").strip()
    if not clean_tag:
        return ""
    prefix = f"{locale_code.strip().lower()}-"
    if clean_tag.lower().startswith(prefix):
        stripped = clean_tag[len(prefix) :].strip()
        if stripped:
            return stripped
    return clean_tag


def locale_release_tag(locale_code: str, tag: str) -> str:
    """Builds a unique per-locale Git release tag, e.g. `es-v1.0.0` or `pt-v1.0.0`."""
    code = locale_code.strip().lower()
    version_part = version_from_release_tag(code, tag)
    if not code or not version_part:
        raise ValidationError("Both locale_code and a non-empty release tag are required.")
    return f"{code}-{version_part}"


def locale_release_title(locale: LocaleSpec, tag: str) -> str:
    """Builds a localized GitHub Release title, e.g. `Sworcery — Español (v1.0.0)`."""
    version_part = version_from_release_tag(locale.code, tag)
    if not version_part:
        raise ValidationError("A non-empty release tag is required to format a release title.")
    return f"Sworcery — {locale.effective_native_name} ({version_part})"


def resolve_release_locales(raw_locales: Optional[str] = None) -> list[LocaleSpec]:
    """Resolves a CI `locales` filter (`''`, `'all'`, or `'es,pt'`) into ordered `LocaleSpec`s.

    Defaults to all official `SUPPORTED_LOCALES` when empty or `'all'`, so registering a new
    language in `tools/locales.py` automatically adds it to CI builds and per-locale releases.
    """
    cleaned = (raw_locales or "").strip()
    if not cleaned or cleaned.lower() in ("all", "*"):
        return list(SUPPORTED_LOCALES.values())

    tokens = [tok.strip().lower() for tok in re.split(r"[\s,]+", cleaned) if tok.strip()]
    if not tokens:
        return list(SUPPORTED_LOCALES.values())

    resolved: list[LocaleSpec] = []
    seen: set[str] = set()
    for code in tokens:
        spec = get_locale(code)
        if spec.code not in seen:
            seen.add(spec.code)
            resolved.append(spec)
    return resolved


def build_release_matrix(
    raw_locales: Optional[str] = None,
    raw_tag: Optional[str] = None,
) -> dict[str, Any]:
    """Generates dynamic GitHub Actions matrix metadata for per-locale builds and releases."""
    specs = resolve_release_locales(raw_locales)
    clean_tag = (raw_tag or "").strip()

    include: list[dict[str, str]] = []
    for spec in specs:
        ver_tag = version_from_release_tag(spec.code, clean_tag) if clean_tag else ""
        rel_tag = locale_release_tag(spec.code, clean_tag) if clean_tag else ""
        rel_name = locale_release_title(spec, clean_tag) if clean_tag else ""
        include.append(
            {
                "locale": spec.code,
                "display_name": spec.display_name,
                "native_name": spec.effective_native_name,
                "version_tag": ver_tag,
                "release_tag": rel_tag,
                "release_name": rel_name,
            }
        )

    return {
        "locales": [spec.code for spec in specs],
        "include": include,
    }


def release_base_name(locale_code: str, tag: Optional[str] = None) -> str:
    """Builds standardized ASCII release prefix, e.g. `Sworcery-ES-v1.0.0` or `Sworcery-ES`."""
    locale_upper = locale_code.upper()
    clean_tag = version_from_release_tag(locale_code, tag)
    if clean_tag:
        return f"Sworcery-{locale_upper}-{clean_tag}"
    return f"Sworcery-{locale_upper}"


def _zip_mac_app(app_bundle: Path, dest_zip: Path) -> None:
    """Zips a macOS `.app` bundle preserving symlinks & metadata via `ditto` (with zipfile fallback)."""
    ditto = shutil.which("ditto")
    if sys.platform == "darwin" and ditto:
        result = subprocess.run(
            [ditto, "-c", "-k", "--sequesterRsrc", "--keepParent", str(app_bundle), str(dest_zip)],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            stderr = (result.stderr or result.stdout or "").strip()
            raise SworceryToolError(f"ditto failed packaging {app_bundle}: {stderr}")
        return

    with zipfile.ZipFile(dest_zip, "w", zipfile.ZIP_DEFLATED) as zf:
        for item in sorted(app_bundle.rglob("*")):
            if item.is_file():
                arcname = Path(app_bundle.name) / item.relative_to(app_bundle)
                zf.write(item, arcname.as_posix())


def package_release_assets(
    locale_code: str,
    output_dir: Path,
    *,
    tag: Optional[str] = None,
    target_os: Optional[TargetOS] = None,
    arch: Optional[str] = None,
    patcher_dir: Path = PROJECT_ROOT / "patcher",
    build_dir: Path = BUILD_DIR,
    include_manual: Optional[bool] = None,
) -> list[Path]:
    """Collects and renames Tauri build outputs into standardized release assets in `output_dir`.

    - Windows: packages `target/release/sworcery-patcher.exe` as `Sworcery-<LOCALE>.exe` inside
      `<base>-Windows-<arch>.zip`.
    - Linux: copies `*.AppImage` to `<base>-Linux-x86_64.AppImage` (executable).
    - macOS: packages `bundle/macos/*.app` into `<base>-macOS-<arch>.zip` (via `ditto` on macOS)
      and copies any `*.dmg` to `<base>-macOS-<arch>.dmg`.
    - Optional (`include_manual=True`): packages `<base>-Manual.zip` if a local `build/desktop`
      output exists (disabled by default so public releases never redistribute `sworcery.dat`).
    """
    locale = get_locale(locale_code)
    resolved_os: TargetOS = target_os or detect_target_os()
    resolved_arch = normalize_arch(arch)
    base_name = release_base_name(locale.code, tag)
    locale_upper = locale.code.upper()

    dest_dir = output_dir.resolve()
    dest_dir.mkdir(parents=True, exist_ok=True)

    target_root = patcher_dir / "src-tauri" / "target"
    if resolved_os == "macos" and resolved_arch == "universal":
        release_dir = target_root / "universal-apple-darwin" / "release"
    else:
        release_dir = target_root / "release"
    bundle_dir = release_dir / "bundle"
    created: list[Path] = []

    if resolved_os == "windows":
        exe_path = release_dir / "sworcery-patcher.exe"
        if not exe_path.is_file():
            raise ValidationError(f"Windows executable not found: {exe_path}")
        win_zip = dest_dir / f"{base_name}-Windows-{resolved_arch}.zip"
        with zipfile.ZipFile(win_zip, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.write(exe_path, f"Sworcery-{locale_upper}.exe")
        created.append(win_zip)

    elif resolved_os == "linux":
        appimages = sorted(bundle_dir.rglob("*.AppImage")) if bundle_dir.is_dir() else []
        if not appimages:
            raise ValidationError(f"No .AppImage artifact found under {bundle_dir}")
        linux_arch = "x86_64" if resolved_arch == "x64" else resolved_arch
        dest_appimage = dest_dir / f"{base_name}-Linux-{linux_arch}.AppImage"
        shutil.copy2(appimages[0], dest_appimage)
        mode = dest_appimage.stat().st_mode
        dest_appimage.chmod(mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        created.append(dest_appimage)

    elif resolved_os == "macos":
        mac_arch = "x86_64" if resolved_arch == "x64" else resolved_arch
        macos_bundle_dir = bundle_dir / "macos"
        apps = (
            sorted(p for p in macos_bundle_dir.glob("*.app") if p.is_dir())
            if macos_bundle_dir.is_dir()
            else []
        )
        if not apps:
            raise ValidationError(f"No .app bundle found under {macos_bundle_dir}")
        mac_zip = dest_dir / f"{base_name}-macOS-{mac_arch}.zip"
        _zip_mac_app(apps[0], mac_zip)
        created.append(mac_zip)

        dmgs = sorted(bundle_dir.rglob("*.dmg")) if bundle_dir.is_dir() else []
        if dmgs:
            dest_dmg = dest_dir / f"{base_name}-macOS-{mac_arch}.dmg"
            shutil.copy2(dmgs[0], dest_dmg)
            created.append(dest_dmg)
    else:
        raise ValidationError(f"Unsupported target OS: {resolved_os!r}")

    should_build_manual = bool(include_manual)
    if should_build_manual:
        dat_dir = build_dir / "desktop" / locale.code
        manual_zip = package_manual_zip(
            dat_dir / "sworcery.dat",
            dat_dir / "sworcery.dat.cat",
            dest_dir / f"{base_name}-Manual.zip",
            locale.code,
        )
        created.append(manual_zip)

    for asset in created:
        logger.info("Prepared release asset: %s (%d bytes)", asset.name, asset.stat().st_size)

    return created


def generate_checksums(
    directory: Path,
    *,
    output_name: str = "SHA256SUMS.txt",
) -> Path:
    """Computes sorted SHA-256 checksums for all files in `directory` and writes `SHA256SUMS.txt`."""
    resolved_dir = directory.resolve()
    if not resolved_dir.is_dir():
        raise ValidationError(f"Checksums directory not found: {directory}")

    files = sorted(
        p for p in resolved_dir.iterdir() if p.is_file() and p.name != output_name
    )
    if not files:
        raise ValidationError(f"No release artifacts found in {directory}")

    lines: list[str] = []
    for file_path in files:
        digest = hashlib.sha256()
        with file_path.open("rb") as fp:
            for chunk in iter(lambda: fp.read(1024 * 1024), b""):
                digest.update(chunk)
        lines.append(f"{digest.hexdigest()}  {file_path.name}")

    checksum_file = resolved_dir / output_name
    checksum_file.write_bytes(("\n".join(lines) + "\n").encode("utf-8"))
    logger.info("Generated %s for %d file(s)", checksum_file, len(lines))
    for line in lines:
        logger.info("  %s", line)

    return checksum_file
