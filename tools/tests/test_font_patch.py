from __future__ import annotations

import importlib.util
import io
import tempfile
import unittest
import xml.etree.ElementTree as ET
from contextlib import redirect_stderr
from pathlib import Path

from tools.locales import DATA_DIR


def _load_latin_patch_module():
    script_path = DATA_DIR / "fonts" / "latin" / "patch.py"
    spec = importlib.util.spec_from_file_location("latin_font_patch", script_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class LatinFontPatchScriptTests(unittest.TestCase):
    def test_cli_validates_argument_count_without_index_error(self) -> None:
        mod = _load_latin_patch_module()

        for bad_args in ([], ["only_one_arg.fnt"], ["a.fnt", "b.fnt", "extra.fnt"]):
            stderr = io.StringIO()
            with redirect_stderr(stderr):
                rc = mod.main(bad_args)
            self.assertEqual(rc, 1)
            self.assertIn("Usage:", stderr.getvalue())

    def test_remaps_uppercase_glyph_coordinates_onto_lowercase_once_in_utf8(self) -> None:
        mod = _load_latin_patch_module()

        sample_xml = """<?xml version='1.0' encoding='utf-8'?>
<font>
  <chars count="7">
    <char id="65" x="10" y="20" width="8" height="14" xadvance="7" />
    <char id="97" x="1" y="2" width="5" height="9" xadvance="5" />
    <char id="193" x="53" y="0" width="8" height="14" xadvance="7" />
    <char id="225" x="20" y="45" width="6" height="11" xadvance="6" />
    <char id="376" x="80" y="12" width="9" height="14" xadvance="8" />
    <char id="255" x="30" y="40" width="6" height="11" xadvance="6" />
    <char id="1040" x="90" y="15" width="9" height="14" xadvance="8" />
    <char id="1072" x="35" y="42" width="6" height="10" xadvance="6" />
  </chars>
</font>
"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "in.fnt"
            dst = root / "out.fnt"
            src.write_text(sample_xml, encoding="utf-8")

            self.assertEqual(mod.main([str(src), str(dst)]), 0)
            self.assertTrue(dst.is_file())

            parsed = ET.parse(dst).getroot()
            chars = {
                int(el.attrib["id"]): el.attrib
                for el in parsed.findall("./chars/char")
            }
            # Lowercase 'a' (97), 'á' (225), 'ÿ' (255), and 'а' (1072) inherit uppercase metrics while keeping their own id
            for upper_id, lower_id in ((65, 97), (193, 225), (376, 255), (1040, 1072)):
                expected = dict(chars[upper_id])
                expected["id"] = str(lower_id)
                self.assertEqual(chars[lower_id], expected)

    def test_rejects_malformed_fnt_missing_chars_element(self) -> None:
        mod = _load_latin_patch_module()

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bad = root / "bad.fnt"
            out = root / "out.fnt"
            bad.write_text("<font><info face='Test'/></font>", encoding="utf-8")

            stderr = io.StringIO()
            with redirect_stderr(stderr):
                rc = mod.main([str(bad), str(out)])
            self.assertEqual(rc, 1)
            self.assertIn("missing <chars>", stderr.getvalue())
            self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
