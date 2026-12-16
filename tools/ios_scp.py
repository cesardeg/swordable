"""Live SFTP deployment, cross-locale switching, and rollback on jailbroken iOS devices.

Requires zero third-party Python (`pip`) dependencies and zero local `_original` game assets:
  - Uses the system's built-in `ssh` and `sftp` clients (`SSH_ASKPASS` + `SSH_ASKPASS_REQUIRE=force`).
  - Uploads localized files into a sibling staging folder on the device first so interrupted network
    transfers never leave `SwordAndSworcery-Uni.app` half-written.
  - Maintains an on-device vanilla backup (`<bundle_container>/.sworcery-l10n-backup`). Before
    applying a new locale (e.g. switching `ru` <-> `es`), any previous backup is restored to 100%
    vanilla first, and then only the files modified by the new locale are backed up and atomically
    swapped into place via sibling temporary files + `mv -f` (preserving bundle UID/GID/permissions).
  - Supports `--remove` (`remove_ios_sftp`) to restore all original files and remove the backup
    directory completely, leaving the device untouched.
"""

from __future__ import annotations

import logging
import os
import posixpath
import secrets
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Sequence

from .assets import resolve_mobile_font_sources
from .exceptions import MissingDependencyError, SworceryToolError, ValidationError
from .locales import DATA_DIR, get_locale
from .tsv_filter import copy_with_rules

logger = logging.getLogger(__name__)

IOS_APP_SEARCH_ROOTS: tuple[str, ...] = (
    "/var/containers/Bundle/Application",  # iOS 8+
    "/var/mobile/Applications",  # Legacy iOS 4–7
)
IOS_APP_NAME = "SwordAndSworcery-Uni.app"
BACKUP_DIR_NAME = ".sworcery-l10n-backup"
STAGING_DIR_PREFIX = ".sworcery-l10n-staging"
SSH_PASSWORD_ENV_VAR = "SWORCERY_SSH_PASSWORD"


@dataclass(frozen=True)
class IosRemoteStatus:
    """Snapshot of the localization and on-device vanilla backup state on an iOS device."""

    app_dir: str
    backup_dir: str
    installed: bool
    installed_locale: Optional[str]
    backed_up_files: tuple[str, ...]
    added_files: tuple[str, ...]


# Shared POSIX `sh` helpers executed on the remote iOS device (compatible with BSD/Darwin `sh`,
# Procursus/Telesphoreo coreutils, and BusyBox).
_REMOTE_SH_COMMON_HELPERS = r"""
set -eu

atomic_replace_file() {
  _src="$1"
  _dst="$2"
  _dst_dir=$(dirname "$_dst")
  mkdir -p "$_dst_dir"
  _tmp="${_dst}.sworcery-tmp.$$"
  rm -f "$_tmp"
  if [ -f "$_dst" ]; then
    cp -p "$_dst" "$_tmp"
    chmod u+w "$_tmp" 2>/dev/null || true
    cat "$_src" > "$_tmp"
    chmod a+r "$_tmp" 2>/dev/null || true
  else
    cp -p "$_src" "$_tmp"
    chmod 0644 "$_tmp"
  fi
  mv -f "$_tmp" "$_dst"
}

atomic_restore_original_file() {
  _orig="$1"
  _dst="$2"
  _dst_dir=$(dirname "$_dst")
  mkdir -p "$_dst_dir"
  _tmp="${_dst}.sworcery-tmp.$$"
  rm -f "$_tmp"
  cp -p "$_orig" "$_tmp"
  mv -f "$_tmp" "$_dst"
}

recover_interrupted_backup_rotation() {
  _bdir="$1"
  if [ ! -d "$_bdir" ] && [ -d "${_bdir}.prev" ]; then
    mv "${_bdir}.prev" "$_bdir"
  fi
}

restore_active_backup() {
  _app="$1"
  _bdir="$2"
  recover_interrupted_backup_rotation "$_bdir"
  if [ ! -d "$_bdir" ]; then
    return 0
  fi

  if [ ! -f "$_bdir/COMMITTED" ]; then
    # Previous initial backup died before committing or modifying the app bundle; discard safely.
    rm -rf "$_bdir"
    return 0
  fi

  if [ -f "$_bdir/backed_up.list" ]; then
    while IFS= read -r _rel || [ -n "$_rel" ]; do
      [ -z "$_rel" ] && continue
      _orig="$_bdir/files/$_rel"
      if [ ! -f "$_orig" ]; then
        printf 'Missing backed-up original asset: %s\n' "$_orig" >&2
        exit 1
      fi
      atomic_restore_original_file "$_orig" "$_app/$_rel"
    done < "$_bdir/backed_up.list"
  fi

  if [ -f "$_bdir/added.list" ]; then
    while IFS= read -r _rel || [ -n "$_rel" ]; do
      [ -z "$_rel" ] && continue
      rm -f "$_app/$_rel"
    done < "$_bdir/added.list"
  fi
}
""".lstrip()


