"""Unified command-line interface for Sworcery localization build tools."""

from __future__ import annotations

import argparse
import json
import logging
import stat
import subprocess
import sys
from pathlib import Path
from typing import Optional, Sequence

from .archive import SevenZipArchive
from .catalog import write_catalog
from .desktop import build_desktop, build_patch_bundle
from .exceptions import SworceryToolError
from .ios import build_ios, patch_info_plist
from .ios_scp import deploy_ios_sftp, remove_ios_sftp, status_ios_sftp
from .locales import DEFAULT_LOCALE, PROJECT_ROOT, get_supported_locales
from .release import build_release_matrix, generate_checksums, package_release_assets
from .validator import validate_locales


def build_parser() -> argparse.ArgumentParser:
    locale_choices = sorted(get_supported_locales().keys())

    parser = argparse.ArgumentParser(
        prog="python3 -m tools",
        description="Unified localization & packaging CLI for Superbrothers: Sword & Sworcery EP.",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Enable debug logging and full tracebacks on error.",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    # 1. desktop
    p_desktop = subparsers.add_parser(
        "desktop",
        help="Build localized sworcery.dat and sworcery.dat.cat for desktop platforms.",
    )
    p_desktop.add_argument("dat_path", type=Path, help="Path to clean original sworcery.dat.")
    p_desktop.add_argument(
        "-l",
        "--locale",
        default=DEFAULT_LOCALE,
        choices=locale_choices,
        help=f"Target locale (default: {DEFAULT_LOCALE}).",
    )
    p_desktop.add_argument(
        "-p",
        "--password",
        default=None,
        help="Archive password (defaults to SWORCERY_PASSWORD env var).",
    )
    p_desktop.add_argument(
        "-o",
        "--output-dir",
        type=Path,
        default=None,
        help="Custom output directory (defaults to build/desktop/<locale>/).",
    )
    p_desktop.add_argument(
        "--copy-to",
        type=Path,
        default=None,
        help="Optional directory to also copy the generated .dat and .cat into.",
    )
    p_desktop.add_argument(
        "--manual-zip",
        type=Path,
        default=None,
        help="Optional .zip path to bundle sworcery.dat, sworcery.dat.cat, and a localized instructions .txt.",
    )

    # 1b. patch-bundle
    p_bundle = subparsers.add_parser(
        "patch-bundle",
        help="Build standalone pre-encrypted sworcery.patch.zip (no original game assets included).",
    )
    p_bundle.add_argument(
        "-l",
        "--locale",
        default=DEFAULT_LOCALE,
        choices=locale_choices,
        help=f"Target locale (default: {DEFAULT_LOCALE}).",
    )
    p_bundle.add_argument(
        "-p",
        "--password",
        default=None,
        help="Archive password (defaults to SWORCERY_PASSWORD env var).",
    )
    p_bundle.add_argument(
        "-o",
        "--output-dir",
        type=Path,
        default=None,
        help="Custom output directory (defaults to build/patch-bundle/<locale>/).",
    )
    p_bundle.add_argument(
        "--copy-to",
        type=Path,
        default=None,
        help="Optional directory to also copy sworcery.patch.zip into (e.g. patcher/src-tauri/assets).",
    )
    p_bundle.add_argument(
        "--patch-version",
        default=None,
        help="Optional translation version stamped into PKZIP metadata (e.g. 1.0.0 or v1.0.0).",
    )

    # 2. ios
    p_ios = subparsers.add_parser(
        "ios",
        help="Build localized .ipa package(s) for iOS / iPadOS.",
    )
    p_ios.add_argument(
        "ipa_path",
        type=Path,
        help="Path to an .ipa file or a directory containing .ipa files.",
    )
    p_ios.add_argument(
        "-l",
        "--locale",
        default=DEFAULT_LOCALE,
        choices=locale_choices,
        help=f"Target locale (default: {DEFAULT_LOCALE}).",
    )
    p_ios.add_argument(
        "-o",
        "--output-dir",
        type=Path,
        default=None,
        help="Custom output directory (defaults to build/ios/<locale>/).",
    )

    # 3. unpack
    p_unpack = subparsers.add_parser(
        "unpack",
        help="Extract files from a sworcery.dat archive.",
    )
    p_unpack.add_argument("dat_path", type=Path, help="Path to sworcery.dat.")
    p_unpack.add_argument(
        "-o",
        "--output-dir",
        type=Path,
        default=None,
        help="Extraction directory (defaults to <dat_dir>/unpacked).",
    )
    p_unpack.add_argument(
        "-p",
        "--password",
        default=None,
        help="Archive password (defaults to SWORCERY_PASSWORD env var).",
    )

    # 4. repack
    p_repack = subparsers.add_parser(
        "repack",
        help="Create a new sworcery.dat (+ .cat) from an unpacked directory.",
    )
    p_repack.add_argument("source_dir", type=Path, help="Directory of files to pack.")
    p_repack.add_argument(
        "-o",
        "--output",
        type=Path,
        default=None,
        help="Output sworcery.dat path (defaults to <source_dir>/../sworcery.dat).",
    )
    p_repack.add_argument(
        "-p",
        "--password",
        default=None,
        help="Archive password (defaults to SWORCERY_PASSWORD env var).",
    )

    # 5. cat
    p_cat = subparsers.add_parser(
        "cat",
        help="Generate sworcery.dat.cat index catalog for an existing sworcery.dat.",
    )
    p_cat.add_argument(
        "target",
        type=Path,
        help="Path to sworcery.dat or the directory containing it.",
    )

    # 6. plist
    p_plist = subparsers.add_parser(
        "plist",
        help="Patch an iOS Info.plist to enforce portrait orientation lock.",
    )
    p_plist.add_argument("plist_path", type=Path, help="Path to Info.plist.")

    # 7. ios-scp
    p_scp = subparsers.add_parser(
        "ios-scp",
        help="Deploy, inspect, or remove localized files over SFTP on a jailbroken iOS device.",
    )
    p_scp.add_argument("host", help="IP address or hostname of the iOS device.")
    p_scp.add_argument(
        "-l",
        "--locale",
        default=DEFAULT_LOCALE,
        choices=locale_choices,
        help=f"Target locale when installing/switching (default: {DEFAULT_LOCALE}).",
    )
    p_scp.add_argument("--port", type=int, default=22, help="SSH port (default: 22).")
    p_scp.add_argument("--user", default="root", help="SSH username (default: root).")
    p_scp.add_argument(
        "--ssh-password",
        default=None,
        help="SSH password (defaults to SWORCERY_SSH_PASSWORD env var, or native SSH keys / TTY prompt).",
    )
    p_scp_mode = p_scp.add_mutually_exclusive_group()
    p_scp_mode.add_argument(
        "-r",
        "--remove",
        "--uninstall",
        dest="remove",
        action="store_true",
        help="Remove installed translation, restore all on-device original assets, and delete the backup folder.",
    )
    p_scp_mode.add_argument(
        "--status",
        action="store_true",
        help="Check active translation locale and on-device backup status without modifying files.",
    )

    # 8. validate
    p_validate = subparsers.add_parser(
        "validate",
        help="Validate locale TSV schema, reference parity, quotes, and font glyph coverage.",
    )
    p_validate.add_argument(
        "-l",
        "--locale",
        action="append",
        choices=locale_choices,
        dest="locales",
        help="Specific locale(s) to validate (defaults to all present supported locales).",
    )

    # 9. install-hooks
    subparsers.add_parser(
        "install-hooks",
        help="Configure Git to run repository pre-commit checks from .githooks/.",
    )

    # 10. package-release
    p_pkg = subparsers.add_parser(
        "package-release",
        help="Package Tauri build outputs into standardized GitHub Release assets.",
    )
    p_pkg.add_argument(
        "-l",
        "--locale",
        required=True,
        choices=locale_choices,
        help="Target locale being packaged.",
    )
    p_pkg.add_argument(
        "--tag",
        default=None,
        help="Optional release tag (e.g. v1.0.0) included in filenames.",
    )
    p_pkg.add_argument(
        "-o",
        "--output-dir",
        type=Path,
        default=Path("final-assets"),
        help="Output directory for prepared release assets (default: final-assets).",
    )
    p_pkg.add_argument(
        "--os",
        dest="target_os",
        choices=("windows", "linux", "macos"),
        default=None,
        help="Override detected OS (defaults to current platform).",
    )
    p_pkg.add_argument(
        "--arch",
        default=None,
        help="Override detected CPU architecture (e.g. x64, arm64).",
    )
    p_pkg.add_argument(
        "--include-manual",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="Include or omit an optional -Manual.zip pack from build/desktop (default: disabled).",
    )

    # 11. checksums
    p_sum = subparsers.add_parser(
        "checksums",
        help="Generate SHA256SUMS.txt for all release artifacts in a directory.",
    )
    p_sum.add_argument(
        "directory",
        type=Path,
        help="Directory containing release artifacts.",
    )

    # 12. release-matrix
    p_matrix = subparsers.add_parser(
        "release-matrix",
        help="Emit JSON matrix metadata for per-locale CI builds and GitHub Releases.",
    )
    p_matrix.add_argument(
        "--locales",
        default="all",
        help="Comma-separated locale codes or 'all' for all official locales (default: all).",
    )
    p_matrix.add_argument(
        "--tag",
        default="",
        help="Optional release version tag (e.g. v1.0.0) to compute per-locale tags and titles.",
    )

    return parser


def install_git_hooks(repo_root: Path = PROJECT_ROOT) -> None:
    hooks_dir = repo_root / ".githooks"
    pre_commit = hooks_dir / "pre-commit"
    if not pre_commit.is_file():
        raise SworceryToolError(f"Hook script not found: {pre_commit}")

    current_mode = pre_commit.stat().st_mode
    pre_commit.chmod(current_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    result = subprocess.run(
        ["git", "config", "core.hooksPath", ".githooks"],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        stderr = (result.stderr or result.stdout or "").strip()
        raise SworceryToolError(f"Failed to set git core.hooksPath: {stderr}")
    logging.getLogger(__name__).info("Git hooks enabled (core.hooksPath = .githooks).")


def main(argv: Optional[Sequence[str]] = None) -> int:
    try:
        parser = build_parser()
        args = parser.parse_args(argv)
    except SworceryToolError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s: %(message)s",
    )

    try:
        if args.command == "desktop":
            build_desktop(
                args.dat_path,
                args.locale,
                password=args.password,
                output_dir=args.output_dir,
                copy_to=args.copy_to,
                manual_zip=args.manual_zip,
            )
        elif args.command == "patch-bundle":
            build_patch_bundle(
                args.locale,
                password=args.password,
                output_dir=args.output_dir,
                copy_to=args.copy_to,
                patch_version=args.patch_version,
            )
        elif args.command == "ios":
            build_ios(args.ipa_path, args.locale, output_dir=args.output_dir)
        elif args.command == "unpack":
            out_dir = args.output_dir or (args.dat_path.resolve().parent / "unpacked")
            SevenZipArchive().unpack(args.dat_path, out_dir, password=args.password)
        elif args.command == "repack":
            out_dat = args.output or (args.source_dir.resolve().parent / "sworcery.dat")
            created = SevenZipArchive().create_from_directory(
                args.source_dir,
                out_dat,
                password=args.password,
            )
            write_catalog(created)
        elif args.command == "cat":
            dat_file = args.target / "sworcery.dat" if args.target.is_dir() else args.target
            write_catalog(dat_file)
        elif args.command == "plist":
            patch_info_plist(args.plist_path)
        elif args.command == "ios-scp":
            if args.remove:
                remove_ios_sftp(
                    args.host,
                    port=args.port,
                    username=args.user,
                    password=args.ssh_password,
                )
            elif args.status:
                status_ios_sftp(
                    args.host,
                    port=args.port,
                    username=args.user,
                    password=args.ssh_password,
                )
            else:
                deploy_ios_sftp(
                    args.host,
                    args.locale,
                    port=args.port,
                    username=args.user,
                    password=args.ssh_password,
                )
        elif args.command == "validate":
            validate_locales(args.locales)
        elif args.command == "install-hooks":
            install_git_hooks()
        elif args.command == "package-release":
            package_release_assets(
                args.locale,
                args.output_dir,
                tag=args.tag,
                target_os=args.target_os,
                arch=args.arch,
                include_manual=args.include_manual,
            )
        elif args.command == "checksums":
            generate_checksums(args.directory)
        elif args.command == "release-matrix":
            print(json.dumps(build_release_matrix(args.locales, args.tag)))
        return 0
    except SworceryToolError as exc:
        if args.verbose:
            raise
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
