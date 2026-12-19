import json
import re
import unittest
from types import SimpleNamespace
from unittest import mock

import playoff


class _Response:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self):
        return self.payload


class UpdateCheckTests(unittest.TestCase):
    def test_manifest_fetch_is_independent_from_tk(self):
        manifest = {
            "version": "1.2.3",
            "url": "https://github.com/pihrt-com/playoff/releases/download/1.2.3/PlayoffSetup_1.2.3.exe",
            "sha256": "a" * 64,
            "size": 123,
        }
        opener = mock.Mock(return_value=_Response(json.dumps(manifest).encode("utf-8")))

        self.assertEqual(playoff.fetch_update_info(opener), manifest)
        opener.assert_called_once()

    def test_invalid_manifest_is_rejected(self):
        opener = mock.Mock(return_value=_Response(b"[]"))
        with self.assertRaisesRegex(ValueError, re.escape(playoff.module_t("update.manifest_format"))):
            playoff.fetch_update_info(opener)

    def test_manifest_rejects_missing_integrity_metadata_or_foreign_url(self):
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            playoff.validate_update_info({
                "version": "1.2.3",
                "url": "https://github.com/pihrt-com/playoff/releases/download/1.2.3/PlayoffSetup_1.2.3.exe",
                "size": 123,
            })
        with self.assertRaisesRegex(ValueError, re.escape(playoff.module_t("update.manifest_url"))):
            playoff.validate_update_info({
                "version": "1.2.3",
                "url": "https://example.test/setup.exe",
                "sha256": "a" * 64,
                "size": 123,
            })


class GateModeSafetyTests(unittest.TestCase):
    def make_app(self):
        app = playoff.PlayoffApp.__new__(playoff.PlayoffApp)
        app.usb = SimpleNamespace()
        app.usb_port = "COM5"
        app.view_mode = "laps"
        app.gate_sync_state = "ready"
        app.status_var = SimpleNamespace(set=mock.Mock())
        app.status_label = SimpleNamespace(config=mock.Mock())
        app.schedule_gate_resync = mock.Mock(return_value=True)
        app._log = mock.Mock()
        return app

    def test_mode_change_requires_a_fresh_gate_sync(self):
        app = self.make_app()

        app.sync_gate_after_mode_change()

        self.assertEqual(app.gate_sync_state, "disconnected")
        app.schedule_gate_resync.assert_called_once_with()
        app.status_var.set.assert_called_once_with("Nastavuji bránu pro režim LAPS…")

    def test_start_is_not_ready_while_mode_sync_is_pending(self):
        app = self.make_app()
        app.gate_sync_pending = True
        app.gate_sync_state = "syncing"

        self.assertFalse(app.gate_ready_for_start())

    def test_second_mode_change_queues_a_fresh_confirmation(self):
        app = self.make_app()
        app.gate_sync_pending = True

        app.sync_gate_after_mode_change()

        self.assertTrue(app.gate_resync_after_current)
        app.schedule_gate_resync.assert_not_called()


class DestructiveActionTests(unittest.TestCase):
    def test_reset_values_keeps_bracket_when_user_cancels(self):
        app = playoff.PlayoffApp.__new__(playoff.PlayoffApp)
        match = playoff.Match(playoff.Slot("A"), playoff.Slot("B"))
        app.bracket = SimpleNamespace(rounds=[[match]], pre_rounds=[])
        app.pre_round_enabled = False
        app.current_winner = "A"
        app.third_place = {"a": "", "b": "", "winner": ""}
        app.root = object()
        app.redraw = mock.Mock()

        with mock.patch.object(playoff.messagebox, "askyesno", return_value=False):
            app.reset_values()

        self.assertEqual((match.a.text, match.b.text), ("A", "B"))
        app.redraw.assert_not_called()


class EditLockTests(unittest.TestCase):
    def test_toggle_rebuilds_canvas_bindings_for_each_lock_state(self):
        app = playoff.PlayoffApp.__new__(playoff.PlayoffApp)
        app.lock_edit = False
        app.update_edit_lock_status = mock.Mock()
        app.redraw = mock.Mock()
        app.root = object()

        with mock.patch.object(playoff.messagebox, "showinfo"):
            app.toggle_lock_edit()
            app.toggle_lock_edit()

        self.assertFalse(app.lock_edit)
        self.assertEqual(app.redraw.call_count, 2)


if __name__ == "__main__":
    unittest.main()