def _validate_relative_bundle_path(rel_path: str) -> str:
    """Ensures a bundle-relative POSIX path is safe (no traversal, leading slash, or control chars)."""
    normalized = rel_path.strip().replace("\\", "/")
    if (
        not normalized
        or normalized.startswith("/")
        or "\n" in normalized
        or "\r" in normalized
        or "\x00" in normalized
    ):
        raise ValidationError(f"Invalid bundle-relative asset path: {rel_path!r}")
    parts = normalized.split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise ValidationError(f"Unsafe traversal in bundle-relative asset path: {rel_path!r}")
    return normalized


def build_remote_commit_script(
    app_dir: str,
    backup_dir: str,
    staging_dir: str,
) -> str:
    """Builds the self-contained POSIX `sh` transaction script executed after SFTP staging completes.

    Transaction steps:
      1. If an active committed backup exists in `backup_dir`, restore all its original files back
         into `app_dir` (and delete any `added.list` files) while keeping `backup_dir` intact until
         the new backup is ready.
      2. Build a fresh backup (`backup_dir.next.$$`) containing ONLY the now-vanilla files listed in
         `staging_dir/manifest.list` that exist in `app_dir` (recording any non-existent targets in
         `added.list`), plus `locale.txt` and `COMMITTED`.
      3. Atomically rotate `backup_dir.next.$$` -> `backup_dir`.
      4. Atomically install every staged file from `staging_dir/files/<rel>` into `app_dir/<rel>`
         via sibling `.sworcery-tmp.$$` + `mv -f`.
      5. Remove `staging_dir` and any stale temporary directories.
    """
    q_app = shlex.quote(app_dir)
    q_backup = shlex.quote(backup_dir)
    q_staging = shlex.quote(staging_dir)
    q_container = shlex.quote(posixpath.dirname(app_dir.rstrip("/")))

    return (
        "#!/bin/sh\n"
        f"{_REMOTE_SH_COMMON_HELPERS}\n"
        f"APP_DIR={q_app}\n"
        f"BACKUP_DIR={q_backup}\n"
        f"STAGING_DIR={q_staging}\n"
        f"CONTAINER_DIR={q_container}\n"
        'NEXT_BACKUP="${BACKUP_DIR}.next.$$"\n'
        "\n"
        'cleanup() {\n'
        '  rm -rf "$NEXT_BACKUP" "$STAGING_DIR"\n'
        '}\n'
        "trap cleanup EXIT INT TERM\n"
        "\n"
        'if [ ! -d "$APP_DIR" ]; then\n'
        '  printf "App bundle directory not found: %s\\n" "$APP_DIR" >&2\n'
        "  exit 1\n"
        "fi\n"
        'if [ ! -f "$STAGING_DIR/manifest.list" ] || [ ! -f "$STAGING_DIR/locale.txt" ]; then\n'
        '  printf "Incomplete staging directory: %s\\n" "$STAGING_DIR" >&2\n'
        "  exit 1\n"
        "fi\n"
        "\n"
        "# Verify all staged payload files arrived completely before mutating anything\n"
        'while IFS= read -r rel || [ -n "$rel" ]; do\n'
        '  [ -z "$rel" ] && continue\n'
        '  if [ ! -f "$STAGING_DIR/files/$rel" ]; then\n'
        '    printf "Staged file missing: %s\\n" "$STAGING_DIR/files/$rel" >&2\n'
        "    exit 1\n"
        "  fi\n"
        'done < "$STAGING_DIR/manifest.list"\n'
        "\n"
        "# 1. Restore any previously installed translation back to 100% original vanilla assets\n"
        'restore_active_backup "$APP_DIR" "$BACKUP_DIR"\n'
        "\n"
        "# 2. Back up ONLY the original vanilla assets that this new translation will modify\n"
        'rm -rf "$NEXT_BACKUP"\n'
        'mkdir -p "$NEXT_BACKUP/files"\n'
        ': > "$NEXT_BACKUP/backed_up.list"\n'
        ': > "$NEXT_BACKUP/added.list"\n'
        "\n"
        'while IFS= read -r rel || [ -n "$rel" ]; do\n'
        '  [ -z "$rel" ] && continue\n'
        '  if [ -f "$APP_DIR/$rel" ]; then\n'
        '    mkdir -p "$(dirname "$NEXT_BACKUP/files/$rel")"\n'
        '    cp -p "$APP_DIR/$rel" "$NEXT_BACKUP/files/$rel"\n'
        '    printf "%s\\n" "$rel" >> "$NEXT_BACKUP/backed_up.list"\n'
        "  else\n"
        '    printf "%s\\n" "$rel" >> "$NEXT_BACKUP/added.list"\n'
        "  fi\n"
        'done < "$STAGING_DIR/manifest.list"\n'
        "\n"
        'cp "$STAGING_DIR/locale.txt" "$NEXT_BACKUP/locale.txt"\n'
        'printf "1\\n" > "$NEXT_BACKUP/COMMITTED"\n'
        "\n"
        "# 3. Atomically rotate new backup into place\n"
        'rm -rf "${BACKUP_DIR}.prev"\n'
        'if [ -d "$BACKUP_DIR" ]; then\n'
        '  mv "$BACKUP_DIR" "${BACKUP_DIR}.prev"\n'
        "fi\n"
        'mv "$NEXT_BACKUP" "$BACKUP_DIR"\n'
        'rm -rf "${BACKUP_DIR}.prev"\n'
        "\n"
        "# 4. Atomically swap staged translation files into the live app bundle\n"
        'while IFS= read -r rel || [ -n "$rel" ]; do\n'
        '  [ -z "$rel" ] && continue\n'
        '  atomic_replace_file "$STAGING_DIR/files/$rel" "$APP_DIR/$rel"\n'
        'done < "$STAGING_DIR/manifest.list"\n'
        "\n"
        "# 5. Clean up any stale staging directories from interrupted earlier runs\n"
        f'for stale in "$CONTAINER_DIR"/{STAGING_DIR_PREFIX}.*; do\n'
        '  if [ -e "$stale" ] && [ "$stale" != "$STAGING_DIR" ]; then\n'
        '    rm -rf "$stale"\n'
        "  fi\n"
        "done\n"
    )


