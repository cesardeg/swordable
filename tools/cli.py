"""Unified command-line interface for Sworcery localization build tools."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path
from typing import Optional, Sequence

from .archive import SevenZipArchive
from .catalog import write_catalog
from .desktop import build_desktop
from .exceptions import SworceryToolError
from .ios import build_ios, patch_info_plist
from .ios_scp import deploy_ios_sftp
from .locales import DEFAULT_LOCALE, SUPPORTED_LOCALES


def build_parser() -> argparse.ArgumentParser:
    locale_choices = sorted(SUPPORTED_LOCALES.keys())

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
        help="Deploy localized files over SFTP to a jailbroken iOS device.",
    )
    p_scp.add_argument("host", help="IP address or hostname of the iOS device.")
    p_scp.add_argument(
        "-l",
        "--locale",
        default=DEFAULT_LOCALE,
        choices=locale_choices,
        help=f"Target locale (default: {DEFAULT_LOCALE}).",
    )
    p_scp.add_argument("--port", type=int, default=22, help="SSH port (default: 22).")
    p_scp.add_argument("--user", default="root", help="SSH username (default: root).")
    p_scp.add_argument(
        "--ssh-password",
        default="alpine",
        help="SSH password (default: alpine).",
    )

    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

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
            deploy_ios_sftp(
                args.host,
                args.locale,
                port=args.port,
                username=args.user,
                password=args.ssh_password,
            )
        return 0
    except SworceryToolError as exc:
        if args.verbose:
            raise
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
