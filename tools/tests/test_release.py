from __future__ import annotations

import hashlib
import io
import json
import os
import stat
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from tools.cli import main as cli_main
from tools.exceptions import ValidationError
from tools.locales import EXTRA_LOCALES_ENV_VAR, LocaleSpec
from tools.release import (
    build_release_matrix,
    generate_checksums,
    locale_release_tag,
    locale_release_title,
    package_release_assets,
    release_base_name,
)


class ReleasePackagingTests(unittest.TestCase):
    def test_release_base_name_formats_with_and_without_tag(self) -> None:
        self.assertEqual(release_base_name("es", "v1.0.0"), "Sworcery-ES-v1.0.0")
        # Strips redundant `<locale>-` prefix so asset filenames never duplicate the locale code
        self.assertEqual(release_base_name("es", "es-v1.0.0"), "Sworcery-ES-v1.0.0")
        self.assertEqual(release_base_name("pt", ""), "Sworcery-PT")
        self.assertEqual(release_base_name("pt", None), "Sworcery-PT")

    def test_per_locale_release_tags_titles_and_dynamic_matrix(self) -> None:
        self.assertEqual(locale_release_tag("es", "v1.0.0"), "es-v1.0.0")
        self.assertEqual(locale_release_tag("PT", "pt-v1.0.0"), "pt-v1.0.0")
        with self.assertRaises(ValidationError):
            locale_release_tag("es", "   ")

        fr_spec = LocaleSpec(
            code="fr",
            directory="french",
            display_name="French",
            native_name="Français",
        )
        self.assertEqual(
            locale_release_title(fr_spec, "v1.2.0"),
            "Sworcery — Français (v1.2.0)",
        )

        # Default ('all') discovers all official SUPPORTED_LOCALES (`es` and `pt`)
        matrix_all = build_release_matrix("all", "v1.0.0")
        self.assertEqual(matrix_all["locales"], ["es", "pt"])
        self.assertEqual(
            matrix_all["include"],
            [
                {
                    "locale": "es",
                    "display_name": "Spanish",
                    "native_name": "Español",
                    "version_tag": "v1.0.0",
                    "release_tag": "es-v1.0.0",
                    "release_name": "Sworcery — Español (v1.0.0)",
                },
                {
                    "locale": "pt",
                    "display_name": "Portuguese",
                    "native_name": "Português",
                    "version_tag": "v1.0.0",
                    "release_tag": "pt-v1.0.0",
                    "release_name": "Sworcery — Português (v1.0.0)",
                },
            ],
        )

        # Single-locale filter + custom extra locale via CLI `release-matrix`
        extra_fr = json.dumps(
            {
                "fr": {
                    "directory": "french",
                    "display_name": "French",
                    "native_name": "Français",
                }
            }
        )
        with patch.dict(os.environ, {EXTRA_LOCALES_ENV_VAR: extra_fr}):
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = cli_main(["release-matrix", "--locales", "pt, fr", "--tag", "v2.0.0"])
            self.assertEqual(rc, 0)
            cli_payload = json.loads(buf.getvalue())
            self.assertEqual(cli_payload["locales"], ["pt", "fr"])
            self.assertEqual(cli_payload["include"][1]["release_tag"], "fr-v2.0.0")
            self.assertEqual(
                cli_payload["include"][1]["release_name"],
                "Sworcery — Français (v2.0.0)",
            )

        # Build-only run (empty tag) emits empty release_tag / release_name cleanly
        build_only = build_release_matrix("", "")
        self.assertEqual(build_only["locales"], ["es", "pt"])
        self.assertEqual(build_only["include"][0]["release_tag"], "")

    def test_packages_windows_portable_zip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            patcher_dir = root / "patcher"
            release_dir = patcher_dir / "src-tauri/target/release"
            release_dir.mkdir(parents=True)
            (release_dir / "sworcery-patcher.exe").write_bytes(b"MZ_FAKE_EXE")

            out_dir = root / "final-assets"
            assets = package_release_assets(
                "es",
                out_dir,
                tag="v1.0.0",
                target_os="windows",
                arch="x86_64",
                patcher_dir=patcher_dir,
            )

            self.assertEqual([p.name for p in assets], ["Sworcery-ES-v1.0.0-Windows-x64.zip"])
            with zipfile.ZipFile(assets[0], "r") as zf:
                self.assertEqual(zf.namelist(), ["Sworcery-ES.exe"])
                self.assertEqual(zf.read("Sworcery-ES.exe"), b"MZ_FAKE_EXE")

    def test_packages_linux_appimage_without_manual_zip_by_default_and_supports_opt_in(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            patcher_dir = root / "patcher"
            appimage_dir = patcher_dir / "src-tauri/target/release/bundle/appimage"
            appimage_dir.mkdir(parents=True)
            (appimage_dir / "Sworcery_0.1.0_amd64.AppImage").write_bytes(b"ELF_APPIMAGE")

            out_default = root / "final-default"
            default_assets = package_release_assets(
                "pt",
                out_default,
                tag="v1.2.0",
                target_os="linux",
                arch="x86_64",
                patcher_dir=patcher_dir,
            )
            self.assertEqual(
                [p.name for p in default_assets],
                ["Sworcery-PT-v1.2.0-Linux-x86_64.AppImage"],
            )
            if os.name == "posix":
                self.assertTrue(default_assets[0].stat().st_mode & stat.S_IXUSR)

            # Explicit opt-in (`include_manual=True`) still works for local developer builds
            build_dir = root / "build"
            dat_dir = build_dir / "desktop/pt"
            dat_dir.mkdir(parents=True)
            (dat_dir / "sworcery.dat").write_bytes(b"DAT")
            (dat_dir / "sworcery.dat.cat").write_bytes(b"CAT")

            out_manual = root / "final-manual"
            opt_in_assets = package_release_assets(
                "pt",
                out_manual,
                tag="v1.2.0",
                target_os="linux",
                arch="x86_64",
                patcher_dir=patcher_dir,
                build_dir=build_dir,
                include_manual=True,
            )
            self.assertEqual(
                [p.name for p in opt_in_assets],
                [
                    "Sworcery-PT-v1.2.0-Linux-x86_64.AppImage",
                    "Sworcery-PT-v1.2.0-Manual.zip",
                ],
            )
            with zipfile.ZipFile(opt_in_assets[1], "r") as zf:
                self.assertEqual(
                    sorted(zf.namelist()),
                    ["LEIA-ME.txt", "sworcery.dat", "sworcery.dat.cat"],
                )

    def test_packages_macos_app_bundle_zip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            patcher_dir = root / "patcher"
            app_dir = patcher_dir / "src-tauri/target/release/bundle/macos/Sworcery Español.app/Contents/MacOS"
            app_dir.mkdir(parents=True)
            (app_dir / "sworcery-patcher").write_bytes(b"MACHO_BIN")

            out_dir = root / "final-assets"
            assets = package_release_assets(
                "es",
                out_dir,
                tag="v1.0.0",
                target_os="macos",
                arch="arm64",
                patcher_dir=patcher_dir,
            )

            self.assertEqual([p.name for p in assets], ["Sworcery-ES-v1.0.0-macOS-arm64.zip"])
            with zipfile.ZipFile(assets[0], "r") as zf:
                self.assertTrue(any(name.endswith("MacOS/sworcery-patcher") for name in zf.namelist()))

    def test_packages_macos_universal_app_bundle_zip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            patcher_dir = root / "patcher"
            app_dir = (
                patcher_dir
                / "src-tauri/target/universal-apple-darwin/release/bundle/macos"
                / "Sworcery Português.app/Contents/MacOS"
            )
            app_dir.mkdir(parents=True)
            (app_dir / "sworcery-patcher").write_bytes(b"FAT_UNIVERSAL_BIN")

            out_dir = root / "final-assets"
            assets = package_release_assets(
                "pt",
                out_dir,
                tag="v1.0.0",
                target_os="macos",
                arch="universal",
                patcher_dir=patcher_dir,
            )

            self.assertEqual([p.name for p in assets], ["Sworcery-PT-v1.0.0-macOS-universal.zip"])
            with zipfile.ZipFile(assets[0], "r") as zf:
                self.assertTrue(any(name.endswith("MacOS/sworcery-patcher") for name in zf.namelist()))

    def test_missing_artifact_raises_validation_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValidationError):
                package_release_assets(
                    "es",
                    Path(tmp) / "out",
                    target_os="windows",
                    patcher_dir=Path(tmp) / "empty_patcher",
                )

    def test_generate_checksums_writes_sorted_sha256_and_skips_itself(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "b_file.zip").write_bytes(b"bravo")
            (d / "a_file.zip").write_bytes(b"alpha")

            out = generate_checksums(d)
            # Running a second time must not include SHA256SUMS.txt itself
            out = generate_checksums(d)

            lines = out.read_text(encoding="utf-8").splitlines()
            expected_a = hashlib.sha256(b"alpha").hexdigest()
            expected_b = hashlib.sha256(b"bravo").hexdigest()
            self.assertEqual(
                lines,
                [
                    f"{expected_a}  a_file.zip",
                    f"{expected_b}  b_file.zip",
                ],
            )


if __name__ == "__main__":
    unittest.main()