def build_remote_remove_script(app_dir: str, backup_dir: str) -> str:
    """Builds the POSIX `sh` script to restore original assets and delete all backup/staging state."""
    q_app = shlex.quote(app_dir)
    q_backup = shlex.quote(backup_dir)
    q_container = shlex.quote(posixpath.dirname(app_dir.rstrip("/")))

    return (
        f"{_REMOTE_SH_COMMON_HELPERS}\n"
        f"APP_DIR={q_app}\n"
        f"BACKUP_DIR={q_backup}\n"
        f"CONTAINER_DIR={q_container}\n"
        'recover_interrupted_backup_rotation "$BACKUP_DIR"\n'
        'if [ ! -d "$BACKUP_DIR" ] || [ ! -f "$BACKUP_DIR/COMMITTED" ]; then\n'
        '  rm -rf "$BACKUP_DIR"\n'
        '  printf "NO_BACKUP\\n"\n'
        "  exit 44\n"
        "fi\n"
        'restore_active_backup "$APP_DIR" "$BACKUP_DIR"\n'
        'rm -rf "$BACKUP_DIR" "${BACKUP_DIR}.prev"\n'
        f'for stale in "$CONTAINER_DIR"/{STAGING_DIR_PREFIX}.* "$CONTAINER_DIR"/{BACKUP_DIR_NAME}.next.*; do\n'
        '  [ -e "$stale" ] && rm -rf "$stale"\n'
        "done\n"
        'printf "RESTORED\\n"\n'
    )


