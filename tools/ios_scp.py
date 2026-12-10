"""Live SFTP deployment of localized assets to a jailbroken iOS device using native OpenSSH.

Requires zero third-party Python (`pip`) dependencies: uses the system's built-in `ssh` and `sftp`
clients with `SSH_ASKPASS` + `SSH_ASKPASS_REQUIRE=force` (OpenSSH 8.4+, pre-installed on macOS,
Linux, and Windows 10/11).
"""

from __future__ import annotations

import logging
import os
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Optional

from .exceptions import MissingDependencyError, SworceryToolError, ValidationError
from .locales import ALL_MOBILE_FONT_FILES, DATA_DIR, LocaleSpec, get_locale
from .tsv_filter import copy_with_rules

logger = logging.getLogger(__name__)

IOS_APP_SEARCH_ROOTS: tuple[str, ...] = (
    "/var/containers/Bundle/Application",  # iOS 8+
    "/var/mobile/Applications",  # Legacy iOS 4–7
)
IOS_APP_NAME = "SwordAndSworcery-Uni.app"
SSH_PASSWORD_ENV_VAR = "SWORCERY_SSH_PASSWORD"


def resolve_mobile_font_sources(
    locale: LocaleSpec,
    *,
    data_root: Path = DATA_DIR,
    include_originals: bool = False,
) -> dict[str, Path]:
    """Builds the `{target_filename: local_source_path}` map for live iOS deployment.

    By default (`include_originals=False`), includes only the font files declared for `locale` on
    the `mobile` platform (matching desktop and `.ipa` builds — e.g. only `.fnt` files for Latin
    locales, and `.fnt` + `_0.png` glyph atlases for Cyrillic locales).

    When `include_originals=True` and vanilla fonts are unpacked under `data/fonts/_original/`
    (or `data/fonts/original/`), seeds the map with all vanilla mobile font files first so
    switching back from a full-atlas locale restores untouched texture sheets.
    """
    fonts_root = data_root / "fonts"
    mapping: dict[str, Path] = {}

    if include_originals:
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


def _find_openssh_binaries() -> tuple[str, str]:
    ssh_bin = shutil.which("ssh")
    sftp_bin = shutil.which("sftp")
    if not ssh_bin or not sftp_bin:
        raise MissingDependencyError(
            "Native OpenSSH client ('ssh' and 'sftp') was not found on PATH."
        )
    return ssh_bin, sftp_bin


def _create_askpass_script(work_dir: Path) -> Path:
    """Creates a minimal, owner-only `SSH_ASKPASS` helper reading `_SWORCERY_SSH_PASS` from env."""
    if sys.platform == "win32":
        script_path = work_dir / "askpass.cmd"
        script_path.write_text("@echo off\r\necho %_SWORCERY_SSH_PASS%\r\n", encoding="ascii")
        return script_path

    script_path = work_dir / "askpass.sh"
    script_path.write_text('#!/bin/sh\nprintf \'%s\\n\' "$_SWORCERY_SSH_PASS"\n', encoding="ascii")
    script_path.chmod(stat.S_IRWXU)
    return script_path


def _sftp_quote(path_str: str) -> str:
    """Wraps a local or remote path in double quotes for OpenSSH `sftp -b` batch commands."""
    escaped = path_str.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _build_ssh_env(askpass_script: Path, password: Optional[str]) -> dict[str, str]:
    env = dict(os.environ)
    if password:
        env["SSH_ASKPASS"] = str(askpass_script)
        env["SSH_ASKPASS_REQUIRE"] = "force"
        env.setdefault("DISPLAY", "none:0")
        env["_SWORCERY_SSH_PASS"] = password
    return env


def _common_ssh_options() -> list[str]:
    return [
        # Must precede `sftp -b` (OpenSSH uses first-match-wins) so `sftp -b`'s implicit
        # `-obatchmode yes` does not disable password / keyboard-interactive auth via SSH_ASKPASS.
        "-o",
        "BatchMode=no",
        "-o",
        "StrictHostKeyChecking=no",
        "-o",
        f"UserKnownHostsFile={os.devnull}",
        "-o",
        "ConnectTimeout=10",
        "-o",
        "NumberOfPasswordPrompts=1",
        # Append legacy SHA-1 algorithms as fallbacks for older jailbroken iOS OpenSSH servers
        # (e.g. iOS 6–10 Cydia/Telesphoreo) while keeping modern algorithms preferred first.
        "-o",
        "HostKeyAlgorithms=+ssh-rsa",
        "-o",
        "PubkeyAcceptedAlgorithms=+ssh-rsa",
        "-o",
        "KexAlgorithms=+diffie-hellman-group14-sha1,diffie-hellman-group1-sha1,diffie-hellman-group-exchange-sha1",
    ]


def _run_openssh(
    cmd: list[str],
    *,
    env: dict[str, str],
    use_askpass: bool,
) -> subprocess.CompletedProcess[str]:
    run_kwargs: dict[str, object] = {
        "env": env,
        "capture_output": True,
        "text": True,
        "check": False,
    }
    if use_askpass:
        run_kwargs["stdin"] = subprocess.DEVNULL
        # Detach from controlling TTY on POSIX so OpenSSH always invokes SSH_ASKPASS non-interactively
        if sys.platform != "win32":
            run_kwargs["start_new_session"] = True

    return subprocess.run(cmd, **run_kwargs)  # type: ignore[arg-type]


