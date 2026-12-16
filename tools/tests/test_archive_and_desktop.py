from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from tools.archive import SevenZipArchive
from tools.catalog import parse_catalog, read_zip_locale_comment
from tools.cli import main as cli_main
from tools.desktop import build_desktop, build_patch_bundle
from tools.exceptions import ArchiveError, ValidationError


class ArchiveAndDesktopPipelineTests(unittest.TestCase):
    PASSWORD = "TestSecretPassword123"

    def test_archive_create_update_unpack_and_password_redaction(self) -> None:
        archive = SevenZipArchive()

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "src"
            (src / "locales").mkdir(parents=True)
            (src / "audio").mkdir(parents=True)
            (src / "locales/strings.tsv").write_text("PLAY\tPlay\n", encoding="utf-8")
            (src / "audio/music.ogg").write_bytes(b"OggS" * 64)

            dat_path = root / "sworcery.dat"
            archive.create_from_directory(src, dat_path, password=self.PASSWORD)
            self.assertTrue(dat_path.is_file())

            # Verify container is PKZIP + ZipCrypto (not 7z)
            tech_info = subprocess.run(
                [archive.binary, "l", "-slt", str(dat_path)],
                check=True,
                capture_output=True,
                text=True,
            ).stdout
            self.assertIn("Type = zip", tech_info)
            self.assertIn("ZipCrypto", tech_info)

            # Update only strings.tsv
            stage = root / "stage"
            (stage / "locales").mkdir(parents=True)
            (stage / "locales/strings.tsv").write_text("PLAY\tJugar\n", encoding="utf-8")
            archive.update(dat_path, stage, ["locales/strings.tsv"], password=self.PASSWORD)

            # Unpack and verify updated + untouched files
            unpacked = root / "unpacked"
            archive.unpack(dat_path, unpacked, password=self.PASSWORD)
            self.assertEqual(
                (unpacked / "locales/strings.tsv").read_text(encoding="utf-8"),
                "PLAY\tJugar\n",
            )
            self.assertEqual((unpacked / "audio/music.ogg").read_bytes(), b"OggS" * 64)

            # Wrong password must raise ArchiveError WITHOUT leaking the password string
            wrong_pw = "SuperSensitiveWrongPw999"
            with self.assertRaises(ArchiveError) as ctx:
                archive.unpack(dat_path, root / "bad_out", password=wrong_pw)
            self.assertNotIn(wrong_pw, str(ctx.exception))
            self.assertIn("-p***", str(ctx.exception))

            # Missing password raises ValidationError (both explicit "" and unset env var)
            with self.assertRaises(ValidationError):
                archive.unpack(dat_path, root / "no_pw_out", password="")
            with patch.dict(os.environ, {}, clear=True):
                with self.assertRaises(ValidationError):
                    archive.unpack(dat_path, root / "no_env_pw_out", password=None)

    def test_build_desktop_end_to_end_and_cli(self) -> None:
        archive = SevenZipArchive()

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            seed = root / "seed"
            (seed / "locales").mkdir(parents=True)
            (seed / "fonts").mkdir(parents=True)
            (seed / "locales/dialog.tsv").write_text("orig", encoding="utf-8")
            (seed / "locales/strings.tsv").write_text("orig", encoding="utf-8")
            (seed / "fonts/conduit_itc.fnt").write_text("orig1x", encoding="utf-8")
            (seed / "fonts/conduit_itc_ipad.fnt").write_text("orig4x", encoding="utf-8")
            (seed / "untouched.txt").write_text("keep_me", encoding="utf-8")

            base_dat = root / "base_sworcery.dat"
            archive.create_from_directory(seed, base_dat, password=self.PASSWORD)

            out_dir = root / "out_es"
            copy_dir = root / "tauri_assets"
            # Plant a stale file in out_dir to verify atomic cleanup
            out_dir.mkdir(parents=True)
            (out_dir / "stale.tmp").write_text("remove_me")

            result = build_desktop(
                base_dat,
                "es",
                password=self.PASSWORD,
                output_dir=out_dir,
                copy_to=copy_dir,
            )

            # Only sworcery.dat and sworcery.dat.cat exist in output_dir
            self.assertEqual(
                sorted(p.name for p in out_dir.iterdir()),
                ["sworcery.dat", "sworcery.dat.cat"],
            )
            self.assertTrue((copy_dir / "sworcery.dat").is_file())
            self.assertTrue((copy_dir / "sworcery.dat.cat").is_file())
            self.assertIn("fonts/conduit_itc_ipad.fnt", result.updated_files)
            self.assertEqual(read_zip_locale_comment(result.dat_path), "es")

            entries = parse_catalog(result.cat_path.read_bytes())
            self.assertEqual(len(entries), 5)

            # Verify CLI entrypoint returns 0 for Portuguese and creates manual zip with LEIA-ME.txt
            out_pt = root / "out_pt"
            manual_pt_zip = root / "Sworcery-PT-Manual.zip"
            rc = cli_main(
                [
                    "desktop",
                    str(base_dat),
                    "-l",
                    "pt",
                    "-p",
                    self.PASSWORD,
                    "-o",
                    str(out_pt),
                    "--manual-zip",
                    str(manual_pt_zip),
                ]
            )
            self.assertEqual(rc, 0)
            self.assertTrue((out_pt / "sworcery.dat").is_file())
            self.assertTrue((out_pt / "sworcery.dat.cat").is_file())
            self.assertEqual(read_zip_locale_comment(out_pt / "sworcery.dat"), "pt")
            self.assertTrue(manual_pt_zip.is_file())
            with zipfile.ZipFile(manual_pt_zip, "r") as zf:
                self.assertEqual(
                    sorted(zf.namelist()),
                    ["LEIA-ME.txt", "sworcery.dat", "sworcery.dat.cat"],
                )
                readme_txt = zf.read("LEIA-ME.txt").decode("utf-8")
                self.assertIn("Mostrar Conteúdo do Pacote", readme_txt)

    def test_build_patch_bundle_without_base_dat_and_cli(self) -> None:
        archive = SevenZipArchive()

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bundle_dir = root / "bundle_es"
            copy_dir = root / "tauri_assets"

            result = build_patch_bundle(
                "es",
                password=self.PASSWORD,
                output_dir=bundle_dir,
                copy_to=copy_dir,
            )

            self.assertTrue(result.bundle_path.is_file())
            self.assertTrue((copy_dir / "sworcery.patch.zip").is_file())
            self.assertEqual(read_zip_locale_comment(result.bundle_path), "es")
            self.assertIn("locales/dialog.tsv", result.staged_files)
            self.assertIn("locales/strings.tsv", result.staged_files)
            self.assertIn("fonts/conduit_itc.fnt", result.staged_files)
            self.assertIn("fonts/conduit_itc_ipad.fnt", result.staged_files)

            # Bundle should be tiny (< 250 KB) and decrypt cleanly with the password
            self.assertLess(result.bundle_path.stat().st_size, 250_000)
            unpacked = root / "unpacked_bundle"
            archive.unpack(result.bundle_path, unpacked, password=self.PASSWORD)
            self.assertTrue((unpacked / "locales/dialog.tsv").is_file())

            # CLI subcommand `patch-bundle` works end-to-end
            out_pt = root / "bundle_pt"
            rc = cli_main(
                [
                    "patch-bundle",
                    "-l",
                    "pt",
                    "-p",
                    self.PASSWORD,
                    "-o",
                    str(out_pt),
                ]
            )
            self.assertEqual(rc, 0)
            self.assertTrue((out_pt / "sworcery.patch.zip").is_file())
            self.assertEqual(read_zip_locale_comment(out_pt / "sworcery.patch.zip"), "pt")


if __name__ == "__main__":
    unittest.main()
