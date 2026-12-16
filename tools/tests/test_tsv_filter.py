from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from tools.tsv_filter import DROP_RULES, DropRule, copy_with_rules, filter_tsv


class TsvFilterTests(unittest.TestCase):
    SAMPLE_TSV = (
        b"id\tportrait\ttext\r\n"
        b"1\tLogos/capy\tCapybara Games\r\n"
        b"2\tLogos/DolbyDigital\tDolby notice\r\n"
        b"3\tLogos/DigitalSurround\tDTS notice\r\n"
        b"4\t\tLogos/DolbyDigital mentioned in text column stays\r\n"
    )

    def test_mobile_drops_dolby_and_dts_preserving_crlf(self) -> None:
        filtered, counts = filter_tsv(self.SAMPLE_TSV, DROP_RULES)
        self.assertEqual(sum(counts.values()), 2)
        self.assertNotIn(b"\tLogos/DolbyDigital\t", filtered)
        self.assertNotIn(b"\tLogos/DigitalSurround\t", filtered)
        self.assertIn(b"Logos/capy", filtered)
        self.assertIn(b"mentioned in text column stays\r\n", filtered)

    def test_desktop_keeps_all_rows_untouched(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "dialog.tsv"
            dst_desk = Path(tmp) / "desk_dialog.tsv"
            dst_mob = Path(tmp) / "mob_dialog.tsv"
            src.write_bytes(self.SAMPLE_TSV)

            removed_desk = copy_with_rules(src, dst_desk, "desktop", "dialog.tsv")
            removed_mob = copy_with_rules(src, dst_mob, "mobile", "dialog.tsv")

            self.assertEqual(removed_desk, 0)
            self.assertEqual(dst_desk.read_bytes(), self.SAMPLE_TSV)
            self.assertEqual(removed_mob, 2)

    def test_invalid_column_raises_value_error(self) -> None:
        bad_rule = DropRule(column="nonexistent", values=("x",))
        with self.assertRaises(ValueError):
            filter_tsv(self.SAMPLE_TSV, [bad_rule])


if __name__ == "__main__":
    unittest.main()
