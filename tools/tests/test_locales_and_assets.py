from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.assets import stage_localization_assets
from tools.cli import build_parser, main as cli_main
from tools.exceptions import ValidationError
from tools.ios_scp import resolve_mobile_font_sources
from tools.locales import (
    ALL_MOBILE_FONT_FILES,
    CYRILLIC_FONTS,
    EXTRA_LOCALES_ENV_VAR,
    SUPPORTED_LOCALES,
    FontAsset,
    LocaleSpec,
    font_family,
    get_locale,
    get_supported_locales,
    load_extra_locales,
)


class LocalesAndAssetsTests(unittest.TestCase):
    def test_supported_locales_and_unknown_locale_error(self) -> None:
        self.assertEqual(set(SUPPORTED_LOCALES.keys()), {"es", "pt"})
        self.assertEqual(get_locale("es").directory, "spanish")
        self.assertEqual(get_locale("pt").directory, "portuguese")

        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop(EXTRA_LOCALES_ENV_VAR, None)
            with self.assertRaises(ValidationError) as ctx:
                get_locale("xx")
            self.assertIn(EXTRA_LOCALES_ENV_VAR, str(ctx.exception))

    def test_extra_locales_loaded_from_inline_json_and_file_env_var(self) -> None:
        inline_cfg = json.dumps(
            {
                "xx": {
                    "directory": "_custom_xx",
                    "display_name": "Custom XX",
                    "font_preset": "cyrillic",
                    "strict_reference": False,
                }
            }
        )
        with patch.dict(os.environ, {EXTRA_LOCALES_ENV_VAR: inline_cfg}):
            all_locs = get_supported_locales()
            self.assertIn("xx", all_locs)
            spec = get_locale("xx")
            self.assertEqual(spec.directory, "_custom_xx")
            self.assertEqual(spec.display_name, "Custom XX")
            self.assertEqual(spec.fonts, CYRILLIC_FONTS)
            self.assertFalse(spec.strict_reference)

            # CLI parser picks up dynamic extra locales automatically
            parsed = build_parser().parse_args(["patch-bundle", "-l", "xx"])
            self.assertEqual(parsed.locale, "xx")

        # File path form
        with tempfile.TemporaryDirectory() as tmp:
            cfg_file = Path(tmp) / "_locales.json"
            cfg_file.write_text(
                json.dumps(
                    {
                        "yy": {
                            "directory": "_custom_yy",
                            "font_preset": "latin",
                        }
                    }
                ),
                encoding="utf-8",
            )
            with patch.dict(os.environ, {EXTRA_LOCALES_ENV_VAR: str(cfg_file)}):
                self.assertEqual(get_locale("yy").directory, "_custom_yy")
                self.assertEqual(get_locale("yy").display_name, "YY")
                self.assertTrue(get_locale("yy").strict_reference)

        # Invalid JSON returns exit code 1 cleanly via CLI entrypoint
        with patch.dict(os.environ, {EXTRA_LOCALES_ENV_VAR: "{bad json"}):
            with self.assertRaises(ValidationError):
                get_supported_locales()
            self.assertEqual(cli_main(["validate"]), 1)

        # Repository template `data/locales/locales.example.json` parses cleanly and skips `_comment`
        with patch.dict(
            os.environ, {EXTRA_LOCALES_ENV_VAR: "data/locales/locales.example.json"}
        ):
            example_locales = get_supported_locales()
            self.assertIn("fr", example_locales)
            self.assertIn("uk", example_locales)
            self.assertNotIn("_comment", example_locales)

    def test_extra_locales_auto_loaded_from_default_file_and_overridden_by_env(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            default_file = Path(tmp) / "_locales.json"

            # Empty file is ignored gracefully
            default_file.write_text("   \n", encoding="utf-8")
            with patch.dict(os.environ, {}, clear=False):
                os.environ.pop(EXTRA_LOCALES_ENV_VAR, None)
                self.assertEqual(load_extra_locales(default_file=default_file), {})

            # Non-empty _locales.json auto-loads when SWORCERY_EXTRA_LOCALES is unset
            default_file.write_text(
                json.dumps(
                    {
                        "_comment": "ignored",
                        "ru": {
                            "directory": "_russian",
                            "display_name": "Russian",
                            "font_preset": "cyrillic",
                            "strict_reference": False,
                        },
                    }
                ),
                encoding="utf-8",
            )
            with patch.dict(os.environ, {}, clear=False):
                os.environ.pop(EXTRA_LOCALES_ENV_VAR, None)
                with patch("tools.locales.DEFAULT_EXTRA_LOCALES_FILE", default_file):
                    self.assertIn("ru", get_supported_locales())
                    ru_spec = get_locale("ru")
                    self.assertEqual(ru_spec.directory, "_russian")
                    self.assertEqual(ru_spec.fonts, CYRILLIC_FONTS)

            # Explicit SWORCERY_EXTRA_LOCALES overrides default _locales.json
            with patch.dict(
                os.environ,
                {EXTRA_LOCALES_ENV_VAR: json.dumps({"zz": {"directory": "_zz"}})},
            ):
                with patch("tools.locales.DEFAULT_EXTRA_LOCALES_FILE", default_file):
                    locs = get_supported_locales()
                    self.assertIn("zz", locs)
                    self.assertNotIn("ru", locs)

    def test_font_family_maps_4x_to_ipad_on_desktop_and_skips_2x(self) -> None:
        fam = font_family("latin", "conduit_itc", include_textures=False)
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

    def test_resolve_mobile_font_sources_only_includes_locale_fonts_by_default(self) -> None:
        self.assertEqual(len(ALL_MOBILE_FONT_FILES), 24)

        with tempfile.TemporaryDirectory() as tmp:
            data_root = Path(tmp) / "data"
            latin_dir = data_root / "fonts" / "latin"
            latin_dir.mkdir(parents=True)
            for fname in ("conduit_itc.fnt", "conduit_itc_2x.fnt", "conduit_itc_4x.fnt"):
                (latin_dir / fname).write_text("<font/>", encoding="utf-8")

            # Local workspace with unpacked `fonts/_original`
            orig_dir = data_root / "fonts" / "_original"
            orig_dir.mkdir(parents=True)
            for fname in ALL_MOBILE_FONT_FILES:
                (orig_dir / fname).write_bytes(b"ORIG")

            # 1. Default (`include_originals=False`): returns ONLY the locale's 3 .fnt files (no PNGs)
            default_map = resolve_mobile_font_sources(get_locale("es"), data_root=data_root)
            self.assertEqual(
                sorted(default_map.keys()),
                ["conduit_itc.fnt", "conduit_itc_2x.fnt", "conduit_itc_4x.fnt"],
            )

            # 2. Opt-in (`include_originals=True`): overlays `latin` atop all 24 originals
            full_map = resolve_mobile_font_sources(
                get_locale("es"), data_root=data_root, include_originals=True
            )
            self.assertEqual(len(full_map), 24)
            self.assertEqual(full_map["conduit_itc_4x.fnt"].parent.name, "latin")
            self.assertEqual(full_map["arial_narrow_4x_0.png"].parent.name, "_original")


if __name__ == "__main__":
    unittest.main()