def build_remote_status_script(backup_dir: str) -> str:
    """Builds a read-only POSIX `sh` snippet printing the on-device backup state."""
    q_backup = shlex.quote(backup_dir)
    return (
        "set -eu\n"
        f"BACKUP_DIR={q_backup}\n"
        'if [ ! -d "$BACKUP_DIR" ] && [ -d "${BACKUP_DIR}.prev" ]; then\n'
        '  BACKUP_DIR="${BACKUP_DIR}.prev"\n'
        "fi\n"
        'if [ ! -d "$BACKUP_DIR" ] || [ ! -f "$BACKUP_DIR/COMMITTED" ]; then\n'
        '  printf "INSTALLED=0\\n"\n'
        "  exit 0\n"
        "fi\n"
        'LOC=""\n'
        'if [ -f "$BACKUP_DIR/locale.txt" ]; then\n'
        '  LOC=$(tr -d "\\r\\n" < "$BACKUP_DIR/locale.txt")\n'
        "fi\n"
        'printf "INSTALLED=1\\n"\n'
        'printf "LOCALE=%s\\n" "$LOC"\n'
        'if [ -f "$BACKUP_DIR/backed_up.list" ]; then\n'
        '  while IFS= read -r rel || [ -n "$rel" ]; do\n'
        '    [ -n "$rel" ] && printf "BACKED_UP=%s\\n" "$rel"\n'
        '  done < "$BACKUP_DIR/backed_up.list"\n'
        "fi\n"
        'if [ -f "$BACKUP_DIR/added.list" ]; then\n'
        '  while IFS= read -r rel || [ -n "$rel" ]; do\n'
        '    [ -n "$rel" ] && printf "ADDED=%s\\n" "$rel"\n'
        '  done < "$BACKUP_DIR/added.list"\n'
        "fi\n"
    )


def _parse_remote_status_output(
    app_dir: str,
    backup_dir: str,
    stdout: str,
) -> IosRemoteStatus:
    installed = False
    installed_locale: Optional[str] = None
    backed_up: list[str] = []
    added: list[str] = []

    for raw_line in stdout.splitlines():
        line = raw_line.strip()
        if line == "INSTALLED=1":
            installed = True
        elif line == "INSTALLED=0":
            installed = False
        elif line.startswith("LOCALE="):
            val = line.split("=", 1)[1].strip().lower()
            installed_locale = val or None
        elif line.startswith("BACKED_UP="):
            val = line.split("=", 1)[1].strip()
            if val:
                backed_up.append(val)
        elif line.startswith("ADDED="):
            val = line.split("=", 1)[1].strip()
            if val:
                added.append(val)

    return IosRemoteStatus(
        app_dir=app_dir,
        backup_dir=backup_dir,
        installed=installed,
        installed_locale=installed_locale if installed else None,
        backed_up_files=tuple(backed_up),
        added_files=tuple(added),
    )


