"""The command installed by the Debian package."""

from __future__ import annotations

import http.server
import os
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from deb import launcher


class LauncherTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        kept = {k: v for k, v in os.environ.items() if k != "PORT" and not k.startswith(("XDG_", "CODETRANSLATOR_"))}
        patch = mock.patch.dict(os.environ, {**kept, "HOME": folder.name}, clear=True)
        patch.start()
        self.addCleanup(patch.stop)

    def configure(self, text: str) -> None:
        path = self.home / ".config/codetranslator/env"
        path.parent.mkdir(parents=True)
        path.write_text(text, encoding="utf-8")

    def test_settings_file_then_terminal(self) -> None:
        self.assertEqual(launcher.settings(), {"PORT": "3210"})
        self.configure("# PORT=1\nPORT = \"3300\"\n\nCODETRANSLATOR_REQUIRE_SANDBOX=1\nillisible\n")
        self.assertEqual(launcher.settings(), {"PORT": "3300", "CODETRANSLATOR_REQUIRE_SANDBOX": "1"})
        with mock.patch.dict(os.environ, {"PORT": "3400"}):
            self.assertEqual(launcher.settings()["PORT"], "3400")

    def test_server_keeps_its_data_in_the_home_folder(self) -> None:
        self.addCleanup(os.umask, os.umask(0o022))
        with mock.patch.dict(os.environ, {"NODE_OPTIONS": "--require=x", "PYTHONPATH": "/x"}), mock.patch("os.execve") as execve:
            launcher.serve()
        program, _, environment = execve.call_args.args
        self.assertEqual((program, environment["NODE_ENV"], environment["PORT"]), ("/usr/bin/node", "production", "3210"))
        data = self.home / ".local/share/codetranslator"
        self.assertEqual(environment["CODETRANSLATOR_DB_PATH"], str(data / "codetranslator.sqlite"))
        self.assertEqual(data.stat().st_mode & 0o777, 0o700)
        self.assertFalse({"NODE_OPTIONS", "PYTHONPATH"} & set(environment))
        self.assertEqual(environment["PATH"], "/usr/local/bin:/usr/bin:/bin")

    def test_tools_of_the_home_folder_are_found_after_those_of_the_system(self) -> None:
        for name in (".cargo/bin", ".local/bin"):
            (self.home / name).mkdir(parents=True)
        self.assertEqual(launcher.search_path(),
                         f"/usr/local/bin:/usr/bin:/bin:{self.home / '.cargo/bin'}:{self.home / '.local/bin'}")

    def test_the_browser_neither_waits_nor_writes_in_the_terminal(self) -> None:
        with mock.patch("subprocess.Popen") as popen:
            launcher.open_browser("http://localhost:3210")
        options = popen.call_args.kwargs
        self.assertEqual(popen.call_args.args[0], ["xdg-open", "http://localhost:3210"])
        self.assertTrue(options["start_new_session"])
        self.assertEqual({options[k] for k in ("stdin", "stdout", "stderr")}, {subprocess.DEVNULL})
        popen.return_value.wait.assert_not_called()

    def test_another_program_on_the_port_is_not_mistaken_for_codetranslator(self) -> None:
        class Other(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'["autre"]')

            def log_message(self, *_: object) -> None:
                pass

        server = http.server.HTTPServer(("127.0.0.1", 0), Other)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        self.assertFalse(launcher.answers(f"http://127.0.0.1:{server.server_port}"))


if __name__ == "__main__":
    unittest.main()
