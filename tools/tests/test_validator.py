from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from tools.exceptions import ValidationError
from tools.locales import SUPPORTED_LOCALES, FontAsset, LocaleSpec
from tools.validator import validate_locale, validate_locales


class ValidatorTests(unittest.TestCase):
    def _setup_minimal_data_root(self, root: Path) -> tuple[Path, LocaleSpec]:
        data_root = root / "data"
        (data_root / "locales" / "english").mkdir(parents=True)
        (data_root / "locales" / "testlang").mkdir(parents=True)
        (data_root / "fonts" / "original").mkdir(parents=True)
        (data_root / "fonts" / "custom").mkdir(parents=True)

        # Minimal .fnt declaring ASCII 32..126 + '¡' (161) + 'á' (225)
        chars = [f'<char id="{cp}" />' for cp in list(range(32, 127)) + [161, 225]]
        fnt_xml = "<font><chars>\n" + "\n".join(chars) + "\n</chars></font>\n"
        (data_root / "fonts" / "custom" / "conduit_itc.fnt").write_text(fnt_xml, encoding="utf-8")

        (data_root / "locales" / "english" / "strings.tsv").write_text(
            "id\tEnglish\tJapanese\nPLAY\tPlay\t\nSPEC\tTest €\t\n",
            encoding="utf-8",
        )
        (data_root / "locales" / "english" / "dialog.tsv").write_text(
            "id\tuser\ticon\tportrait\tEnglish\tJapanese\n"
            "D1\tGirl\tico\tLogos/capy\tHello world\t\n",
            encoding="utf-8",
        )

        (data_root / "locales" / "testlang" / "strings.tsv").write_text(
            "id\tEnglish\tJapanese\nPLAY\t¡Jugá!\t\nSPEC\tPrueba €\t\n",
            encoding="utf-8",
        )
        (data_root / "locales" / "testlang" / "dialog.tsv").write_text(
            "id\tuser\ticon\tportrait\tEnglish\tJapanese\n"
            "D1\tGirl\tico\tLogos/capy\tHola\t\n",
            encoding="utf-8",
        )

        spec = LocaleSpec(
            code="tl",
            directory="testlang",
            display_name="TestLang",
            fonts=(
                FontAsset(
                    source="custom/conduit_itc.fnt",
                    desktop_target="fonts/conduit_itc.fnt",
                    mobile_target="fonts/conduit_itc.fnt",
                ),
            ),
        )
        return data_root, spec

    def test_real_repository_locales_pass_validation(self) -> None:
        validate_locales(sorted(SUPPORTED_LOCALES))

    def test_valid_minimal_locale_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data_root, spec = self._setup_minimal_data_root(Path(tmp))
            self.assertEqual(validate_locale(spec, data_root=data_root), [])

    def test_catches_bom_stray_tabs_and_invalid_utf8(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data_root, spec = self._setup_minimal_data_root(Path(tmp))
            strings_path = data_root / "locales" / "testlang" / "strings.tsv"

            # 1. UTF-8 BOM + stray tab on line 2
            strings_path.write_bytes(
                b"\xef\xbb\xbfid\tEnglish\tJapanese\nPLAY\textra\ttab\there\nSPEC\tOk\t\n"
            )
            errs = validate_locale(spec, data_root=data_root)
            self.assertTrue(any("BOM" in e for e in errs))
            self.assertTrue(any("expected 3 tab-separated columns, found 4" in e for e in errs))

            # 2. Invalid UTF-8 bytes
            strings_path.write_bytes(b"id\tEnglish\tJapanese\nPLAY\t\xff\xfe\t\n")
            errs_utf8 = validate_locale(spec, data_root=data_root)
            self.assertTrue(any("invalid UTF-8" in e for e in errs_utf8))

    def test_catches_metadata_mismatch_empty_translation_quotes_and_missing_glyph(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data_root, spec = self._setup_minimal_data_root(Path(tmp))

            # Break portrait metadata, leave translation empty, and put unbalanced quote + smart quote “
            (data_root / "locales" / "testlang" / "dialog.tsv").write_text(
                "id\tuser\ticon\tportrait\tEnglish\tJapanese\n"
                'D1\tGirl\tico\tLogos/TYPO\t"Unclosed “quote\t\n',
                encoding="utf-8",
            )
            (data_root / "locales" / "testlang" / "strings.tsv").write_text(
                "id\tEnglish\tJapanese\nPLAY\t   \t\nWRONG_ID\tPrueba €\t\n",
                encoding="utf-8",
            )

            errs = validate_locale(spec, data_root=data_root)
            joined = "\n".join(errs)
            self.assertIn("column 'portrait' mismatch", joined)
            self.assertIn("unbalanced CSV double quotes", joined)
            self.assertIn("U+201C", joined)  # smart quote '“' missing from .fnt
            self.assertIn("translation for 'PLAY' is empty", joined)
            self.assertIn("column 'id' mismatch", joined)

    def test_catches_glyph_missing_from_single_dpi_scale_or_desktop_target(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data_root, _ = self._setup_minimal_data_root(Path(tmp))
            # 1x font has 'á' (225), but 4x/_ipad font omits 'á' (225)
            hd_chars = [f'<char id="{cp}" />' for cp in list(range(32, 127)) + [161]]
            hd_xml = "<font><chars>\n" + "\n".join(hd_chars) + "\n</chars></font>\n"
            (data_root / "fonts" / "custom" / "conduit_itc_4x.fnt").write_text(
                hd_xml, encoding="utf-8"
            )

            multi_scale_spec = LocaleSpec(
                code="tl",
                directory="testlang",
                display_name="TestLang",
                fonts=(
                    FontAsset(
                        source="custom/conduit_itc.fnt",
                        desktop_target="fonts/conduit_itc.fnt",
                        mobile_target="fonts/conduit_itc.fnt",
                    ),
                    FontAsset(
                        source="custom/conduit_itc_4x.fnt",
                        desktop_target="fonts/conduit_itc_ipad.fnt",
                        mobile_target="fonts/conduit_itc_4x.fnt",
                    ),
                ),
            )

            errs = validate_locale(multi_scale_spec, data_root=data_root)
            joined = "\n".join(errs)
            self.assertIn("U+00E1", joined)
            self.assertIn("desktop:conduit_itc_ipad.fnt", joined)
            self.assertIn("mobile:conduit_itc_4x.fnt", joined)

    def test_validate_locales_raises_on_unknown_code(self) -> None:
        with self.assertRaises(ValidationError):
            validate_locales(["nonexistent"])


if __name__ == "__main__":
    unittest.main()