def _backup_dir_for_app(remote_app_dir: str) -> str:
    clean_app = remote_app_dir.rstrip("/")
    container_dir = posixpath.dirname(clean_app)
    if not container_dir or container_dir == clean_app:
        raise SworceryToolError(f"Unexpected remote app path layout: {remote_app_dir!r}")
    return posixpath.join(container_dir, BACKUP_DIR_NAME)


def _staging_dir_for_app(remote_app_dir: str, token: Optional[str] = None) -> str:
    clean_app = remote_app_dir.rstrip("/")
    container_dir = posixpath.dirname(clean_app)
    suffix = token or secrets.token_hex(6)
    return posixpath.join(container_dir, f"{STAGING_DIR_PREFIX}.{suffix}")


def _find_openssh_binaries(*, need_sftp: bool = True) -> tuple[str, Optional[str]]:
    ssh_bin = shutil.which("ssh")
    sftp_bin = shutil.which("sftp") if need_sftp else shutil.which("sftp")
    if not ssh_bin or (need_sftp and not sftp_bin):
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
    if any(ch in path_str for ch in ("\n", "\r", "\x00")):
        raise ValidationError(f"Path contains control characters unsupported by SFTP: {path_str!r}")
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


def _wrap_remote_sh(script_body: str) -> str:
    """Wraps a POSIX `sh` script in `sh -c '...'` so remote login shells (`zsh`, `bash`, `sh`) run it identically."""
    return f"sh -c {shlex.quote(script_body)}"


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
    return _wrap_remote_sh(sh_body)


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


def _sftp_mkdir_lines(remote_staging_dir: str, rel_paths: Sequence[str]) -> list[str]:
    """Generates ordered `mkdir` SFTP batch commands for `remote_staging_dir` and all parent dirs."""
    subdirs: set[str] = set()
    for rel in rel_paths:
        parts = rel.split("/")[:-1]
        acc = "files"
        subdirs.add(acc)
        for part in parts:
            acc = f"{acc}/{part}"
            subdirs.add(acc)

    ordered = [remote_staging_dir] + [
        f"{remote_staging_dir}/{sub}" for sub in sorted(subdirs, key=lambda s: (s.count("/"), s))
    ]
    return [f"mkdir {_sftp_quote(d)}" for d in ordered]


