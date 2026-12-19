import hashlib
import io
import json
import os
import tempfile
import threading
import tkinter as tk
import unittest
import urllib.error
from types import SimpleNamespace
from unittest import mock
from pathlib import Path

import updater


class UpdaterLanguageTests(unittest.TestCase):
    def test_updater_reads_the_same_language_setting_as_the_application(self):
        with tempfile.TemporaryDirectory() as profile:
            Path(profile, ".playoff_settings.json").write_text(
                json.dumps({"language": "de"}), encoding="utf-8"
            )
            with mock.patch("updater.os.path.expanduser", return_value=profile):
                self.assertEqual(updater.updater_language(), "de")


class FakeResponse:
    def __init__(self, data, include_length=True):
        self.stream = io.BytesIO(data)
        self.headers = {}
        if include_length:
            self.headers["Content-Length"] = str(len(data))

    def read(self, size):
        return self.stream.read(size)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False


class UpdaterDownloadTests(unittest.TestCase):
    def setUp(self):
        self.language_patch = mock.patch("updater.updater_language", return_value="cs")
        self.language_patch.start()
        self.addCleanup(self.language_patch.stop)

    def test_download_reports_progress_and_verifies_file(self):
        data = b"Playoff installer data" * 100
        expected_hash = hashlib.sha256(data).hexdigest()
        progress = []

        def opener(request, timeout):
            self.assertEqual(request.full_url, "https://example.test/setup.exe")
            self.assertEqual(timeout, updater.DOWNLOAD_TIMEOUT)
            return FakeResponse(data)

        with tempfile.TemporaryDirectory() as directory:
            destination = os.path.join(directory, "setup.exe")
            received, digest = updater.download_installer(
                "https://example.test/setup.exe",
                destination,
                expected_sha256=expected_hash,
                expected_size=len(data),
                progress_callback=lambda current, total: progress.append((current, total)),
                opener=opener,
            )

            self.assertEqual(received, len(data))
            self.assertEqual(digest, expected_hash)
            self.assertEqual(open(destination, "rb").read(), data)
            self.assertFalse(os.path.exists(destination + ".part"))
            self.assertEqual(progress[0], (0, len(data)))
            self.assertEqual(progress[-1], (len(data), len(data)))

    def test_bad_checksum_removes_partial_file(self):
        data = b"damaged"
        with tempfile.TemporaryDirectory() as directory:
            destination = os.path.join(directory, "setup.exe")
            with self.assertRaises(updater.IntegrityError):
                updater.download_installer(
                    "https://example.test/setup.exe",
                    destination,
                    expected_sha256="0" * 64,
                    opener=lambda request, timeout: FakeResponse(data),
                )

            self.assertFalse(os.path.exists(destination))
            self.assertFalse(os.path.exists(destination + ".part"))

    def test_cancelled_download_removes_partial_file(self):
        cancel_event = threading.Event()
        cancel_event.set()
        with tempfile.TemporaryDirectory() as directory:
            destination = os.path.join(directory, "setup.exe")
            with self.assertRaises(updater.DownloadCancelled):
                updater.download_installer(
                    "https://example.test/setup.exe",
                    destination,
                    cancel_event=cancel_event,
                    opener=lambda request, timeout: FakeResponse(b"data"),
                )

            self.assertFalse(os.path.exists(destination + ".part"))

    def test_error_messages_are_user_friendly(self):
        not_found = urllib.error.HTTPError(
            "https://example.test/setup.exe", 404, "Not Found", {}, None
        )
        self.assertIn("HTTP 404", updater.describe_error(not_found))
        self.assertIn(
            "nepodařilo připojit",
            updater.describe_error(urllib.error.URLError("offline")),
        )

    def test_argument_parser_accepts_integrity_options(self):
        args = updater.parse_arguments([
            "playoff.exe",
            "https://example.test/setup.exe",
            "--version", "1.0.13",
            "--sha256", "a" * 64,
            "--size", "456",
        ])
        self.assertEqual(args.version, "1.0.13")
        self.assertEqual(args.sha256, "a" * 64)
        self.assertEqual(args.size, 456)

    @mock.patch.object(updater.subprocess, "Popen")
    def test_installer_is_started_detached(self, popen):
        updater.launch_installer("setup.exe")
        popen.assert_called_once_with(
            ["setup.exe"],
            creationflags=updater.detached_creation_flags(),
            close_fds=True,
        )

    @mock.patch.object(updater.subprocess, "Popen")
    @mock.patch.object(updater.os.path, "exists", return_value=True)
    def test_original_app_restart_uses_a_fresh_tcl_environment(self, _exists, popen):
        with mock.patch.dict(updater.os.environ, {
            "TCL_LIBRARY": r"C:\Temp\_MEI-updater\_tcl_data",
            "TK_LIBRARY": r"C:\Temp\_MEI-updater\_tk_data",
        }, clear=False):
            updater.launch_original_application("playoff.exe")

        environment = popen.call_args.kwargs["env"]
        self.assertEqual(environment["PYINSTALLER_RESET_ENVIRONMENT"], "1")
        self.assertNotIn("TCL_LIBRARY", environment)
        self.assertNotIn("TK_LIBRARY", environment)


class UpdaterWindowTests(unittest.TestCase):
    def setUp(self):
        self.language_patch = mock.patch("updater.updater_language", return_value="cs")
        self.language_patch.start()
        self.addCleanup(self.language_patch.stop)

    def test_playoff_icon_is_applied_to_window(self):
        window = mock.Mock()

        self.assertTrue(updater.set_playoff_icon(window))
        icon_path = window.iconbitmap.call_args.args[0]
        self.assertTrue(icon_path.endswith("playoff.ico"))
        self.assertTrue(os.path.exists(icon_path))

    def test_window_contains_progress_status_log_and_recovery_buttons(self):
        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Tkinter není v tomto prostředí dostupný: {error}")
        root.withdraw()
        try:
            args = SimpleNamespace(
                target_exe="playoff.exe",
                installer_url="https://example.test/setup.exe",
                version="1.0.13",
                sha256="",
                size=0,
            )
            window = updater.UpdaterWindow(root, args, auto_start=False)
            root.update_idletasks()

            self.assertEqual(root.title(), "Aktualizace Playoff")
            self.assertEqual(window.progress.cget("maximum"), 100)
            self.assertEqual(window.status_var.get(), "Připravuji aktualizaci…")
            self.assertEqual(window.retry_button.cget("text"), "Zkusit znovu")
            self.assertEqual(
                window.restart_button.cget("text"), "Spustit původní Playoff"
            )
            self.assertIn("Updater byl spuštěn.", window.log_text.get("1.0", "end"))
        finally:
            root.destroy()


if __name__ == "__main__":
    unittest.main()
