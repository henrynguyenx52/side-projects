import sys
from pathlib import Path
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import colab_ssh


class ColabSshTests(unittest.TestCase):
    def test_validate_public_key_accepts_ed25519_and_strips_whitespace(self):
        key = "  ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAITestKey user@mac  \n"
        self.assertEqual(
            colab_ssh.validate_public_key(key),
            "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAITestKey user@mac",
        )

    def test_validate_public_key_rejects_empty_multiline_or_private_key(self):
        with self.assertRaises(ValueError):
            colab_ssh.validate_public_key("")
        with self.assertRaises(ValueError):
            colab_ssh.validate_public_key("ssh-ed25519 AAAA\nssh-ed25519 BBBB")
        with self.assertRaises(ValueError):
            colab_ssh.validate_public_key("-----BEGIN OPENSSH PRIVATE KEY-----")

    def test_build_ssh_environment_preserves_cuda_paths_and_sanitizes_newlines(self):
        env_text = colab_ssh.build_ssh_environment(
            {
                "PATH": "/usr/local/cuda/bin:/usr/bin\n",
                "LD_LIBRARY_PATH": "/usr/local/cuda/lib64",
                "UNRELATED_SECRET": "ignored",
            }
        )
        self.assertIn("PATH=/usr/local/cuda/bin:/usr/bin\n", env_text)
        self.assertIn("LD_LIBRARY_PATH=/usr/local/cuda/lib64\n", env_text)
        self.assertIn("UV_SYSTEM_PYTHON=1\n", env_text)
        self.assertNotIn("UNRELATED_SECRET", env_text)

    def test_parse_pinggy_tcp_endpoint(self):
        self.assertEqual(
            colab_ssh.parse_pinggy_tcp_endpoint("\x1b[32mtcp://rn123.a.pinggy.link:40527\x1b[0m"),
            ("rn123.a.pinggy.link", 40527),
        )
        self.assertIsNone(colab_ssh.parse_pinggy_tcp_endpoint("https://abc.a.pinggy.link"))
        self.assertIsNone(colab_ssh.parse_pinggy_tcp_endpoint("tcp://abc.a.pinggy.link:70000"))

    def test_parse_bore_port_extracts_valid_port(self):
        self.assertEqual(
            colab_ssh.parse_bore_port("2026-12-06T01:00:00Z  INFO bore_cli::client: listening at bore.pub:34125"),
            34125,
        )
        self.assertIsNone(colab_ssh.parse_bore_port("connecting to bore.pub..."))
        self.assertIsNone(colab_ssh.parse_bore_port("listening at bore.pub:99999"))

    def test_parse_ngrok_tcp_endpoint(self):
        payload = {"tunnels": [{"public_url": "tcp://0.tcp.ap.ngrok.io:14567"}]}
        self.assertEqual(colab_ssh.parse_ngrok_tcp_endpoint(payload), ("0.tcp.ap.ngrok.io", 14567))
        self.assertIsNone(colab_ssh.parse_ngrok_tcp_endpoint({"tunnels": [{"public_url": "https://x.ngrok.io"}]}))

    def test_format_ssh_command_quotes_identity_path(self):
        self.assertEqual(
            colab_ssh.format_ssh_command("bore.pub", 34125, "~/.ssh/my key"),
            "ssh -p 34125 -i '~/.ssh/my key' root@bore.pub",
        )

    def test_ensure_workspace_symlinks_colab_content_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            content_dir = root / "content"
            content_dir.mkdir()
            workspace = root / "workspace"
            colab_workspace = content_dir / "workspace"

            jobs_dir = colab_ssh.ensure_workspace(workspace=workspace, colab_workspace=colab_workspace)
            self.assertTrue(workspace.is_symlink())
            self.assertEqual(workspace.resolve(), colab_workspace.resolve())
            self.assertTrue(jobs_dir.is_dir())


if __name__ == "__main__":
    unittest.main()