def deploy_ios_sftp(
    host: str,
    locale_code: str = "es",
    *,
    port: int = 22,
    username: str = "root",
    password: Optional[str] = None,
    data_root: Path = DATA_DIR,
) -> None:
    """Atomically deploys localized TSVs and fonts to a jailbroken iOS device with on-device backups.

    Workflow:
      1. Discovers `SwordAndSworcery-Uni.app` on the remote device over `ssh`.
      2. Uploads all staged localized files, `manifest.list`, `locale.txt`, and `commit.sh` into a
         temporary sibling staging directory (`.sworcery-l10n-staging.<id>`) in a single SFTP batch.
      3. Executes `commit.sh` over `ssh`, which restores any prior translation's vanilla backup
         first, backs up ONLY the vanilla files that `locale_code` will modify into
         `.sworcery-l10n-backup`, and swaps the new files into `SwordAndSworcery-Uni.app` atomically.
    """
    ssh_bin, sftp_bin = _find_openssh_binaries(need_sftp=True)
    assert sftp_bin is not None

    locale = get_locale(locale_code)
    locale_dir = data_root / "locales" / locale.directory
    if not locale_dir.is_dir():
        raise ValidationError(f"Locale directory not found: {locale_dir}")

    font_sources = resolve_mobile_font_sources(
        locale,
        data_root=data_root,
        include_originals=False,
    )
    target = f"{username}@{host}"
    resolved_password = password if password is not None else os.getenv(SSH_PASSWORD_ENV_VAR)
    use_askpass = bool(resolved_password)

    with tempfile.TemporaryDirectory(prefix="sworcery-scp-") as tmp:
        tmp_dir = Path(tmp)
        askpass_script = _create_askpass_script(tmp_dir)
        ssh_env = _build_ssh_env(askpass_script, resolved_password)

        # Prepare local staged files & relative bundle manifest before opening network connections
        uploads: list[tuple[Path, str]] = []
        for fname, local_font in sorted(font_sources.items()):
            rel_dest = _validate_relative_bundle_path(f"fonts/{fname}")
            uploads.append((local_font.resolve(), rel_dest))

        staged_tsvs_dir = tmp_dir / "locales"
        staged_tsvs_dir.mkdir(parents=True, exist_ok=True)
        for tsv_name in locale.tsv_files:
            src_tsv = locale_dir / tsv_name
            if not src_tsv.is_file():
                raise ValidationError(f"Missing localization table: {src_tsv}")
            staged_tsv = staged_tsvs_dir / tsv_name
            copy_with_rules(src_tsv, staged_tsv, "mobile", tsv_name)
            rel_dest = _validate_relative_bundle_path(f"locales/{tsv_name}")
            uploads.append((staged_tsv.resolve(), rel_dest))

        manifest_rel_paths = [rel for _, rel in uploads]

        logger.info("Connecting to %s:%d via native OpenSSH...", target, port)
        remote_app_dir = _discover_remote_app_dir(
            ssh_bin,
            target,
            port,
            env=ssh_env,
            use_askpass=use_askpass,
        )
        logger.info("Found remote app bundle: %s", remote_app_dir)

        remote_backup_dir = _backup_dir_for_app(remote_app_dir)
        remote_staging_dir = _staging_dir_for_app(remote_app_dir)

        manifest_file = tmp_dir / "manifest.list"
        manifest_file.write_bytes(("\n".join(manifest_rel_paths) + "\n").encode("utf-8"))

        locale_file = tmp_dir / "locale.txt"
        locale_file.write_bytes(f"{locale.code}\n".encode("utf-8"))

        commit_script_file = tmp_dir / "commit.sh"
        commit_script_file.write_bytes(
            build_remote_commit_script(
                remote_app_dir,
                remote_backup_dir,
                remote_staging_dir,
            ).encode("utf-8")
        )

        batch_lines: list[str] = _sftp_mkdir_lines(remote_staging_dir, manifest_rel_paths)
        for local_src, rel_dest in uploads:
            batch_lines.append(
                f"put {_sftp_quote(str(local_src))} "
                f"{_sftp_quote(f'{remote_staging_dir}/files/{rel_dest}')}"
            )
        batch_lines.append(
            f"put {_sftp_quote(str(manifest_file))} "
            f"{_sftp_quote(f'{remote_staging_dir}/manifest.list')}"
        )
        batch_lines.append(
            f"put {_sftp_quote(str(locale_file))} "
            f"{_sftp_quote(f'{remote_staging_dir}/locale.txt')}"
        )
        batch_lines.append(
            f"put {_sftp_quote(str(commit_script_file))} "
            f"{_sftp_quote(f'{remote_staging_dir}/commit.sh')}"
        )

        batch_file = tmp_dir / "upload.sftp"
        batch_file.write_bytes(("\n".join(batch_lines) + "\n").encode("utf-8"))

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
            "Staging %d font(s) and %d locale table(s) via SFTP...",
            len(font_sources),
            len(locale.tsv_files),
        )
        upload_result = _run_openssh(sftp_cmd, env=ssh_env, use_askpass=use_askpass)
        if upload_result.returncode != 0:
            # Best-effort cleanup of partial remote staging folder without touching app or backup
            cleanup_cmd = [
                ssh_bin,
                *_common_ssh_options(),
                "-p",
                str(port),
                target,
                _wrap_remote_sh(f"rm -rf {shlex.quote(remote_staging_dir)}"),
            ]
            _run_openssh(cleanup_cmd, env=ssh_env, use_askpass=use_askpass)
            detail = (upload_result.stderr or upload_result.stdout or "").strip()
            raise SworceryToolError(f"SFTP staging upload to {target}:{port} failed: {detail}")

        logger.info(
            "Committing '%s' translation atomically (restoring any prior backup & backing up %d target file(s))...",
            locale.code,
            len(manifest_rel_paths),
        )
        commit_cmd = [
            ssh_bin,
            *_common_ssh_options(),
            "-p",
            str(port),
            target,
            _wrap_remote_sh(f"sh {shlex.quote(f'{remote_staging_dir}/commit.sh')}"),
        ]
        commit_result = _run_openssh(commit_cmd, env=ssh_env, use_askpass=use_askpass)
        if commit_result.returncode != 0:
            detail = (commit_result.stderr or commit_result.stdout or "").strip()
            raise SworceryToolError(
                f"Atomic commit on {target}:{port} failed (existing backup preserved): {detail}"
            )

        logger.info("Live iOS deployment completed for '%s'.", locale.code)


