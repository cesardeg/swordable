from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.exceptions import MissingDependencyError, SworceryToolError
from tools.ios_scp import (
    SSH_PASSWORD_ENV_VAR,
    _build_app_probe_command,
    _sftp_quote,
    deploy_ios_sftp,
)


class IosScpTests(unittest.TestCase):
    def test_sftp_quote_escapes_backslashes_and_quotes(self) -> None:
        self.assertEqual(_sftp_quote('/tmp/my "file"\\a.tsv'), '"/tmp/my \\"file\\"\\\\a.tsv"')

    def test_probe_command_handles_unmatched_globs_in_zsh_and_sh(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root_present = Path(tmp) / "containers"
            root_missing = Path(tmp) / "legacy_missing"
            expected_app = root_present / "C5B1D3A5-UUID" / "SwordAndSworcery-Uni.app"
            expected_app.mkdir(parents=True)

            probe_cmd = _build_app_probe_command(
                search_roots=(str(root_present), str(root_missing)),
            )
            self.assertTrue(probe_cmd.startswith("sh -c '"))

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

    def test_deploy_ios_sftp_discovers_app_and_batches_uploads_via_openssh(self) -> None:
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
            # Even when vanilla `_original` PNGs exist locally, default deploy must NOT upload them
            (data_root / "fonts" / "_original").mkdir(parents=True)
            (data_root / "fonts" / "_original" / "conduit_itc_0.png").write_bytes(b"PNG")
            (data_root / "fonts" / "_original" / "arial_narrow_4x_0.png").write_bytes(b"PNG")

            recorded_calls: list[tuple[list[str], dict[str, str], str]] = []

            def fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
                env = dict(kwargs.get("env", {}))  # type: ignore[arg-type]
                batch_content = ""
                if "-b" in cmd:
                    batch_path = Path(cmd[cmd.index("-b") + 1])
                    batch_content = batch_path.read_text(encoding="utf-8")
                    # Verify mobile TSV filtering ran on staged dialog.tsv
                    staged_dialog = batch_path.parent / "locales" / "dialog.tsv"
                    self.assertNotIn("Logos/DolbyDigital", staged_dialog.read_text(encoding="utf-8"))
                recorded_calls.append((cmd, env, batch_content))

                if cmd[0].endswith("ssh"):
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

            self.assertEqual(len(recorded_calls), 2)

            # 1. Discovery call over `ssh -p 2222` with SSH_ASKPASS env (password NOT in argv!)
            ssh_cmd, ssh_env, _ = recorded_calls[0]
            self.assertEqual(ssh_cmd[0], "/usr/bin/ssh")
            self.assertIn("-p", ssh_cmd)
            self.assertIn("2222", ssh_cmd)
            self.assertIn("HostKeyAlgorithms=+ssh-rsa", ssh_cmd)
            self.assertNotIn("secret_ios_password", " ".join(ssh_cmd))
            self.assertEqual(ssh_env["SSH_ASKPASS_REQUIRE"], "force")
            self.assertEqual(ssh_env["_SWORCERY_SSH_PASS"], "secret_ios_password")

            # 2. Single-session SFTP batch upload over `sftp -P 2222 -b ...`
            sftp_cmd, sftp_env, batch = recorded_calls[1]
            self.assertEqual(sftp_cmd[0], "/usr/bin/sftp")
            self.assertIn("BatchMode=no", sftp_cmd)
            self.assertLess(sftp_cmd.index("BatchMode=no"), sftp_cmd.index("-b"))
            self.assertIn("-P", sftp_cmd)
            self.assertIn("2222", sftp_cmd)
            self.assertEqual(sftp_env["_SWORCERY_SSH_PASS"], "secret_ios_password")
            self.assertIn("UUID-1234/SwordAndSworcery-Uni.app/fonts/conduit_itc.fnt", batch)
            self.assertIn("UUID-1234/SwordAndSworcery-Uni.app/fonts/conduit_itc_2x.fnt", batch)
            self.assertIn("UUID-1234/SwordAndSworcery-Uni.app/fonts/conduit_itc_4x.fnt", batch)
            self.assertNotIn(".png", batch)
            self.assertIn("UUID-1234/SwordAndSworcery-Uni.app/locales/dialog.tsv", batch)
            self.assertIn("UUID-1234/SwordAndSworcery-Uni.app/locales/strings.tsv", batch)

    def test_deploy_ios_sftp_errors_when_remote_app_not_found(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data_root = Path(tmp) / "data"
            (data_root / "locales" / "spanish").mkdir(parents=True)
            (data_root / "fonts" / "latin").mkdir(parents=True)
            for fname in ("conduit_itc.fnt", "conduit_itc_2x.fnt", "conduit_itc_4x.fnt"):
                (data_root / "fonts" / "latin" / fname).write_text("<font/>", encoding="utf-8")
            # Even when vanilla `_original` PNGs exist locally, default deploy must NOT upload them
            (data_root / "fonts" / "_original").mkdir(parents=True)
            (data_root / "fonts" / "_original" / "conduit_itc_0.png").write_bytes(b"PNG")
            (data_root / "fonts" / "_original" / "arial_narrow_4x_0.png").write_bytes(b"PNG")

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
