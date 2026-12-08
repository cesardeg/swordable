from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from tools.assets import stage_localization_assets
from tools.exceptions import ValidationError
from tools.ios_scp import resolve_mobile_font_sources
from tools.locales import (
    ALL_MOBILE_FONT_FILES,
    SUPPORTED_LOCALES,
    FontAsset,
    LocaleSpec,
    font_family,
    get_locale,
)


class LocalesAndAssetsTests(unittest.TestCase):
    def test_supported_locales_and_unknown_locale_error(self) -> None:
        self.assertEqual(set(SUPPORTED_LOCALES.keys()), {"es", "pt", "ru"})
        self.assertEqual(get_locale("es").directory, "spanish")
        self.assertEqual(get_locale("pt").directory, "portuguese")
        self.assertEqual(get_locale("ru").directory, "russian")

        with self.assertRaises(ValidationError):
            get_locale("xx")

    def test_font_family_maps_4x_to_ipad_on_desktop_and_skips_2x(self) -> None:
        fam = font_family("patched", "conduit_itc", include_textures=False)
        desk = [f.target_for("desktop") for f in fam if f.target_for("desktop")]
        mob = [f.target_for("mobile") for f in fam if f.target_for("mobile")]

        self.assertEqual(
            desk,
            ["fonts/conduit_itc.fnt", "fonts/conduit_itc_ipad.fnt"],
        )
        self.assertEqual(
            mob,
            [
                "fonts/conduit_itc.fnt",
                "fonts/conduit_itc_2x.fnt",
                "fonts/conduit_itc_4x.fnt",
            ],
        )

    def test_custom_locale_with_explicit_font_files_stages_properly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data_root = root / "data"
            (data_root / "locales" / "french").mkdir(parents=True)
            (data_root / "fonts" / "custom_fr").mkdir(parents=True)

            (data_root / "locales" / "french" / "dialog.tsv").write_text(
                "id\tportrait\ttext\n1\tLogos/capy\tBonjour\n",
                encoding="utf-8",
            )
            (data_root / "locales" / "french" / "strings.tsv").write_text(
                "key\tval\nPLAY\tJouer\n",
                encoding="utf-8",
            )
            (data_root / "fonts" / "custom_fr" / "fr_main.fnt").write_text("fnt1x")
            (data_root / "fonts" / "custom_fr" / "fr_hd.fnt").write_text("fnt4x")

            fr_spec = LocaleSpec(
                code="fr",
                directory="french",
                display_name="French",
                fonts=(
                    FontAsset(
                        source="custom_fr/fr_main.fnt",
                        desktop_target="fonts/conduit_itc.fnt",
                        mobile_target="fonts/conduit_itc.fnt",
                    ),
                    FontAsset(
                        source="custom_fr/fr_hd.fnt",
                        desktop_target="fonts/conduit_itc_ipad.fnt",
                        mobile_target="fonts/conduit_itc_4x.fnt",
                    ),
                ),
            )

            desk_stage = root / "stage_desk"
            staged_desk = stage_localization_assets(
                desk_stage, fr_spec, "desktop", data_root=data_root
            )
            self.assertEqual(
                staged_desk,
                [
                    "locales/dialog.tsv",
                    "locales/strings.tsv",
                    "fonts/conduit_itc.fnt",
                    "fonts/conduit_itc_ipad.fnt",
                ],
            )
            self.assertEqual(
                (desk_stage / "fonts/conduit_itc_ipad.fnt").read_text(),
                "fnt4x",
            )

    def test_missing_declared_font_raises_validation_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data_root = Path(tmp) / "data"
            (data_root / "locales" / "broken").mkdir(parents=True)
            (data_root / "locales" / "broken" / "dialog.tsv").write_text("a\tb\n")
            (data_root / "locales" / "broken" / "strings.tsv").write_text("a\tb\n")

            broken_spec = LocaleSpec(
                code="br",
                directory="broken",
                display_name="Broken",
                fonts=(
                    FontAsset(
                        source="patched/missing_font.fnt",
                        desktop_target="fonts/conduit_itc.fnt",
                    ),
                ),
            )

            with self.assertRaises(ValidationError):
                stage_localization_assets(
                    Path(tmp) / "out",
                    broken_spec,
                    "desktop",
                    data_root=data_root,
                )

    def test_resolve_mobile_font_sources_overlays_locale_fonts_on_optional_originals(self) -> None:
        self.assertEqual(len(ALL_MOBILE_FONT_FILES), 24)

        with tempfile.TemporaryDirectory() as tmp:
            data_root = Path(tmp) / "data"
            patched_dir = data_root / "fonts" / "patched"
            patched_dir.mkdir(parents=True)
            for fname in ("conduit_itc.fnt", "conduit_itc_2x.fnt", "conduit_itc_4x.fnt"):
                (patched_dir / fname).write_text("<font/>", encoding="utf-8")

            # 1. Clean clone / CI (no unpacked `fonts/original` directory): returns only locale's 3 fonts
            clean_map = resolve_mobile_font_sources(get_locale("es"), data_root=data_root)
            self.assertEqual(
                sorted(clean_map.keys()),
                ["conduit_itc.fnt", "conduit_itc_2x.fnt", "conduit_itc_4x.fnt"],
            )

            # 2. Local workspace with unpacked `fonts/original`: overlays `patched` atop all 24 originals
            orig_dir = data_root / "fonts" / "original"
            orig_dir.mkdir(parents=True)
            for fname in ALL_MOBILE_FONT_FILES:
                (orig_dir / fname).write_bytes(b"ORIG")

            full_map = resolve_mobile_font_sources(get_locale("es"), data_root=data_root)
            self.assertEqual(len(full_map), 24)
            self.assertEqual(full_map["conduit_itc_4x.fnt"].parent.name, "patched")
            self.assertEqual(full_map["arial_narrow_4x_0.png"].parent.name, "original")


if __name__ == "__main__":
    unittest.main()