def remove_ios_sftp(
    host: str,
    *,
    port: int = 22,
    username: str = "root",
    password: Optional[str] = None,
) -> None:
    """Restores all backed-up original assets on the iOS device and removes the backup folder."""
    ssh_bin, _ = _find_openssh_binaries(need_sftp=False)
    target = f"{username}@{host}"
    resolved_password = password if password is not None else os.getenv(SSH_PASSWORD_ENV_VAR)
    use_askpass = bool(resolved_password)

    with tempfile.TemporaryDirectory(prefix="sworcery-scp-rm-") as tmp:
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
        remote_backup_dir = _backup_dir_for_app(remote_app_dir)

        remove_script = build_remote_remove_script(remote_app_dir, remote_backup_dir)
        cmd = [
            ssh_bin,
            *_common_ssh_options(),
            "-p",
            str(port),
            target,
            _wrap_remote_sh(remove_script),
        ]
        result = _run_openssh(cmd, env=ssh_env, use_askpass=use_askpass)
        if result.returncode == 44 or "NO_BACKUP" in (result.stdout or ""):
            raise SworceryToolError(
                f"No active translation backup found on {target} ({remote_backup_dir}) — "
                "game files may already be in their original state."
            )
        if result.returncode != 0:
            detail = (result.stderr or result.stdout or "").strip()
            raise SworceryToolError(f"Failed restoring original files on {target}:{port}: {detail}")

        logger.info(
            "Translation removed and original game files restored cleanly at %s.",
            remote_app_dir,
        )


def status_ios_sftp(
    host: str,
    *,
    port: int = 22,
    username: str = "root",
    password: Optional[str] = None,
) -> IosRemoteStatus:
    """Inspects the active translation locale and on-device backup state on a jailbroken iOS device."""
    ssh_bin, _ = _find_openssh_binaries(need_sftp=False)
    target = f"{username}@{host}"
    resolved_password = password if password is not None else os.getenv(SSH_PASSWORD_ENV_VAR)
    use_askpass = bool(resolved_password)

    with tempfile.TemporaryDirectory(prefix="sworcery-scp-st-") as tmp:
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
        remote_backup_dir = _backup_dir_for_app(remote_app_dir)

        status_script = build_remote_status_script(remote_backup_dir)
        cmd = [
            ssh_bin,
            *_common_ssh_options(),
            "-p",
            str(port),
            target,
            _wrap_remote_sh(status_script),
        ]
        result = _run_openssh(cmd, env=ssh_env, use_askpass=use_askpass)
        if result.returncode != 0:
            detail = (result.stderr or result.stdout or "").strip()
            raise SworceryToolError(f"Failed reading iOS translation status on {target}:{port}: {detail}")

        status = _parse_remote_status_output(remote_app_dir, remote_backup_dir, result.stdout)
        if status.installed:
            loc_label = status.installed_locale or "unknown"
            logger.info(
                "iOS translation status on %s: INSTALLED (locale='%s', %d original file(s) backed up) at %s",
                target,
                loc_label,
                len(status.backed_up_files),
                status.app_dir,
            )
        else:
            logger.info(
                "iOS translation status on %s: NOT INSTALLED (clean original files) at %s",
                target,
                status.app_dir,
            )
        return status
