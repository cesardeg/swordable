from __future__ import annotations

import tempfile
import unittest
import zipfile
from io import BytesIO
from pathlib import Path

from tools.catalog import (
    build_catalog_bytes,
    build_catalog_from_file,
    parse_catalog,
    read_zip_locale_comment,
    read_zip_patch_metadata,
    set_zip_locale_comment,
)
from tools.exceptions import ArchiveError, ValidationError
from tools.locales import PROJECT_ROOT


class CatalogTests(unittest.TestCase):
    def test_builds_and_parses_catalog_with_lowercased_paths(self) -> None:
        buf = BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("Locales/Dialog.tsv", b"hello")
            zf.writestr("Fonts/Conduit_ITC.fnt", b"world")

        dat_bytes = buf.getvalue()
        cat_bytes = build_catalog_bytes(dat_bytes)
        entries = parse_catalog(cat_bytes)

        self.assertEqual([e.path for e in entries], ["locales/dialog.tsv", "fonts/conduit_itc.fnt"])
        self.assertEqual([e.index for e in entries], [0, 1])
        for entry in entries:
            self.assertEqual(dat_bytes[entry.header_offset : entry.header_offset + 4], b"PK\x01\x02")

    def test_rejects_non_zip_bytes(self) -> None:
        with self.assertRaises(ArchiveError):
            build_catalog_bytes(b"7z\xbc\xaf\x27\x1cnot_a_zip_archive")

    def test_matches_vanilla_cat_byte_for_byte_when_present(self) -> None:
        vanilla_dat = PROJECT_ROOT / "sworcery.dat"
        vanilla_cat = PROJECT_ROOT / "sworcery.dat.cat"
        if not (vanilla_dat.is_file() and vanilla_cat.is_file()):
            self.skipTest("Vanilla sworcery.dat / sworcery.dat.cat not present in repo root")

        generated = build_catalog_bytes(vanilla_dat.read_bytes())
        expected = vanilla_cat.read_bytes()
        self.assertEqual(generated, expected)


    def test_stamps_and_reads_locale_eocd_comment_without_altering_catalog(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            zip_path = Path(tmp) / "sworcery.dat"
            with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
                zf.writestr("locales/dialog.tsv", b"hola")
                zf.writestr("fonts/conduit_itc.fnt", b"font")

            cat_before = build_catalog_bytes(zip_path.read_bytes())
            self.assertIsNone(read_zip_locale_comment(zip_path))

            set_zip_locale_comment(zip_path, "ES")
            self.assertEqual(read_zip_locale_comment(zip_path), "es")
            self.assertEqual(build_catalog_bytes(zip_path.read_bytes()), cat_before)

            set_zip_locale_comment(zip_path, "pt")
            self.assertEqual(read_zip_locale_comment(zip_path), "pt")
            self.assertEqual(read_zip_patch_metadata(zip_path), ("pt", None))
            self.assertEqual(build_catalog_bytes(zip_path.read_bytes()), cat_before)
            self.assertEqual(build_catalog_from_file(zip_path), cat_before)

            set_zip_locale_comment(zip_path, "es", version="v1.2.3")
            self.assertEqual(read_zip_locale_comment(zip_path), "es")
            self.assertEqual(read_zip_patch_metadata(zip_path), ("es", "1.2.3"))
            self.assertEqual(build_catalog_bytes(zip_path.read_bytes()), cat_before)

            with self.assertRaises(ValidationError):
                set_zip_locale_comment(zip_path, "es", version="1.0;bad")

            # Embedded `PK\x05\x06` bytes inside a ZIP comment must not confuse EOCD detection
            with zipfile.ZipFile(zip_path, "a") as zf:
                zf.comment = b"prefix PK\x05\x06 fake signature inside comment"
            self.assertEqual(build_catalog_bytes(zip_path.read_bytes()), cat_before)
            self.assertEqual(build_catalog_from_file(zip_path), cat_before)

            with self.assertRaises(ValidationError):
                set_zip_locale_comment(zip_path, "   ")


if __name__ == "__main__":
    unittest.main()
