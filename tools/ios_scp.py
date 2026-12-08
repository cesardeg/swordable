"""Live SFTP deployment of localized assets to a jailbroken iOS device."""

from __future__ import annotations

import logging
import tempfile
from pathlib import Path

from .exceptions import MissingDependencyError, SworceryToolError, ValidationError
from .locales import ALL_MOBILE_FONT_FILES, DATA_DIR, LocaleSpec, get_locale
from .tsv_filter import copy_with_rules

logger = logging.getLogger(__name__)

IOS_APPS_ROOT = "/var/containers/Bundle/Application"
IOS_APP_NAME = "SwordAndSworcery-Uni.app"


def resolve_mobile_font_sources(
    locale: LocaleSpec,
    *,
    data_root: Path = DATA_DIR,
) -> dict[str, Path]:
    """Builds the complete `{target_filename: local_source_path}` map for live iOS deployment.

    If vanilla fonts have been unpacked locally into `data/fonts/original/`, includes them first
    so switching from a full-atlas locale back to a partial-font locale (like `es` or
    `pt`) restores untouched font sheets, then overlays the locale's configured `mobile` fonts.
    """
    fonts_root = data_root / "fonts"
    mapping: dict[str, Path] = {}

    orig_dir = (
        fonts_root / "_original"
        if (fonts_root / "_original").is_dir()
        else fonts_root / "original"
    )
    for fname in ALL_MOBILE_FONT_FILES:
        orig = orig_dir / fname
        if orig.is_file():
            mapping[fname] = orig

    for asset in locale.fonts:
        mob_target = asset.target_for("mobile")
        if mob_target is None:
            continue
        fname = Path(mob_target).name
        src = fonts_root / asset.source
        if not src.is_file():
            raise ValidationError(
                f"Font file declared for locale '{locale.code}' not found: {src}"
            )
        mapping[fname] = src

    return mapping


def deploy_ios_sftp(
    host: str,
    locale_code: str = "es",
    *,
    port: int = 22,
    username: str = "root",
    password: str = "alpine",
    data_root: Path = DATA_DIR,
) -> None:
    """Uploads localized TSVs and fonts to a jailbroken iOS device over SSH/SFTP."""
    try:
        import paramiko  # type: ignore
    except ImportError as exc:
        raise MissingDependencyError(
            "Optional dependency 'paramiko' is required for 'ios-scp'. "
            "Install it with: pip install paramiko"
        ) from exc

    locale = get_locale(locale_code)
    locale_dir = data_root / "locales" / locale.directory
    if not locale_dir.is_dir():
        raise ValidationError(f"Locale directory not found: {locale_dir}")

    font_sources = resolve_mobile_font_sources(locale, data_root=data_root)

    client = paramiko.SSHClient()
    client.load_system_host_keys()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())

    sftp = None
    try:
        logger.info("Connecting to %s:%d as %s...", host, port, username)
        client.connect(host, port=port, username=username, password=password)
        sftp = client.open_sftp()

        remote_app_dir = None
        for uuid_folder in sftp.listdir(IOS_APPS_ROOT):
            candidate = f"{IOS_APPS_ROOT}/{uuid_folder}/{IOS_APP_NAME}"
            try:
                sftp.stat(candidate)
                remote_app_dir = candidate
                break
            except FileNotFoundError:
                continue

        if not remote_app_dir:
            raise SworceryToolError(
                f"Could not locate {IOS_APP_NAME} under {IOS_APPS_ROOT} on {host}."
            )

        for fname, local_font in sorted(font_sources.items()):
            sftp.put(str(local_font), f"{remote_app_dir}/fonts/{fname}")
            logger.info("Uploaded font: %s", fname)

        with tempfile.TemporaryDirectory(prefix="sworcery-scp-") as tmp:
            tmp_dir = Path(tmp)
            for tsv_name in locale.tsv_files:
                src_tsv = locale_dir / tsv_name
                if not src_tsv.is_file():
                    raise ValidationError(f"Missing localization table: {src_tsv}")
                staged_tsv = tmp_dir / tsv_name
                copy_with_rules(src_tsv, staged_tsv, "mobile", tsv_name)
                sftp.put(str(staged_tsv), f"{remote_app_dir}/locales/{tsv_name}")
                logger.info("Uploaded locale table: %s", tsv_name)

        logger.info("Live iOS deployment completed for '%s'.", locale.code)
    finally:
        if sftp is not None:
            sftp.close()
        client.close()
