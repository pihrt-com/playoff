import ast
from pathlib import Path
from string import Formatter
import subprocess
import sys
import textwrap
import unittest
from unittest import mock

import i18n
import playoff


class I18nTests(unittest.TestCase):
    def test_frozen_restart_uses_a_fresh_tcl_environment(self):
        source = {
            "TCL_LIBRARY": r"C:\Temp\_MEI-old\_tcl_data",
            "TK_LIBRARY": r"C:\Temp\_MEI-old\_tk_data",
            "_MEIPASS2": r"C:\Temp\_MEI-old",
            "KEEP_ME": "value",
        }

        child = playoff.independent_child_environment(source)

        self.assertEqual(child["PYINSTALLER_RESET_ENVIRONMENT"], "1")
        self.assertEqual(child["KEEP_ME"], "value")
        self.assertNotIn("TCL_LIBRARY", child)
        self.assertNotIn("TK_LIBRARY", child)
        self.assertNotIn("_MEIPASS2", child)
        self.assertEqual(source["TCL_LIBRARY"], r"C:\Temp\_MEI-old\_tcl_data")

    def test_language_change_restarts_with_an_independent_environment(self):
        app = playoff.PlayoffApp.__new__(playoff.PlayoffApp)
        app.language = "cs"
        app.language_var = mock.Mock()
        app.language_var.get.return_value = "en"
        app.persist_user_settings = mock.Mock()
        app.root = mock.Mock()

        with mock.patch.object(playoff.messagebox, "showinfo"), \
             mock.patch.object(playoff.subprocess, "Popen") as popen, \
             mock.patch.dict(playoff.os.environ, {
                 "TCL_LIBRARY": r"C:\Temp\_MEI-old\_tcl_data",
                 "TK_LIBRARY": r"C:\Temp\_MEI-old\_tk_data",
             }, clear=False), \
             mock.patch.object(playoff.sys, "frozen", True, create=True):
            app.change_language()

        environment = popen.call_args.kwargs["env"]
        self.assertEqual(environment["PYINSTALLER_RESET_ENVIRONMENT"], "1")
        self.assertNotIn("TCL_LIBRARY", environment)
        self.assertNotIn("TK_LIBRARY", environment)
        popen.assert_called_once()
        app.root.destroy.assert_called_once_with()

    def test_all_catalogs_have_the_same_keys(self):
        expected = i18n.translation_keys(i18n.DEFAULT_LANGUAGE)
        self.assertTrue(expected)
        for code in i18n.LANGUAGES:
            self.assertEqual(i18n.translation_keys(code), expected)

    def test_unknown_language_falls_back_to_czech(self):
        self.assertEqual(i18n.normalize_language("fr-CA"), "cs")
        self.assertEqual(i18n.translate("fr", "common.save"), "Uložit")

    def test_all_catalogs_use_the_same_format_fields(self):
        expected = i18n._load_catalog(i18n.DEFAULT_LANGUAGE)
        for code in i18n.LANGUAGES:
            catalog = i18n._load_catalog(code)
            for key, text in expected.items():
                expected_fields = {field for _literal, field, _format, _conversion in Formatter().parse(text) if field}
                actual_fields = {field for _literal, field, _format, _conversion in Formatter().parse(catalog[key]) if field}
                self.assertEqual(actual_fields, expected_fields, f"{code}:{key}")

    def test_ui_calls_do_not_embed_user_facing_prose(self):
        call_names = {
            "Label", "Button", "Checkbutton", "Radiobutton", "LabelFrame", "Menubutton",
            "add", "add_command", "add_cascade", "add_checkbutton", "add_radiobutton",
            "showerror", "showinfo", "showwarning", "askyesno", "askokcancel", "askretrycancel",
            "askstring", "title", "heading", "create_text", "drawString", "drawCentredString", "drawRightString",
        }
        keyword_names = {"text", "title", "message", "label", "prompt", "caption"}
        allowed = {"A", "B", "GATE", "ID1", "ID2", "ID3", "ID4", "PLAYOFF", "LAPS", "PROMO", "USB"}
        root = Path(__file__).parent
        violations = []
        for filename in ("playoff.py", "updater.py"):
            tree = ast.parse((root / filename).read_text(encoding="utf-8"), filename=filename)
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                name = node.func.attr if isinstance(node.func, ast.Attribute) else node.func.id if isinstance(node.func, ast.Name) else ""
                candidates = list(node.args[:2]) if name in call_names else []
                candidates.extend(keyword.value for keyword in node.keywords if keyword.arg in keyword_names)
                for candidate in candidates:
                    if isinstance(candidate, ast.Constant) and isinstance(candidate.value, str):
                        value = candidate.value.strip()
                        if value and any(character.isalpha() for character in value) and value not in allowed:
                            violations.append(f"{filename}:{candidate.lineno}: {value!r}")
        self.assertEqual(violations, [])

    def test_literal_translation_keys_used_by_code_exist(self):
        available = i18n.translation_keys(i18n.DEFAULT_LANGUAGE)
        missing = []
        root = Path(__file__).parent
        for filename in ("playoff.py", "updater.py", "playoff_sounds.py", "usb_module.py"):
            tree = ast.parse((root / filename).read_text(encoding="utf-8"), filename=filename)
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                name = node.func.attr if isinstance(node.func, ast.Attribute) else node.func.id if isinstance(node.func, ast.Name) else ""
                key_node = None
                prefix = ""
                if name in {"t", "module_t"} and node.args:
                    key_node = node.args[0]
                    if name == "t" and filename == "updater.py":
                        prefix = "updater."
                elif name == "translate" and len(node.args) > 1:
                    key_node = node.args[1]
                elif name == "_t" and node.args:
                    key_node = node.args[0]
                    prefix = "sounds.module." if filename == "playoff_sounds.py" else "usb.module." if filename == "usb_module.py" else ""
                if isinstance(key_node, ast.Constant) and isinstance(key_node.value, str):
                    key = prefix + key_node.value
                    if key not in available:
                        missing.append(f"{filename}:{key_node.lineno}: {key}")
        self.assertEqual(missing, [])

    def test_real_tk_menu_and_laps_canvas_use_each_selected_language(self):
        script = textwrap.dedent("""
            import tempfile
            import tkinter as tk
            from unittest import mock
            import i18n
            import playoff

            host = tk.Tk()
            host.withdraw()
            try:
                for code in i18n.LANGUAGES:
                    with tempfile.TemporaryDirectory() as profile:
                        window = tk.Toplevel(host)
                        window.withdraw()
                        with mock.patch("playoff.load_saved_language", return_value=code), \\
                             mock.patch("playoff.os.path.expanduser", return_value=profile), \\
                             mock.patch.object(playoff.PlayoffApp, "check_for_update"):
                            app = playoff.PlayoffApp(window)
                            labels = {
                                app.settings_menu.entrycget(index, "label")
                                for index in range(app.settings_menu.index("end") + 1)
                                if app.settings_menu.type(index) != "separator"
                            }
                            assert i18n.translate(code, "settings.language") in labels
                            app.view_mode = "laps"
                            app.draw_laps()
                            canvas_text = {
                                app.canvas.itemcget(item, "text")
                                for item in app.canvas.find_all()
                                if app.canvas.type(item) == "text"
                            }
                            assert i18n.translate(code, "laps.team_button") in canvas_text
                            app.on_close()
            finally:
                host.destroy()
        """)
        result = subprocess.run(
            [sys.executable, "-c", script],
            cwd=Path(__file__).parent,
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_missing_key_is_visible_to_developers(self):
        self.assertEqual(i18n.translate("en", "missing.key"), "missing.key")


if __name__ == "__main__":
    unittest.main()
