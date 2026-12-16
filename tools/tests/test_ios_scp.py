from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.cli import main as cli_main
from tools.exceptions import MissingDependencyError, SworceryToolError, ValidationError
from tools.ios_scp import (
    BACKUP_DIR_NAME,
    SSH_PASSWORD_ENV_VAR,
    _build_app_probe_command,
    _sftp_quote,
    _validate_relative_bundle_path,
    deploy_ios_sftp,
    remove_ios_sftp,
    status_ios_sftp,
)
from tools.locales import ALL_MOBILE_FONT_FILES, EXTRA_LOCALES_ENV_VAR


def _snapshot_tree(root: Path) -> dict[str, tuple[bytes, int]]:
    return {
        p.relative_to(root).as_posix(): (p.read_bytes(), p.stat().st_mode)
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def _all_entries(root: Path) -> list[str]:
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*"))


def _execute_local_sftp_batch(batch_text: str) -> None:
    """Executes `mkdir` and `put` commands from an OpenSSH `sftp -b` batch file on local disk."""
    token_pattern = re.compile(r'"((?:\\.|[^"\\])*)"')
    for raw_line in batch_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        quoted_args = [
            m.group(1).replace('\\"', '"').replace("\\\\", "\\")
            for m in token_pattern.finditer(line)
        ]
        if line.startswith("mkdir "):
            Path(quoted_args[0]).mkdir(parents=True, exist_ok=True)
        elif line.startswith("put "):
            src, dst = Path(quoted_args[0]), Path(quoted_args[1])
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
        else:
            raise AssertionError(f"Unexpected SFTP batch command: {line!r}")


class IosScpTests(unittest.TestCase):
    def test_sftp_quote_and_relative_bundle_path_validation(self) -> None:
        self.assertEqual(_sftp_quote('/tmp/my "file"\\a.tsv'), '"/tmp/my \\"file\\"\\\\a.tsv"')
        with self.assertRaises(ValidationError):
            _sftp_quote("/tmp/bad\nline.tsv")

        self.assertEqual(_validate_relative_bundle_path("fonts/conduit_itc.fnt"), "fonts/conduit_itc.fnt")
        for unsafe in ("", "/etc/passwd", "../outside.tsv", "fonts/../secret", "locales/a\nb.tsv"):
            with self.assertRaises(ValidationError):
                _validate_relative_bundle_path(unsafe)

    def test_probe_command_handles_unmatched_globs_in_zsh_and_sh(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root_present = Path(tmp) / "containers"
            root_missing = Path(tmp) / "legacy_missing"
            expected_app = root_present / "C5B1D3A5-UUID" / "SwordAndSworcery-Uni.app"
            expected_app.mkdir(parents=True)

            probe_cmd = _build_app_probe_command(
                search_roots=(str(root_present), str(root_missing)),
            )
            self.assertTrue(probe_cmd.startswith("sh -c "))

            shells = [shutil.which(s) for s in ("sh", "zsh") if shutil.which(s)]
            for shell_bin in shells:
                assert shell_bin is not None
                res = subprocess.run(
                    [shell_bin, "-c", probe_cmd],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(res.returncode, 0, msg=f"{shell_bin} stderr: {res.stderr}")
                self.assertEqual(res.stdout.strip(), str(expected_app))

    def test_raises_missing_dependency_when_openssh_not_found(self) -> None:
        with patch("tools.ios_scp.shutil.which", return_value=None):
            with self.assertRaises(MissingDependencyError):
                deploy_ios_sftp("192.168.1.32", "es")

    def test_deploy_ios_sftp_stages_into_sibling_dir_and_commits_atomically(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data_root = Path(tmp) / "data"
            (data_root / "locales" / "spanish").mkdir(parents=True)
            (data_root / "fonts" / "latin").mkdir(parents=True)

            (data_root / "locales" / "spanish" / "dialog.tsv").write_text(
                "id\tuser\ticon\tportrait\tEnglish\n"
                "D1\tGirl\tico\tLogos/capy\tHola\n"
                "D2\tGirl\tico\tLogos/DolbyDigital\tDolby\n",
                encoding="utf-8",
            )
            (data_root / "locales" / "spanish" / "strings.tsv").write_text(
                "id\tEnglish\nPLAY\tJugar\n",
                encoding="utf-8",
            )
            for fname in ("conduit_itc.fnt", "conduit_itc_2x.fnt", "conduit_itc_4x.fnt"):
                (data_root / "fonts" / "latin" / fname).write_text("<font/>", encoding="utf-8")

            recorded_calls: list[tuple[list[str], dict[str, str], str]] = []

            def fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
                env = dict(kwargs.get("env", {}))  # type: ignore[arg-type]
                batch_content = ""
                if "-b" in cmd:
                    batch_path = Path(cmd[cmd.index("-b") + 1])
                    batch_content = batch_path.read_text(encoding="utf-8")
                    staged_dialog = batch_path.parent / "locales" / "dialog.tsv"
                    self.assertNotIn("Logos/DolbyDigital", staged_dialog.read_text(encoding="utf-8"))
                recorded_calls.append((cmd, env, batch_content))

                if cmd[0].endswith("ssh") and len(recorded_calls) == 1:
                    return subprocess.CompletedProcess(
                        cmd,
                        0,
                        stdout="/var/containers/Bundle/Application/UUID-1234/SwordAndSworcery-Uni.app\n",
                        stderr="",
                    )
                return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

            with (
                patch("tools.ios_scp.shutil.which", side_effect=lambda name: f"/usr/bin/{name}"),
                patch("tools.ios_scp.subprocess.run", side_effect=fake_run),
            ):
                deploy_ios_sftp(
                    "192.168.1.32",
                    "es",
                    port=2222,
                    username="root",
                    password="secret_ios_password",
                    data_root=data_root,
                )

            # 3 steps: 1) SSH discover, 2) SFTP staging upload, 3) SSH atomic commit.sh
            self.assertEqual(len(recorded_calls), 3)

            ssh_cmd, ssh_env, _ = recorded_calls[0]
            self.assertEqual(ssh_cmd[0], "/usr/bin/ssh")
            self.assertIn("2222", ssh_cmd)
            self.assertIn("HostKeyAlgorithms=+ssh-rsa", ssh_cmd)
            self.assertNotIn("secret_ios_password", " ".join(ssh_cmd))
            self.assertEqual(ssh_env["SSH_ASKPASS_REQUIRE"], "force")
            self.assertEqual(ssh_env["_SWORCERY_SSH_PASS"], "secret_ios_password")

            sftp_cmd, sftp_env, batch = recorded_calls[1]
            self.assertEqual(sftp_cmd[0], "/usr/bin/sftp")
            self.assertLess(sftp_cmd.index("BatchMode=no"), sftp_cmd.index("-b"))
            self.assertEqual(sftp_env["_SWORCERY_SSH_PASS"], "secret_ios_password")
            # Uploads target the sibling `.sworcery-l10n-staging.<id>` folder, NOT the live `.app`!
            self.assertIn("UUID-1234/.sworcery-l10n-staging.", batch)
            self.assertIn("/files/fonts/conduit_itc.fnt", batch)
            self.assertIn("/files/fonts/conduit_itc_2x.fnt", batch)
            self.assertIn("/files/fonts/conduit_itc_4x.fnt", batch)
            self.assertNotIn(".png", batch)
            self.assertIn("/files/locales/dialog.tsv", batch)
            self.assertIn("/files/locales/strings.tsv", batch)
            self.assertIn("/manifest.list", batch)
            self.assertIn("/commit.sh", batch)

            commit_cmd, _, _ = recorded_calls[2]
            self.assertEqual(commit_cmd[0], "/usr/bin/ssh")
            self.assertIn("commit.sh", commit_cmd[-1])

    def test_cross_locale_es_ru_es_and_full_remove_lifecycle_without_local_originals(self) -> None:
        """Executes the real POSIX `sh` backup/restore/atomic-commit scripts on a simulated iOS container."""
        sh_bin = shutil.which("sh")
        assert sh_bin is not None
        real_subprocess_run = subprocess.run

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # 1. Build client `data_root` with Spanish (`latin`: 3 .fnt only) and Russian (`cyrillic`:
            #    24 .fnt + _0.png files + an extra mod-only file), with NO `data/fonts/_original`!
            data_root = root / "client_data"
            (data_root / "locales" / "spanish").mkdir(parents=True)
            (data_root / "locales" / "_russian").mkdir(parents=True)
            (data_root / "fonts" / "latin").mkdir(parents=True)
            (data_root / "fonts" / "cyrillic").mkdir(parents=True)

            (data_root / "locales" / "spanish" / "dialog.tsv").write_text(
                "id\tuser\ticon\tportrait\tEnglish\nD1\tG\ti\tLogos/capy\tHola\n",
                encoding="utf-8",
            )
            (data_root / "locales" / "spanish" / "strings.tsv").write_text(
                "id\tEnglish\nPLAY\tJugar\n",
                encoding="utf-8",
            )
            for fname in ("conduit_itc.fnt", "conduit_itc_2x.fnt", "conduit_itc_4x.fnt"):
                (data_root / "fonts" / "latin" / fname).write_text(
                    f"ES_LATIN_{fname}", encoding="utf-8"
                )

            (data_root / "locales" / "_russian" / "dialog.tsv").write_text(
                "id\tuser\ticon\tportrait\tEnglish\nD1\tG\ti\tLogos/capy\tПривет\n",
                encoding="utf-8",
            )
            (data_root / "locales" / "_russian" / "strings.tsv").write_text(
                "id\tEnglish\nPLAY\tИграть\n",
                encoding="utf-8",
            )
            for fname in ALL_MOBILE_FONT_FILES:
                (data_root / "fonts" / "cyrillic" / fname).write_bytes(
                    f"RU_CYRILLIC_{fname}".encode("utf-8")
                )
            (data_root / "fonts" / "cyrillic" / "custom_extra.fnt").write_text(
                "RU_EXTRA_ADDED_FILE", encoding="utf-8"
            )

            # 2. Seed simulated remote iOS container `/var/.../UUID-DEVICE/SwordAndSworcery-Uni.app`
            device_container = root / "ios_device" / "UUID-DEVICE"
            device_app = device_container / "SwordAndSworcery-Uni.app"
            (device_app / "fonts").mkdir(parents=True)
            (device_app / "locales").mkdir(parents=True)
            (device_app / "SwordAndSworcery-Uni").write_bytes(b"\xcf\xfa\xed\xfeMACH_O_BIN")
            (device_container / "BundleMetadata.plist").write_bytes(b"PLIST_METADATA")

            for fname in ALL_MOBILE_FONT_FILES:
                f_path = device_app / "fonts" / fname
                f_path.write_bytes(f"VANILLA_ORIG_{fname}".encode("utf-8"))
            # Make one vanilla file read-only (0444) to prove atomic replace handles rootless modes
            (device_app / "fonts" / "conduit_itc.fnt").chmod(0o444)

            (device_app / "locales" / "dialog.tsv").write_text("VANILLA_EN_DIALOG\n", encoding="utf-8")
            (device_app / "locales" / "strings.tsv").write_text("VANILLA_EN_STRINGS\n", encoding="utf-8")

            initial_container_snapshot = _snapshot_tree(device_container)
            initial_container_entries = _all_entries(device_container)

            fail_next_sftp = False

            def simulated_openssh_run(
                cmd: list[str], **kwargs: object
            ) -> subprocess.CompletedProcess[str]:
                if cmd[0].endswith("sftp"):
                    if fail_next_sftp:
                        return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="Connection lost")
                    batch_path = Path(cmd[cmd.index("-b") + 1])
                    _execute_local_sftp_batch(batch_path.read_text(encoding="utf-8"))
                    return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

                # Execute the remote `sh -c '...'` command locally against `device_container`
                remote_cmd = cmd[-1]
                parsed_tokens = shlex.split(remote_cmd)
                self.assertEqual(parsed_tokens[:2], ["sh", "-c"])
                script_body = parsed_tokens[2]

                # Intercept app discovery probe to point at our simulated `device_app`
                if "SwordAndSworcery-Uni.app" in script_body and "for d in " in script_body:
                    return subprocess.CompletedProcess(
                        cmd, 0, stdout=f"{device_app}\n", stderr=""
                    )

                real = real_subprocess_run(
                    [sh_bin, "-c", script_body],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                return subprocess.CompletedProcess(cmd, real.returncode, real.stdout, real.stderr)

            extra_ru = json.dumps(
                {
                    "ru": {
                        "directory": "_russian",
                        "display_name": "Russian",
                        "font_preset": "cyrillic",
                        "fonts": [
                            {
                                "source": "cyrillic/custom_extra.fnt",
                                "mobile_target": "fonts/custom_extra.fnt",
                            }
                        ],
                        "strict_reference": False,
                    }
                }
            )

            with (
                patch.dict(os.environ, {EXTRA_LOCALES_ENV_VAR: extra_ru}),
                patch("tools.ios_scp.shutil.which", side_effect=lambda name: f"/usr/bin/{name}"),
                patch("tools.ios_scp.subprocess.run", side_effect=simulated_openssh_run),
            ):
                # A. Initial status: unpatched, and `--remove` refuses cleanly
                st0 = status_ios_sftp("192.168.1.50")
                self.assertFalse(st0.installed)
                self.assertIsNone(st0.installed_locale)
                with self.assertRaises(SworceryToolError) as rm_err:
                    remove_ios_sftp("192.168.1.50")
                self.assertIn("No active translation backup found", str(rm_err.exception))

                # B. Install Spanish (`es`: modifies only 5 files)
                deploy_ios_sftp("192.168.1.50", "es", data_root=data_root)
                st_es = status_ios_sftp("192.168.1.50")
                self.assertTrue(st_es.installed)
                self.assertEqual(st_es.installed_locale, "es")
                self.assertEqual(len(st_es.backed_up_files), 5)
                self.assertEqual(len(st_es.added_files), 0)
                self.assertEqual(
                    (device_app / "fonts" / "conduit_itc.fnt").read_text(encoding="utf-8"),
                    "ES_LATIN_conduit_itc.fnt",
                )
                # Ensure world-readable permission (a+r) was enforced despite 0444 initial mode
                self.assertTrue((device_app / "fonts" / "conduit_itc.fnt").stat().st_mode & 0o004)
                # Untouched PNGs remain vanilla
                self.assertEqual(
                    (device_app / "fonts" / "conduit_itc_0.png").read_bytes(),
                    b"VANILLA_ORIG_conduit_itc_0.png",
                )

                # C. Cross-install Russian (`es` -> `ru`: 26 modified + 1 added = 27 files)
                deploy_ios_sftp("192.168.1.50", "ru", data_root=data_root)
                st_ru = status_ios_sftp("192.168.1.50")
                self.assertTrue(st_ru.installed)
                self.assertEqual(st_ru.installed_locale, "ru")
                self.assertEqual(len(st_ru.backed_up_files), 26)
                self.assertEqual(st_ru.added_files, ("fonts/custom_extra.fnt",))
                self.assertEqual(
                    (device_app / "fonts" / "arial_narrow_4x_0.png").read_bytes(),
                    b"RU_CYRILLIC_arial_narrow_4x_0.png",
                )
                self.assertTrue((device_app / "fonts" / "custom_extra.fnt").is_file())
                # Crucial: `.sworcery-l10n-backup` must hold VANILLA conduit_itc.fnt, NOT Spanish!
                self.assertEqual(
                    (
                        device_container
                        / BACKUP_DIR_NAME
                        / "files"
                        / "fonts"
                        / "conduit_itc.fnt"
                    ).read_bytes(),
                    b"VANILLA_ORIG_conduit_itc.fnt",
                )

                # D. Cross-install back to Spanish (`ru` -> `es` with NO `_original` folder!):
                #    Must first restore all 26 vanilla assets (including all PNGs & arial_narrow*)
                #    and remove `custom_extra.fnt`, then back up ONLY the 5 `es` files!
                deploy_ios_sftp("192.168.1.50", "es", data_root=data_root)
                st_es2 = status_ios_sftp("192.168.1.50")
                self.assertTrue(st_es2.installed)
                self.assertEqual(st_es2.installed_locale, "es")
                self.assertEqual(len(st_es2.backed_up_files), 5)
                self.assertEqual(st_es2.added_files, ())
                self.assertFalse((device_app / "fonts" / "custom_extra.fnt").exists())
                # Cyrillic PNGs & arial_narrow* are completely restored to original vanilla!
                self.assertEqual(
                    (device_app / "fonts" / "arial_narrow_4x_0.png").read_bytes(),
                    b"VANILLA_ORIG_arial_narrow_4x_0.png",
                )
                self.assertEqual(
                    (device_app / "fonts" / "arial_narrow.fnt").read_bytes(),
                    b"VANILLA_ORIG_arial_narrow.fnt",
                )
                # While Spanish conduit_itc & TSVs are active!
                self.assertEqual(
                    (device_app / "fonts" / "conduit_itc_4x.fnt").read_text(encoding="utf-8"),
                    "ES_LATIN_conduit_itc_4x.fnt",
                )

                # E. Mid-transfer SFTP failure leaves live app & active backup completely untouched
                fail_next_sftp = True
                with self.assertRaises(SworceryToolError):
                    deploy_ios_sftp("192.168.1.50", "ru", data_root=data_root)
                fail_next_sftp = False
                self.assertEqual(status_ios_sftp("192.168.1.50").installed_locale, "es")
                self.assertEqual(
                    (device_app / "fonts" / "conduit_itc.fnt").read_text(encoding="utf-8"),
                    "ES_LATIN_conduit_itc.fnt",
                )

                # F. Simulate interrupted backup rotation (`.sworcery-l10n-backup.prev` left on disk)
                #    and remove translation via CLI (`ios-scp <host> --remove`)
                os.rename(
                    device_container / BACKUP_DIR_NAME,
                    device_container / f"{BACKUP_DIR_NAME}.prev",
                )
                self.assertEqual(cli_main(["ios-scp", "192.168.1.50", "--status"]), 0)
                self.assertEqual(cli_main(["ios-scp", "192.168.1.50", "--remove"]), 0)

                # G. Device container & `.app` bundle are 100% byte-for-byte identical to initial vanilla!
                self.assertFalse(status_ios_sftp("192.168.1.50").installed)
                self.assertEqual(_all_entries(device_container), initial_container_entries)
                self.assertEqual(_snapshot_tree(device_container), initial_container_snapshot)

    def test_deploy_ios_sftp_errors_when_remote_app_not_found(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data_root = Path(tmp) / "data"
            (data_root / "locales" / "spanish").mkdir(parents=True)
            (data_root / "fonts" / "latin").mkdir(parents=True)
            (data_root / "locales" / "spanish" / "dialog.tsv").write_text(
                "id\tuser\ticon\tportrait\tEnglish\nD1\tG\ti\tLogos/capy\tHola\n",
                encoding="utf-8",
            )
            (data_root / "locales" / "spanish" / "strings.tsv").write_text(
                "id\tEnglish\nPLAY\tJugar\n",
                encoding="utf-8",
            )
            for fname in ("conduit_itc.fnt", "conduit_itc_2x.fnt", "conduit_itc_4x.fnt"):
                (data_root / "fonts" / "latin" / fname).write_text("<font/>", encoding="utf-8")

            empty_probe = subprocess.CompletedProcess(["/usr/bin/ssh"], 0, stdout="", stderr="")
            with (
                patch("tools.ios_scp.shutil.which", side_effect=lambda name: f"/usr/bin/{name}"),
                patch("tools.ios_scp.subprocess.run", return_value=empty_probe),
            ):
                with self.assertRaises(SworceryToolError) as ctx:
                    deploy_ios_sftp("192.168.1.32", "es", data_root=data_root)
                self.assertIn("Could not locate SwordAndSworcery-Uni.app", str(ctx.exception))

    def test_deploy_ios_sftp_reads_password_from_env_and_omits_askpass_when_unset(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data_root = Path(tmp) / "data"
            (data_root / "locales" / "spanish").mkdir(parents=True)
            (data_root / "fonts" / "latin").mkdir(parents=True)
            (data_root / "locales" / "spanish" / "dialog.tsv").write_text(
                "id\tuser\ticon\tportrait\tEnglish\nD1\tGirl\tico\tLogos/capy\tHola\n",
                encoding="utf-8",
            )
            (data_root / "locales" / "spanish" / "strings.tsv").write_text(
                "id\tEnglish\nPLAY\tJugar\n",
                encoding="utf-8",
            )
            for fname in ("conduit_itc.fnt", "conduit_itc_2x.fnt", "conduit_itc_4x.fnt"):
                (data_root / "fonts" / "latin" / fname).write_text("<font/>", encoding="utf-8")

            captured_kwargs: list[dict[str, object]] = []

            def fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
                captured_kwargs.append(kwargs)
                if cmd[0].endswith("ssh"):
                    return subprocess.CompletedProcess(
                        cmd,
                        0,
                        stdout="/var/containers/Bundle/Application/UUID/SwordAndSworcery-Uni.app\n",
                        stderr="",
                    )
                return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

            # 1. Password unset in both args and env -> no SSH_ASKPASS, no start_new_session
            with (
                patch.dict(os.environ, {}, clear=False),
                patch("tools.ios_scp.shutil.which", side_effect=lambda name: f"/usr/bin/{name}"),
                patch("tools.ios_scp.subprocess.run", side_effect=fake_run),
            ):
                for key in (
                    SSH_PASSWORD_ENV_VAR,
                    "SSH_ASKPASS",
                    "SSH_ASKPASS_REQUIRE",
                    "_SWORCERY_SSH_PASS",
                ):
                    os.environ.pop(key, None)
                deploy_ios_sftp("192.168.1.32", "es", data_root=data_root)
                first_env = captured_kwargs[0]["env"]
                assert isinstance(first_env, dict)
                self.assertNotIn("SSH_ASKPASS_REQUIRE", first_env)
                self.assertNotIn("_SWORCERY_SSH_PASS", first_env)
                self.assertNotIn("start_new_session", captured_kwargs[0])

            # 2. Password provided via SWORCERY_SSH_PASSWORD -> uses SSH_ASKPASS
            captured_kwargs.clear()
            with (
                patch.dict(os.environ, {SSH_PASSWORD_ENV_VAR: "env_secret"}, clear=False),
                patch("tools.ios_scp.shutil.which", side_effect=lambda name: f"/usr/bin/{name}"),
                patch("tools.ios_scp.subprocess.run", side_effect=fake_run),
            ):
                deploy_ios_sftp("192.168.1.32", "es", data_root=data_root)
                first_env = captured_kwargs[0]["env"]
                assert isinstance(first_env, dict)
                self.assertEqual(first_env["SSH_ASKPASS_REQUIRE"], "force")
                self.assertEqual(first_env["_SWORCERY_SSH_PASS"], "env_secret")


if __name__ == "__main__":
    unittest.main()
