import argparse
import hashlib
import os
import queue
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import urllib.error
import urllib.request
import tkinter as tk
from tkinter import messagebox, ttk
import certifi
import json
import i18n


CHUNK_SIZE = 256 * 1024
DOWNLOAD_TIMEOUT = 30
RELEASE_DOWNLOAD_PREFIX = "https://github.com/pihrt-com/playoff/releases/download/"


def updater_language():
    path = os.path.join(os.path.expanduser("~"), ".playoff_settings.json")
    try:
        with open(path, encoding="utf-8") as settings_file:
            code = str(json.load(settings_file).get("language", "cs")).lower()
    except (OSError, ValueError, AttributeError):
        code = "cs"
    return i18n.normalize_language(code)


def t(key, **values):
    return i18n.translate(updater_language(), f"updater.{key}", **values)


def independent_child_environment(environment=None):
    """Prepare a fresh environment for an independent frozen executable."""
    child_environment = dict(os.environ if environment is None else environment)
    child_environment["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    for variable in ("TCL_LIBRARY", "TK_LIBRARY", "_MEIPASS2"):
        child_environment.pop(variable, None)
    return child_environment


def configure_tls_certificates():
    """Provide a CA bundle when this one-file updater runs from its temp folder."""
    candidates = (
        os.path.join(getattr(sys, "_MEIPASS", ""), "certifi", "cacert.pem"),
        certifi.where(),
    )
    for candidate in candidates:
        if candidate and os.path.isfile(candidate):
            os.environ["SSL_CERT_FILE"] = candidate
            return candidate
    return ""


configure_tls_certificates()


class BundledSSLContext(ssl.SSLContext):
    """SSLContext for one-file builds whose patched stdlib looks beside a zip file."""
    def __new__(cls, protocol):
        return ssl._SSLContext.__new__(cls, protocol)


def tls_context():
    certificate = configure_tls_certificates()
    context = BundledSSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = True
    context.verify_mode = ssl.CERT_REQUIRED
    if certificate:
        context.load_verify_locations(cafile=certificate)
    else:
        context.set_default_verify_paths()
    return context


def resource_path(filename):
    candidates = [
        os.path.join(getattr(sys, "_MEIPASS", ""), filename),
        os.path.join(os.path.dirname(sys.executable), filename),
        os.path.join(os.path.dirname(os.path.abspath(__file__)), filename),
    ]
    return next((path for path in candidates if path and os.path.exists(path)), "")


def set_playoff_icon(window):
    icon_path = resource_path("playoff.ico")
    if not icon_path:
        return False
    try:
        window.iconbitmap(icon_path)
        return True
    except tk.TclError:
        return False


class DownloadCancelled(Exception):
    pass


class IntegrityError(Exception):
    pass


def validate_release_request(installer_url, version, sha256, size):
    """Reject incomplete metadata and any installer outside the official release path."""
    version = str(version or "").strip()
    expected_url = f"{RELEASE_DOWNLOAD_PREFIX}{version}/PlayoffSetup_{version}.exe"
    if not version or installer_url != expected_url:
        raise IntegrityError(t("invalid_url"))
    sha256 = str(sha256 or "").strip().lower()
    if len(sha256) != 64 or any(char not in "0123456789abcdef" for char in sha256):
        raise IntegrityError(t("invalid_sha256"))
    try:
        size = int(size)
    except (TypeError, ValueError):
        size = 0
    if size <= 0:
        raise IntegrityError(t("invalid_size"))
    return sha256, size


def format_bytes(value):
    value = max(0, int(value or 0))
    units = ("B", "KB", "MB", "GB")
    amount = float(value)
    for unit in units:
        if amount < 1024 or unit == units[-1]:
            if unit == "B":
                return f"{int(amount)} {unit}"
            return f"{amount:.1f} {unit}"
        amount /= 1024


def describe_error(error):
    if isinstance(error, urllib.error.HTTPError):
        if error.code == 404:
            return t("file_not_found")
        return t("http_error", code=error.code)
    if isinstance(error, urllib.error.URLError):
        reason = error.reason
        if isinstance(reason, (socket.timeout, TimeoutError)):
            return t("connection_timeout")
        return t("connection_failed")
    if isinstance(error, (socket.timeout, TimeoutError)):
        return t("connection_timeout")
    if isinstance(error, PermissionError):
        return t("permission_error")
    if isinstance(error, IntegrityError):
        return str(error)
    return t("failed", error=error)


def _content_length(response):
    value = response.headers.get("Content-Length")
    try:
        return int(value) if value else 0
    except (TypeError, ValueError):
        return 0


def download_installer(
    url,
    destination,
    expected_sha256="",
    expected_size=0,
    progress_callback=None,
    cancel_event=None,
    timeout=DOWNLOAD_TIMEOUT,
    opener=None,
):
    uses_default_opener = opener is None
    opener = opener or urllib.request.urlopen
    expected_sha256 = (expected_sha256 or "").strip().lower()
    expected_size = int(expected_size or 0)
    cancel_event = cancel_event or threading.Event()
    if cancel_event.is_set():
        raise DownloadCancelled(t("cancelled"))
    if len(expected_sha256) != 64 or any(char not in "0123456789abcdef" for char in expected_sha256):
        raise IntegrityError(t("invalid_sha256"))
    if expected_size <= 0:
        raise IntegrityError(t("invalid_size"))
    part_path = destination + ".part"
    os.makedirs(os.path.dirname(destination), exist_ok=True)

    try:
        if os.path.exists(part_path):
            os.remove(part_path)

        request = urllib.request.Request(
            url,
            headers={"User-Agent": "Playoff-Updater/1.0"},
        )
        digest = hashlib.sha256()
        received = 0

        kwargs = {"timeout": timeout}
        if uses_default_opener:
            kwargs["context"] = tls_context()
        with opener(request, **kwargs) as response:
            total = expected_size
            if progress_callback:
                progress_callback(received, total)

            with open(part_path, "wb") as output:
                while True:
                    if cancel_event.is_set():
                        raise DownloadCancelled(t("cancelled"))
                    block = response.read(CHUNK_SIZE)
                    if not block:
                        break
                    output.write(block)
                    digest.update(block)
                    received += len(block)
                    if progress_callback:
                        progress_callback(received, total)

        if cancel_event.is_set():
            raise DownloadCancelled(t("cancelled"))
        if received == 0:
            raise IntegrityError(t("empty_file"))
        if received != expected_size:
            raise IntegrityError(
                t("wrong_size", received=format_bytes(received), expected=format_bytes(expected_size))
            )
        if digest.hexdigest().lower() != expected_sha256:
            raise IntegrityError(t("bad_checksum"))

        os.replace(part_path, destination)
        return received, digest.hexdigest().lower()
    except Exception:
        try:
            if os.path.exists(part_path):
                os.remove(part_path)
        except OSError:
            pass
        raise


def detached_creation_flags():
    return (
        getattr(subprocess, "DETACHED_PROCESS", 0)
        | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    )


def launch_installer(installer_path):
    return subprocess.Popen(
        [installer_path],
        creationflags=detached_creation_flags(),
        close_fds=True,
    )


def launch_original_application(target_path):
    if not target_path or not os.path.exists(target_path):
        raise FileNotFoundError(t("original_missing"))
    command = [target_path]
    if target_path.lower().endswith(".py"):
        command = [sys.executable, target_path]
    return subprocess.Popen(
        command,
        close_fds=True,
        env=independent_child_environment(),
    )


def installer_destination(version):
    safe_version = "".join(
        char for char in (version or "update") if char.isalnum() or char in ".-_"
    ) or "update"
    directory = os.path.join(tempfile.gettempdir(), "PlayoffUpdater")
    return os.path.join(directory, f"PlayoffSetup_{safe_version}.exe")


class UpdaterWindow:
    def __init__(self, root, args, auto_start=True):
        self.root = root
        self.args = args
        self.events = queue.Queue()
        self.cancel_event = threading.Event()
        self.worker = None
        self.running = False
        self.indeterminate = False

        root.title(t("title"))
        set_playoff_icon(root)
        root.geometry("570x360")
        root.minsize(520, 330)
        root.protocol("WM_DELETE_WINDOW", self.on_close)

        container = ttk.Frame(root, padding=16)
        container.pack(fill="both", expand=True)

        ttk.Label(
            container,
            text=t("title"),
            font=("Arial", 15, "bold"),
        ).pack(anchor="w")

        self.status_var = tk.StringVar(value=t("preparing"))
        ttk.Label(container, textvariable=self.status_var).pack(anchor="w", pady=(12, 5))

        self.progress = ttk.Progressbar(container, mode="determinate", maximum=100)
        self.progress.pack(fill="x")

        self.detail_var = tk.StringVar(value="")
        ttk.Label(container, textvariable=self.detail_var).pack(anchor="w", pady=(5, 10))

        self.log_text = tk.Text(container, height=8, wrap="word", state="disabled")
        self.log_text.pack(fill="both", expand=True)

        button_frame = ttk.Frame(container)
        button_frame.pack(fill="x", pady=(12, 0))

        self.retry_button = ttk.Button(button_frame, text=t("retry"), command=self.start_download)
        self.retry_button.pack(side="left")
        self.retry_button.pack_forget()

        self.restart_button = ttk.Button(
            button_frame,
            text=t("restart"),
            command=self.restart_original,
        )
        self.restart_button.pack(side="left", padx=(8, 0))
        self.restart_button.pack_forget()

        self.close_button = ttk.Button(button_frame, text=t("cancel"), command=self.on_close)
        self.close_button.pack(side="right")

        self.log(t("started_log"))
        self.root.after(100, self.poll_events)
        if auto_start:
            self.root.after(150, self.start_download)

    def log(self, text):
        self.log_text.config(state="normal")
        self.log_text.insert("end", text + "\n")
        self.log_text.see("end")
        self.log_text.config(state="disabled")

    def set_indeterminate(self, enabled):
        if enabled and not self.indeterminate:
            self.progress.config(mode="indeterminate")
            self.progress.start(12)
            self.indeterminate = True
        elif not enabled and self.indeterminate:
            self.progress.stop()
            self.progress.config(mode="determinate")
            self.indeterminate = False

    def start_download(self):
        if self.running:
            return
        self.running = True
        self.cancel_event = threading.Event()
        self.progress.config(value=0)
        self.status_var.set(t("connecting"))
        self.detail_var.set("")
        self.retry_button.pack_forget()
        self.restart_button.pack_forget()
        self.close_button.config(text=t("cancel"), state="normal")
        self.log(t("connecting_log"))

        self.worker = threading.Thread(target=self.download_worker, daemon=True)
        self.worker.start()

    def download_worker(self):
        destination = installer_destination(self.args.version)

        def report(received, total):
            self.events.put(("progress", received, total))

        try:
            self.args.sha256, self.args.size = validate_release_request(
                self.args.installer_url,
                self.args.version,
                self.args.sha256,
                self.args.size,
            )
            received, digest = download_installer(
                self.args.installer_url,
                destination,
                expected_sha256=self.args.sha256,
                expected_size=self.args.size,
                progress_callback=report,
                cancel_event=self.cancel_event,
            )
            self.events.put(("verified", received, digest))
            self.events.put(("status", t("launching")))
            launch_installer(destination)
            self.events.put(("launched", destination))
        except DownloadCancelled:
            self.events.put(("cancelled",))
        except Exception as error:
            self.events.put(("error", error))

    def handle_progress(self, received, total):
        self.status_var.set(t("downloading"))
        if total > 0:
            self.set_indeterminate(False)
            percent = min(100, received * 100 / total)
            self.progress.config(value=percent)
            self.detail_var.set(t("progress", received=format_bytes(received), total=format_bytes(total), percent=percent))
        else:
            self.set_indeterminate(True)
            self.detail_var.set(t("downloaded", size=format_bytes(received)))

    def show_recovery_buttons(self):
        self.retry_button.pack(side="left")
        if self.args.target_exe and os.path.exists(self.args.target_exe):
            self.restart_button.pack(side="left", padx=(8, 0))
        self.close_button.config(text=t("close"), state="normal")

    def poll_events(self):
        try:
            while True:
                event = self.events.get_nowait()
                kind = event[0]
                if kind == "progress":
                    self.handle_progress(event[1], event[2])
                elif kind == "verified":
                    self.set_indeterminate(False)
                    self.progress.config(value=100)
                    self.status_var.set(t("verifying"))
                    self.detail_var.set(t("downloaded", size=format_bytes(event[1])))
                    self.log(t("verified"))
                elif kind == "status":
                    self.status_var.set(event[1])
                    self.log(event[1])
                elif kind == "launched":
                    self.running = False
                    self.status_var.set(t("launched"))
                    self.detail_var.set(t("continue_installer"))
                    self.log(t("exit_log"))
                    self.close_button.config(state="disabled")
                    self.root.after(1800, self.root.destroy)
                elif kind == "cancelled":
                    self.running = False
                    self.set_indeterminate(False)
                    self.status_var.set(t("cancelled_status"))
                    self.detail_var.set("")
                    self.log(t("cancelled_log"))
                    self.show_recovery_buttons()
                elif kind == "error":
                    self.running = False
                    self.set_indeterminate(False)
                    error = event[1]
                    friendly = describe_error(error)
                    self.status_var.set(t("failed_status"))
                    self.detail_var.set(friendly)
                    self.log(t("error_prefix", error=friendly))
                    self.log(t("technical_details", type=type(error).__name__, error=error))
                    self.show_recovery_buttons()
        except queue.Empty:
            pass

        if self.root.winfo_exists():
            self.root.after(100, self.poll_events)

    def restart_original(self):
        try:
            launch_original_application(self.args.target_exe)
        except Exception as error:
            messagebox.showerror(
                t("title"),
                t("restart_failed", error=error),
                parent=self.root,
            )
            return
        self.root.destroy()

    def on_close(self):
        if self.running:
            self.cancel_event.set()
            self.status_var.set(t("canceling"))
            self.close_button.config(state="disabled")
            return
        self.root.destroy()


def parse_arguments(argv):
    parser = argparse.ArgumentParser(description="Playoff updater")
    parser.add_argument("target_exe")
    parser.add_argument("installer_url")
    parser.add_argument("--version", required=True)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--size", required=True, type=int)
    return parser.parse_args(argv)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    try:
        args = parse_arguments(argv)
    except SystemExit:
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror(
            t("title"),
            t("arguments_missing"),
            parent=root,
        )
        root.destroy()
        return 1

    root = tk.Tk()
    UpdaterWindow(root, args)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
