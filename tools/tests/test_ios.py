from __future__ import annotations

import plistlib
import tempfile
import unittest
import zipfile
from pathlib import Path

from tools.ios import build_ios


class IosPipelineTests(unittest.TestCase):
    def _create_dummy_ipa(self, path: Path) -> None:
        plist_bytes = plistlib.dumps(
            {
                "CFBundleIdentifier": "com.capybaragames.sworcery",
                "UISupportedInterfaceOrientations": ["UIInterfaceOrientationLandscapeLeft"],
                "UISupportedDevices": ["iPad2,1"],
            }
        )
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("Payload/SwordAndSworcery-Uni.app/Info.plist", plist_bytes)
            zf.writestr("Payload/SwordAndSworcery-Uni.app/locales/dialog.tsv", "en")
            zf.writestr("Payload/SwordAndSworcery-Uni.app/locales/strings.tsv", "en")

    def test_build_ios_single_and_batch_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ipa_dir = root / "ipas"
            ipa_dir.mkdir()
            self._create_dummy_ipa(ipa_dir / "SworceryA.ipa")
            self._create_dummy_ipa(ipa_dir / "SworceryB.ipa")

            out_dir = root / "build_ios_es"
            outputs = build_ios(ipa_dir, "es", output_dir=out_dir)
            self.assertEqual(
                [p.name for p in outputs],
                ["SworceryA-es.ipa", "SworceryB-es.ipa"],
            )

            with zipfile.ZipFile(outputs[0], "r") as zf:
                names = set(zf.namelist())
                self.assertIn("Payload/SwordAndSworcery-Uni.app/fonts/conduit_itc_2x.fnt", names)
                self.assertIn("Payload/SwordAndSworcery-Uni.app/fonts/conduit_itc_4x.fnt", names)

                dialog_bytes = zf.read("Payload/SwordAndSworcery-Uni.app/locales/dialog.tsv")
                self.assertNotIn(b"\tLogos/DolbyDigital\t", dialog_bytes)
                self.assertNotIn(b"\tLogos/DigitalSurround\t", dialog_bytes)

                plist = plistlib.loads(zf.read("Payload/SwordAndSworcery-Uni.app/Info.plist"))
                self.assertTrue(plist["UIRequiresFullScreen"])
                self.assertEqual(
                    plist["UISupportedInterfaceOrientations"],
                    ["UIInterfaceOrientationPortrait"],
                )
                self.assertEqual(
                    plist["UISupportedInterfaceOrientations~ipad"],
                    ["UIInterfaceOrientationPortrait"],
                )
                self.assertNotIn("UISupportedDevices", plist)


if __name__ == "__main__":
    unittest.main()