def _build_app_probe_command(
    search_roots: tuple[str, ...] = IOS_APP_SEARCH_ROOTS,
    app_name: str = IOS_APP_NAME,
) -> str:
    """Builds a shell-agnostic remote probe command wrapped in POSIX `sh -c`.

    Wrapping in single-quoted `sh -c '...'` prevents login shells such as `zsh` (the default on
    iOS 15+ Procursus/palera1n/Dopamine jailbreaks) from aborting with `no matches found` when one
    of the search roots (e.g., legacy `/var/mobile/Applications`) does not exist.
    """
    patterns = " ".join(f"{root}/*/{app_name}" for root in search_roots)
    sh_body = (
        f"for d in {patterns}; do "
        f'if [ -d "$d" ]; then printf "%s\\n" "$d"; break; fi; '
        f"done"
    )
    return f"sh -c '{sh_body}'"


def _discover_remote_app_dir(
    ssh_bin: str,
    target: str,
    port: int,
    *,
    env: dict[str, str],
    use_askpass: bool,
) -> str:
    probe_cmd = _build_app_probe_command()
    cmd = [ssh_bin, *_common_ssh_options(), "-p", str(port), target, probe_cmd]
    result = _run_openssh(cmd, env=env, use_askpass=use_askpass)
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip()
        raise SworceryToolError(f"SSH connection to {target}:{port} failed: {detail}")

    lines = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    if not lines:
        roots_desc = " or ".join(IOS_APP_SEARCH_ROOTS)
        raise SworceryToolError(
            f"Could not locate {IOS_APP_NAME} under {roots_desc} on {target}."
        )
    return lines[0]


def deploy_ios_sftp(
    host: str,
    locale_code: str = "es",
    *,
    port: int = 22,
    username: str = "root",
    password: Optional[str] = None,
    data_root: Path = DATA_DIR,
    restore_originals: bool = False,
) -> None:
    """Uploads localized TSVs and required fonts to a jailbroken iOS device over OpenSSH/SFTP.

    Authentication order:
      1. Explicit `password` argument (`--ssh-password`).
      2. `SWORCERY_SSH_PASSWORD` environment variable.
      3. Standard OpenSSH authentication (SSH keys / `ssh-agent`, or interactive TTY prompt).
    """
    ssh_bin, sftp_bin = _find_openssh_binaries()

    locale = get_locale(locale_code)
    locale_dir = data_root / "locales" / locale.directory
    if not locale_dir.is_dir():
        raise ValidationError(f"Locale directory not found: {locale_dir}")

    font_sources = resolve_mobile_font_sources(
        locale,
        data_root=data_root,
        include_originals=restore_originals,
    )
    target = f"{username}@{host}"
    resolved_password = password if password is not None else os.getenv(SSH_PASSWORD_ENV_VAR)
    use_askpass = bool(resolved_password)

    with tempfile.TemporaryDirectory(prefix="sworcery-scp-") as tmp:
        tmp_dir = Path(tmp)
        askpass_script = _create_askpass_script(tmp_dir)
        ssh_env = _build_ssh_env(askpass_script, resolved_password)

        logger.info("Connecting to %s:%d via native OpenSSH...", target, port)
        remote_app_dir = _discover_remote_app_dir(
            ssh_bin,
            target,
            port,
            env=ssh_env,
            use_askpass=use_askpass,
        )
        logger.info("Found remote app bundle: %s", remote_app_dir)

        batch_lines: list[str] = []

        for fname, local_font in sorted(font_sources.items()):
            batch_lines.append(
                f"put {_sftp_quote(str(local_font.resolve()))} "
                f"{_sftp_quote(f'{remote_app_dir}/fonts/{fname}')}"
            )

        staged_tsvs_dir = tmp_dir / "locales"
        staged_tsvs_dir.mkdir(parents=True, exist_ok=True)
        for tsv_name in locale.tsv_files:
            src_tsv = locale_dir / tsv_name
            if not src_tsv.is_file():
                raise ValidationError(f"Missing localization table: {src_tsv}")
            staged_tsv = staged_tsvs_dir / tsv_name
            copy_with_rules(src_tsv, staged_tsv, "mobile", tsv_name)
            batch_lines.append(
                f"put {_sftp_quote(str(staged_tsv.resolve()))} "
                f"{_sftp_quote(f'{remote_app_dir}/locales/{tsv_name}')}"
            )

        batch_file = tmp_dir / "upload.sftp"
        batch_file.write_text("\n".join(batch_lines) + "\n", encoding="utf-8")

        sftp_cmd = [
            sftp_bin,
            *_common_ssh_options(),
            "-P",
            str(port),
            "-b",
            str(batch_file),
            target,
        ]
        logger.info(
            "Uploading %d font(s) and %d locale table(s) via SFTP...",
            len(font_sources),
            len(locale.tsv_files),
        )
        upload_result = _run_openssh(sftp_cmd, env=ssh_env, use_askpass=use_askpass)
        if upload_result.returncode != 0:
            detail = (upload_result.stderr or upload_result.stdout or "").strip()
            raise SworceryToolError(f"SFTP upload to {target}:{port} failed: {detail}")

        logger.info("Live iOS deployment completed for '%s'.", locale.code)
