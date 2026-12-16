#!/usr/bin/env python
# playoff.py
# -*- coding: utf-8 -*-
__author__ = 'Martin Pihrt'

APP_current       = "1.0.43"                                         # current version of the application
APP_date          = "26.11.2026"                                     # current version date
update_check_link = "https://raw.githubusercontent.com/pihrt-com/playoff/refs/heads/main/Playoff%20app/version.json"    # path to JSON with APP version
release_download_prefix = "https://github.com/pihrt-com/playoff/releases/download/"

import tkinter as tk
from tkinter import ttk, messagebox, filedialog, colorchooser
from tkinter import font as tkfont

import math, json, os, sys
import subprocess
import urllib.request
import urllib.parse
import urllib.error
import ssl
import time
import threading
import unicodedata
import webbrowser
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime
import certifi
import i18n
import playoff_sounds as sounds

try:
    from reportlab.pdfgen import canvas as rl_canvas
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.colors import HexColor, black
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
except ImportError:
    messagebox.showerror(
        "Chyba",
        "Pro vektorový PDF export je potřeba knihovna reportlab:\n\npip install reportlab"
    )

try:
    from openpyxl import Workbook, load_workbook
except ImportError:
    messagebox.showerror(
        "Chyba",
        "Pro import/export excell je potřeba knihovna openpyxl:\n\npip install openpyxl"
    )    

# universal path to resources (works in Python and PyInstaller EXE)
if getattr(sys, 'frozen', False):
    BASE_PATH = sys._MEIPASS
else:
    BASE_PATH = os.path.abspath(os.path.dirname(__file__))


def configure_tls_certificates(cert_path=None):
    """Point frozen Python at a bundled CA file before its first HTTPS request."""
    candidates = [cert_path] if cert_path else []
    candidates.extend((
        os.path.join(BASE_PATH, "certifi", "cacert.pem"),
        os.path.join(BASE_PATH, "cacert.pem"),
        certifi.where(),
    ))
    for candidate in candidates:
        if candidate and os.path.isfile(candidate):
            os.environ["SSL_CERT_FILE"] = candidate
            return candidate
    return ""


configure_tls_certificates()


def user_settings_path():
    return os.path.join(os.path.expanduser('~'), '.playoff_settings.json')


def load_saved_language():
    """Read only the language before Tk widgets are constructed."""
    try:
        with open(user_settings_path(), 'r', encoding='utf-8') as settings_file:
            settings = json.load(settings_file)
    except (OSError, json.JSONDecodeError):
        return i18n.DEFAULT_LANGUAGE
    return i18n.normalize_language(settings.get('language'))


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


def build_updater_command(updater_path, target_exe, update_info):
    update_info = validate_update_info(update_info)
    installer_url = update_info["url"]

    command = [updater_path, target_exe, installer_url]
    command.extend(["--version", update_info["version"]])

    command.extend(["--sha256", update_info["sha256"]])
    command.extend(["--size", str(update_info["size"])])
    return command


def is_newer_version(candidate, current):
    """Return True only when a numeric dotted candidate version is newer."""
    try:
        candidate_parts = tuple(int(part) for part in str(candidate).strip().split("."))
        current_parts = tuple(int(part) for part in str(current).strip().split("."))
    except (TypeError, ValueError):
        return False
    length = max(len(candidate_parts), len(current_parts))
    candidate_parts += (0,) * (length - len(candidate_parts))
    current_parts += (0,) * (length - len(current_parts))
    return candidate_parts > current_parts


def update_notes_text(update_info):
    """Return the release summary shown before the user starts an update."""
    notes = str((update_info or {}).get("notes", "") or "").strip()
    return notes or "Popis změn této verze není k dispozici."


def fetch_update_info(opener=None):
    """Read and validate the update manifest without touching Tk widgets."""
    opener = opener or urllib.request.urlopen
    with opener(update_check_link, timeout=3, context=tls_context()) as response:
        info = json.loads(response.read().decode("utf-8"))
    if not isinstance(info, dict):
        raise ValueError("Aktualizační manifest nemá očekávaný formát.")
    return validate_update_info(info)


def validate_update_info(info):
    """Accept only complete metadata for this project's official HTTPS release."""
    if not isinstance(info, dict):
        raise ValueError("Aktualizační manifest nemá očekávaný formát.")
    version = str(info.get("version") or "").strip()
    if not version or any(not part.isdigit() for part in version.split(".")):
        raise ValueError("Aktualizační manifest obsahuje neplatnou verzi.")
    expected_url = f"{release_download_prefix}{version}/PlayoffSetup_{version}.exe"
    installer_url = str(info.get("url") or "").strip()
    if installer_url != expected_url:
        raise ValueError("Aktualizační manifest neukazuje na očekávaný HTTPS release Playoff.")
    sha256 = str(info.get("sha256") or "").strip().lower()
    if len(sha256) != 64 or any(char not in "0123456789abcdef" for char in sha256):
        raise ValueError("Aktualizační manifest neobsahuje platný SHA-256 součet.")
    try:
        size = int(info.get("size"))
    except (TypeError, ValueError):
        size = 0
    if size <= 0:
        raise ValueError("Aktualizační manifest neobsahuje platnou velikost instalátoru.")
    validated = dict(info)
    validated.update({"version": version, "url": installer_url, "sha256": sha256, "size": size})
    return validated


TEAM_TABLE_DEFAULT_TITLE = "Účastníci soutěže"
TEAM_TABLE_DEFAULT_HEADERS = ("ID", "Škola / adresa školy", "Jméno soutěžícího", "Nejlepší čas jízdy")
LAPS_DEFAULT_HEADERS = ("ID", "Jízda", "Vloženo", "Čas", "Platnost")


def normalize_laps_headers(value):
    value = value if isinstance(value, dict) else {}
    result = {}
    for lane in ("a", "b"):
        raw = value.get(lane)
        raw = raw if isinstance(raw, (list, tuple)) else ()
        result[lane] = [str(raw[i]).strip() if i < len(raw) and raw[i] is not None and str(raw[i]).strip() else default
                        for i, default in enumerate(LAPS_DEFAULT_HEADERS)]
    return result
TEAM_RECORD_FIELDS = ("id", "school", "participant", "best_time")
DEFAULT_LINE_WIDTH = 4


def normalize_team_record(record):
    """Return a backward-compatible team record with all display fields."""
    record = record if isinstance(record, dict) else {}
    school = record.get("school", record.get("desc", ""))
    return {
        "id": str(record.get("id", "") or ""),
        "school": str(school or ""),
        "participant": str(record.get("participant", "") or ""),
        "best_time": str(record.get("best_time", "") or ""),
    }


def normalize_team_records(records):
    return [normalize_team_record(record) for record in (records or [])]


def team_record_from_excel_row(row):
    """Read two to four optional Excel cells without discarding partial rows."""
    values = list(row or ())[:len(TEAM_RECORD_FIELDS)]
    values.extend([None] * (len(TEAM_RECORD_FIELDS) - len(values)))
    return dict(zip(
        TEAM_RECORD_FIELDS,
        ("" if value is None else str(value) for value in values),
    ))


def normalize_team_table_headers(headers):
    values = list(headers or ())[:len(TEAM_TABLE_DEFAULT_HEADERS)]
    values.extend(TEAM_TABLE_DEFAULT_HEADERS[len(values):])
    return [str(value or default) for value, default in zip(values, TEAM_TABLE_DEFAULT_HEADERS)]


def team_table_best_time_font_size(table_font_size, row_height):
    """Keep the complete derived time on one compact row at every UI scale."""
    return max(9, min(12, table_font_size, row_height - 14))


def lap_is_eligible_for_best(record):
    try:
        return not bool(record.get("invalid", False)) and int(record.get("ms", 0)) >= 10000
    except (AttributeError, TypeError, ValueError):
        return False


def best_valid_lap_ms(records):
    valid_times = [int(record.get("ms", 0)) for record in records if lap_is_eligible_for_best(record)]
    return min(valid_times) if valid_times else None


def format_lap_ms(milliseconds):
    """Format milliseconds for the application without changing stored data."""
    milliseconds = max(0, int(milliseconds))
    minutes = milliseconds // 60000
    seconds = (milliseconds % 60000) // 1000
    millis = milliseconds % 1000
    return f"{minutes:02d}:{seconds:02d}:{millis:03d}"


def format_robo_generated_at(value):
    """Convert ROBO's ISO timestamp to a readable local date and time."""
    value = str(value or "").strip()
    if not value:
        return "—"
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return value
    return parsed.astimezone().strftime("%d. %m. %Y %H:%M:%S")


ROBO_IMPORT_DEFAULT_ENDPOINT = "https://pihrt.com/robo/api/v1"
ROBO_IMPORT_MAX_RESPONSE_BYTES = 1024 * 1024
ROBO_IMPORT_TIMEOUT_SECONDS = 10
ROBO_IMPORT_DEFAULT_PRE_ROUND = (9, 24, 10, 23, 11, 22, 12, 21, 13, 20, 14, 19, 15, 18, 16, 17)
ROBO_IMPORT_DEFAULT_ROUND_1 = (
    {"source": "rank", "rank": 1},
    {"source": "pre_winner", "match": 8},
    {"source": "rank", "rank": 8},
    {"source": "pre_winner", "match": 1},
    {"source": "rank", "rank": 5},
    {"source": "pre_winner", "match": 4},
    {"source": "rank", "rank": 4},
    {"source": "pre_winner", "match": 5},
    {"source": "pre_winner", "match": 6},
    {"source": "rank", "rank": 3},
    {"source": "pre_winner", "match": 3},
    {"source": "rank", "rank": 6},
    {"source": "rank", "rank": 7},
    {"source": "pre_winner", "match": 2},
    {"source": "pre_winner", "match": 7},
    {"source": "rank", "rank": 2},
)


def robo_import_default_rules():
    """Return a new copy of the default ROBO qualification bracket rules."""
    return {
        "pre_round": list(ROBO_IMPORT_DEFAULT_PRE_ROUND),
        "round_1": [dict(rule) for rule in ROBO_IMPORT_DEFAULT_ROUND_1],
    }


def normalize_robo_import_rules(value):
    """Return complete safe rules; invalid saved values fall back to the default key."""
    defaults = robo_import_default_rules()
    value = value if isinstance(value, dict) else {}
    pre_round = value.get("pre_round")
    round_1 = value.get("round_1")
    if not isinstance(pre_round, list) or len(pre_round) != 16:
        pre_round = defaults["pre_round"]
    if not isinstance(round_1, list) or len(round_1) != 16:
        round_1 = defaults["round_1"]
    try:
        pre_round = [int(rank) for rank in pre_round]
    except (TypeError, ValueError):
        pre_round = defaults["pre_round"]
    normalized_round_1 = []
    for rule, fallback in zip(round_1, defaults["round_1"]):
        if not isinstance(rule, dict):
            normalized_round_1.append(dict(fallback))
            continue
        source = rule.get("source")
        try:
            number = int(rule.get("rank" if source == "rank" else "match"))
        except (TypeError, ValueError):
            normalized_round_1.append(dict(fallback))
            continue
        if source == "rank" and number > 0:
            normalized_round_1.append({"source": "rank", "rank": number})
        elif source == "pre_winner" and 1 <= number <= 8:
            normalized_round_1.append({"source": "pre_winner", "match": number})
        else:
            normalized_round_1.append(dict(fallback))
    return {"pre_round": pre_round, "round_1": normalized_round_1}


def robo_import_rule_label(rule):
    if rule.get("source") == "pre_winner":
        return f"Vítěz předkola {rule['match']}"
    return f"Pořadí {rule['rank']}"


def validate_robo_import_rules(rules):
    """Reject ambiguous qualification keys before any network or bracket operation."""
    rules = normalize_robo_import_rules(rules)
    pre_round = rules["pre_round"]
    direct = [rule["rank"] for rule in rules["round_1"] if rule["source"] == "rank"]
    winners = [rule["match"] for rule in rules["round_1"] if rule["source"] == "pre_winner"]
    if any(rank < 1 for rank in pre_round + direct):
        raise ValueError("Pořadí týmů musí být kladné číslo.")
    if len(set(pre_round)) != len(pre_round):
        raise ValueError("Pravidlo předkola používá stejné pořadí vícekrát.")
    if len(set(pre_round + direct)) != len(pre_round + direct):
        raise ValueError("Stejný tým podle pořadí je v klíči použit vícekrát.")
    if sorted(winners) != list(range(1, 9)):
        raise ValueError("Osmifinále musí používat každého vítěze předkola právě jednou.")
    return rules


def normalize_robo_import_links(value):
    """Read persisted pre-round destinations without allowing malformed setups to fail loading."""
    links = {}
    if not isinstance(value, dict):
        return links
    for source, target in value.items():
        if not isinstance(target, dict) or target.get("side") not in ("a", "b"):
            continue
        try:
            source_index = int(source)
            match_index = int(target.get("match"))
        except (TypeError, ValueError):
            continue
        if 0 <= source_index < 8 and 0 <= match_index < 8:
            links[source_index] = {"match": match_index, "side": target["side"]}
    return links


def robo_import_plan(payload, rules):
    """Validate a ROBO v1 response and map its ranking to the configured bracket key."""
    if not isinstance(payload, dict) or payload.get("api_version") != "v1":
        raise ValueError("Server nevrátil podporovanou odpověď ROBO API v1.")
    teams = payload.get("teams")
    if not isinstance(teams, list):
        raise ValueError("Odpověď ROBO neobsahuje seznam týmů.")
    ranking = {}
    for team in teams:
        if not isinstance(team, dict) or team.get("rank") is None:
            continue
        try:
            rank = int(team["rank"])
            team_number = int(team["team_number"])
        except (KeyError, TypeError, ValueError):
            raise ValueError("ROBO v odpovědi obsahuje neplatné pořadí nebo číslo týmu.") from None
        if rank < 1 or team_number < 1:
            raise ValueError("ROBO v odpovědi obsahuje neplatné pořadí nebo číslo týmu.")
        if rank in ranking:
            raise ValueError(f"ROBO v odpovědi obsahuje pořadí {rank} vícekrát.")
        ranking[rank] = str(team_number)

    rules = validate_robo_import_rules(rules)
    required_ranks = set(rules["pre_round"])
    required_ranks.update(
        rule["rank"] for rule in rules["round_1"] if rule["source"] == "rank"
    )
    missing = sorted(rank for rank in required_ranks if rank not in ranking)
    if missing:
        raise ValueError(
            "ROBO zatím nemá zařazené potřebné pořadí: "
            + ", ".join(str(rank) for rank in missing) + "."
        )

    pre_round = list(rules["pre_round"])
    round_1 = []
    links = {}
    for position, rule in enumerate(rules["round_1"]):
        if rule["source"] == "rank":
            round_1.append(ranking[rule["rank"]])
        else:
            round_1.append("")
            links[rule["match"] - 1] = {
                "match": position // 2,
                "side": "a" if position % 2 == 0 else "b",
            }
    if len(links) != 8:
        raise ValueError("Pravidlo osmifinále musí obsahovat právě osm vítězů předkola.")
    return {
        "pre_round": [ranking[rank] for rank in pre_round],
        "round_1": round_1,
        "links": links,
        "rules": rules,
        "competition": payload.get("competition", {}),
        "generated_at": str(payload.get("generated_at", "")),
    }


def robo_import_url(endpoint, api_key):
    endpoint = str(endpoint or "").strip()
    api_key = str(api_key or "").strip()
    if not endpoint.startswith("https://"):
        raise ValueError("Adresa ROBO API musí začínat https://.")
    if not api_key:
        raise ValueError("Zadejte API klíč pro ROBO.")
    parts = urllib.parse.urlsplit(endpoint)
    query = dict(urllib.parse.parse_qsl(parts.query, keep_blank_values=True))
    query["key"] = api_key
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path, urllib.parse.urlencode(query), ""))


def download_robo_import(endpoint, api_key):
    """Download one bounded ROBO response without ever logging the secret URL."""
    request = urllib.request.Request(
        robo_import_url(endpoint, api_key),
        headers={"Accept": "application/json", "User-Agent": "Playoff"},
    )
    try:
        with urllib.request.urlopen(
            request,
            timeout=ROBO_IMPORT_TIMEOUT_SECONDS,
            context=tls_context(),
        ) as response:
            data = response.read(ROBO_IMPORT_MAX_RESPONSE_BYTES + 1)
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise ValueError(f"JSON z ROBO se nepodařilo stáhnout: {error}") from None
    if len(data) > ROBO_IMPORT_MAX_RESPONSE_BYTES:
        raise ValueError("Odpověď ROBO je příliš velká.")
    try:
        return json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ValueError("ROBO nevrátilo platný JSON.") from None


# Pillow optional
try:
    from PIL import Image, ImageDraw, ImageFont, ImageTk
    PIL_AVAILABLE = True
except Exception:
    PIL_AVAILABLE = False

# try import usb_module (the new module we added). If missing, we provide a stub.
# Always add the current folder to sys.path so that the local usb_module.py is loaded.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

try:
    import usb_module   # C:\Playoff\usb_module.py
    USB_AVAILABLE = True
except Exception as e:
    self._log("USB module error:", e)
    usb_module = None
    USB_AVAILABLE = False

# default settings
DEFAULT_BOX_W = 180
DEFAULT_BOX_H = 30
DEFAULT_H_GAP = 200
DEFAULT_V_GAP = 10
LINE_COLOR = "#0b6bd6"              # blue color
THIRD_PLACE_LINE_COLOR = "#d62828"  # red color
BOX_FILL = "#ffffff"
BOX_OUTLINE = "#000000"
TITLE_COLOR = "#000000"
CANVAS_BG_DEFAULT = "#ffffff"
# vítěz
WINNER_FILL = "#ffe06a"
WINNER_OUTLINE = "#cc9a00"
WINNER_TEXT_COLOR = "#000000"

# Default USB settings defaults (kept in setup file)
DEFAULT_USB_PORT           = ""
DEFAULT_USB_BAUD           = 115200
DEFAULT_USB_TIMEOUT        = 10.0
DEFAULT_PANEL_TIMEOUT      = 10.0

DEFAULT_USB_DISPLAY_A_BAUD = 115200
DEFAULT_USB_DISPLAY_B_BAUD = 115200
DEFAULT_MATRIX_DISPLAY_A_BAUD = 115200
DEFAULT_MATRIX_DISPLAY_B_BAUD = 115200
USB_PORT_DISABLED_LABEL    = "Nepoužívat"

PANEL_CONTENT_LABELS = {
    "countdown": "Odpočet 00:00",
    "lap_a": "Stopky A",
    "lap_b": "Stopky B",
    "countdown_lap_a": "Odpočet + stopky A",
    "countdown_lap_b": "Odpočet + stopky B",
    "team_a": "Tým A a soutěžící",
    "team_b": "Tým B a soutěžící",
    "team_a_fixed": "Tým A a soutěžící – statický tým",
    "team_b_fixed": "Tým B a soutěžící – statický tým",
}
PANEL_CONTENT_KEYS = tuple(PANEL_CONTENT_LABELS)
PANEL_COMBINED_CONTENTS = {
    "countdown_lap_a": ("countdown", "lap_a"),
    "countdown_lap_b": ("countdown", "lap_b"),
}
PANEL_SCROLL_MS_OPTIONS = (20, 50, 65, 100, 150, 200, 250, 300, 400, 500, 750, 1000, 1500, 2000)
DEFAULT_SEVEN_SEGMENT_SCROLL_MS = 250
DEFAULT_MATRIX_SCROLL_MS = 65

LED_REFRESH_OPTIONS        = tuple(round(value / 10, 1) for value in range(1, 11))
DEFAULT_LED_REFRESH        = 0.1
DEFAULT_LAPS_MAX_TEAMS     = 40
LAPS_COUNTDOWN_WARNING     = 10
LAPS_COUNTDOWN_BLINK_MS    = 500
PROMO_TEXT_MAX_LENGTH      = 79
PROMO_SCROLL_MIN_MS        = 50
PROMO_SCROLL_MAX_MS        = 1000
PROMO_SCROLL_STEP_MS       = 50
DEFAULT_PROMO_SCROLL_MS    = 250
DEFAULT_PROMO_MODE         = "continuous"
PROMO_MODE_LABELS          = {
    "continuous": "Plynulá rotace (FW 1.0)",
    "firmware": "Rolování řízené panelem (SCR)",
    "static": "Statický text (TXT)",
}


def normalize_led_refresh(value):
    """Return one of the supported LED refresh intervals."""
    try:
        interval = round(float(value), 1)
    except (TypeError, ValueError):
        return DEFAULT_LED_REFRESH

    if interval in LED_REFRESH_OPTIONS:
        return interval
    return DEFAULT_LED_REFRESH


def normalize_laps_max_teams(value, default=DEFAULT_LAPS_MAX_TEAMS):
    """Return a valid even LAPS team maximum or the supplied default."""
    try:
        maximum = int(value)
    except (TypeError, ValueError):
        return default
    if maximum < 2 or maximum % 2:
        return default
    return maximum


def normalize_laps_team_history(history):
    """Normalize saved per-team LAPS records while preserving valid history."""
    if not isinstance(history, dict):
        return {}

    normalized = {}
    for raw_team_id, raw_state in history.items():
        try:
            team_id = int(raw_team_id)
        except (TypeError, ValueError):
            continue
        if team_id < 1 or not isinstance(raw_state, dict):
            continue

        records = []
        used_rides = set()
        next_available_ride = 1
        raw_records = raw_state.get("records", [])
        if not isinstance(raw_records, list):
            raw_records = []
        for raw_record in raw_records:
            if not isinstance(raw_record, dict):
                continue
            try:
                ride = int(raw_record.get("ride", next_available_ride))
            except (TypeError, ValueError):
                ride = next_available_ride
            if ride < 1 or ride in used_rides:
                while next_available_ride in used_rides:
                    next_available_ride += 1
                ride = next_available_ride
            try:
                milliseconds = max(0, int(raw_record.get("ms", 0)))
            except (TypeError, ValueError):
                milliseconds = 0
            used_rides.add(ride)
            next_available_ride = max(next_available_ride, ride + 1)
            records.append({
                "id": team_id,
                "ride": ride,
                "date": str(raw_record.get("date", "") or ""),
                "time": str(raw_record.get("time", "") or ""),
                "ms": milliseconds,
                "invalid": bool(raw_record.get("invalid", False)),
            })

        try:
            saved_next_ride = int(raw_state.get("next_ride", next_available_ride))
        except (TypeError, ValueError):
            saved_next_ride = next_available_ride
        normalized[str(team_id)] = {
            "records": records,
            "next_ride": max(1, next_available_ride, saved_next_ride),
        }
    return normalized


def validate_promo_text(value):
    """Validate text supported by the seven-segment display firmware."""
    text = str(value or "")
    if not text.strip():
        text = ""
    if len(text) > PROMO_TEXT_MAX_LENGTH:
        return False, text, f"Text může mít nejvýše {PROMO_TEXT_MAX_LENGTH} znaků."
    if any(ord(char) < 32 or ord(char) > 126 for char in text):
        return False, text, "Použijte pouze základní znaky bez diakritiky."
    return True, text, ""


def normalize_promo_mode(value):
    mode = str(value or "").strip().lower()
    if mode in PROMO_MODE_LABELS:
        return mode
    return DEFAULT_PROMO_MODE


def normalize_panel_content(value, default="countdown"):
    content = str(value or "").strip().lower()
    return content if content in PANEL_CONTENT_KEYS else default


def normalize_panel_scroll_ms(value, default):
    """Return a panel scrolling period supported by both display firmwares."""
    try:
        value = int(value)
    except (TypeError, ValueError):
        return default
    return min(PANEL_SCROLL_MS_OPTIONS, key=lambda option: abs(option - value))


def normalize_panel_timeout(value, default=DEFAULT_PANEL_TIMEOUT):
    """Return a safe per-panel serial read timeout in seconds."""
    try:
        timeout = float(value)
    except (TypeError, ValueError):
        return default
    return min(30.0, max(0.05, timeout))


def load_panel_content_modes(data, name, default):
    """Load separate PLAYOFF/LAPS choices while keeping older saved files valid."""
    legacy = normalize_panel_content(data.get(name), default)
    playoff_content = normalize_panel_content(data.get(f"{name}_playoff"), legacy)
    laps_content = normalize_panel_content(data.get(f"{name}_laps"), legacy)
    return playoff_content, laps_content


def panel_uses_content(content, target):
    """Return whether one configured panel needs updates of a source value."""
    return target == content or target in PANEL_COMBINED_CONTENTS.get(content, ())


def normalize_promo_scroll_ms(value):
    """Return a supported promo scroll interval in milliseconds."""
    try:
        interval = int(round(float(value)))
    except (TypeError, ValueError):
        return DEFAULT_PROMO_SCROLL_MS
    interval = max(PROMO_SCROLL_MIN_MS, min(PROMO_SCROLL_MAX_MS, interval))
    steps = round((interval - PROMO_SCROLL_MIN_MS) / PROMO_SCROLL_STEP_MS)
    return PROMO_SCROLL_MIN_MS + steps * PROMO_SCROLL_STEP_MS


def promo_display_window(text, position, width=7):
    """Return a circular display window while preserving intentional spaces."""
    text = str(text or "")
    if not text or width <= 0:
        return " " * max(0, width)
    return "".join(text[(position + offset) % len(text)] for offset in range(width))


def normalize_usb_port_choice(value):
    """Convert the disabled UI choice to the empty persisted port value."""
    port = str(value or "").strip()
    disabled_labels = {i18n.translate(language, 'usb.disabled') for language in i18n.LANGUAGES}
    if port in disabled_labels:
        return ""
    return port


def usb_port_choice(port):
    """Return the value displayed in a USB port combobox."""
    return str(port or "").strip() or USB_PORT_DISABLED_LABEL


def find_usb_port_conflict(gate_port, display_port_a, display_port_b, matrix_port_a="", matrix_port_b=""):
    """Return the first duplicate active COM port assignment, if any."""
    assignments = (
        ("Měřící brána", normalize_usb_port_choice(gate_port)),
        ("LED displej ID-1", normalize_usb_port_choice(display_port_a)),
        ("LED displej ID-2", normalize_usb_port_choice(display_port_b)),
        ("Maticový displej ID-3", normalize_usb_port_choice(matrix_port_a)),
        ("Maticový displej ID-4", normalize_usb_port_choice(matrix_port_b)),
    )
    used = {}
    for device_name, port in assignments:
        if not port:
            continue
        key = port.casefold()
        if key in used:
            return port, used[key], device_name
        used[key] = device_name
    return None


def classify_usb_devices(port_details, gate_port="", display_port_a="", display_port_b="", matrix_port_a="", matrix_port_b=""):
    """Classify visible serial ports without opening or resetting the devices."""
    details_by_port = {
        str(item.get("device") or "").strip(): item
        for item in port_details
        if str(item.get("device") or "").strip()
    }
    assignments = {
        "gate": normalize_usb_port_choice(gate_port),
        "display_a": normalize_usb_port_choice(display_port_a),
        "display_b": normalize_usb_port_choice(display_port_b),
        "matrix_a": normalize_usb_port_choice(matrix_port_a),
        "matrix_b": normalize_usb_port_choice(matrix_port_b),
    }
    claimed = {port.casefold() for port in assignments.values() if port}

    detected_gates = []
    detected_displays = []
    for key in ("display_a", "display_b", "matrix_a", "matrix_b"):
        port = assignments[key]
        if port and port in details_by_port and port not in detected_displays:
            detected_displays.append(port)
    if assignments["gate"] and assignments["gate"] in details_by_port:
        detected_gates.append(assignments["gate"])

    for port, item in details_by_port.items():
        if port.casefold() in claimed:
            continue
        identity = " ".join(
            str(item.get(key) or "")
            for key in ("description", "hwid")
        ).casefold()
        if not assignments["gate"] and "mega" in identity:
            detected_gates.append(port)
            claimed.add(port.casefold())
            continue
        if "nano" in identity:
            detected_displays.append(port)
            claimed.add(port.casefold())

    result = {}
    for key, port in assignments.items():
        result[key] = {
            "port": port,
            "found": bool(port and port in details_by_port),
            "details": details_by_port.get(port, {}),
        }

    result["unassigned"] = [
        item for port, item in details_by_port.items()
        if port.casefold() not in claimed
    ]
    result["detected_gates"] = detected_gates
    result["detected_displays"] = detected_displays
    return result


def laps_countdown_position(canvas_width, canvas_height, timer_height):
    """Return the bottom-center canvas position for the LAPS countdown."""
    timer_height = max(1, timer_height)
    return (
        canvas_width / 2,
        max(timer_height / 2 + 10, canvas_height - timer_height / 2 - 20),
    )

# --- Data classes ---
class Slot:
    def __init__(self, text=""):
        self.text = text

class Match:
    def __init__(self, a=None, b=None):
        self.a = a if a else Slot()
        self.b = b if b else Slot()

class Bracket:
    def __init__(self, team_list, pre_round_list, use_pre_round=False):
        """team_list: list of initial team names (may be empty strings)"""
        self.use_pre_round = use_pre_round
        self.team_count = max(0, int(len(team_list)))
        self.pre_count = max(0, int(len(pre_round_list)))
        self.rounds = []  # list of lists of Match
        self.titles = []
        self.pre_rounds = []
        self.pre_titles = []
        if use_pre_round:
            self._build_pre(pre_round_list)
        self._build(team_list)

    def _build_pre(self, pre_round_list):
        self.pre_rounds = []
        self.pre_titles = ["Předkolo"]
        first_round_match_count = math.ceil(len(pre_round_list) / 2)
        matches = []
        for i in range(first_round_match_count):
            matches.append(Match(Slot(""), Slot("")))
        self.pre_rounds.append(matches)

    def _build(self, team_list):
        self.rounds = []
        self.titles = []
        # initial round: pair teams sequentially, allowing last single
        teams = list(team_list)
        teams = [str(t) if t is not None else "" for t in teams]

        # first round matches: ceil(n/2)
        first_matches = math.ceil(len(teams) / 2) if len(teams) > 0 else 1
        matches0 = []
        for i in range(first_matches):
            a_idx = 2 * i
            b_idx = 2 * i + 1
            a = Slot(teams[a_idx]) if a_idx < len(teams) else Slot("")
            b = Slot(teams[b_idx]) if b_idx < len(teams) else Slot("")
            matches0.append(Match(a, b))
        self.rounds.append(matches0)
        self.titles.append("Kolo 1")

        # build subsequent rounds until 1 match
        prev_matches = matches0
        r = 1
        while len(prev_matches) > 1:
            next_count = math.ceil(len(prev_matches) / 2)
            next_matches = [Match() for _ in range(next_count)]
            self.rounds.append(next_matches)
            # default title
            if next_count == 1:
                self.titles.append("Finále")
            else:
                self.titles.append(f"Kolo {r+1}")
            prev_matches = next_matches
            r += 1
        # --- Winner ---
        # last real round = final → add a round with one slot
        winner_match = Match(Slot(""), Slot(""))
        self.rounds.append([winner_match])
        self.titles.append("Vítěz")            

    def rounds_count(self):
        return len(self.rounds)

# --- App ---
class PlayoffApp:
    def __init__(self, root):
        self.language = load_saved_language()
        sounds.set_language(self.language)
        self.sound_settings = sounds.normalize_sounds(None)
        self.laps_sound_warning_seconds = 10
        self.laps_sound_warning_played = False
        self.sound_usb_states = {}
        self.sound_player = sounds.SoundPlayer()
        self.media_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="PlayoffMedia")
        self.media_job = None
        self.root = root
        root.title(self.t('app.title'))
        self.debug_events = deque(maxlen=800)
        self.debug_lock = threading.Lock()
        self.record_debug_event(f"Aplikace spuštěna, verze {APP_current}.")

        # state
        self.bracket = None
        self.current_winner = ""
        self.bg_path = None
        self.bg_image = None
        self.bg_tk = None
        self.canvas_bg = CANVAS_BG_DEFAULT
        self.line_width = DEFAULT_LINE_WIDTH  # normal/thick
        self.font_scale = "large"     # small/medium/large
        self.odd_behavior = "manual"  # auto/manual/waiting
        self.lock_edit = False
        self.projector_mode = False
        self.enable_timer = True
        self.timer_value = '05:00'
        self.timer_running = False
        self.race_active = False
        self.timer_blink = False
        self.current_seconds = 0
        self.timer_start_mode = "ok"  # "start" | "ok"  
        self.laps_countdown_running = False
        self.laps_countdown_seconds = self.time_to_seconds(self.timer_value)
        self.laps_countdown_after_id = None
        self.laps_countdown_blink_after_id = None
        self.laps_countdown_blink_state = False
        self.team_names = []          # Team naming database
        self.team_table_title = TEAM_TABLE_DEFAULT_TITLE
        self.team_table_headers = list(TEAM_TABLE_DEFAULT_HEADERS)
        self.laps_headers = normalize_laps_headers(None)
        self.pre_round_enabled = True
        self.robo_import_endpoint = ROBO_IMPORT_DEFAULT_ENDPOINT
        self.robo_import_api_key = ""
        self.robo_import_rules = robo_import_default_rules()
        self.robo_import_links = {}
        self.third_place_enabled = True
        self.third_place_title = "3. místo"
        self.lap_timer_enabled = True
        self.lap_timer_var = tk.BooleanVar(value=self.lap_timer_enabled)
        self.lap_time_a = 0   # ms
        self.lap_time_b = 0   # ms
        self.lap_time_a_var = tk.StringVar(value="A 00:00:000")
        self.lap_time_b_var = tk.StringVar(value="B 00:00:000")
        self.lap_running_a = False
        self.lap_running_b = False
        self.lap_after_id = None
        self.live_led_enabled = False
        self.live_led_refresh = DEFAULT_LED_REFRESH
        self.live_led_var = tk.BooleanVar(value=self.live_led_enabled)
        self.live_led_refresh_var = tk.StringVar(value=f"{self.live_led_refresh:.1f}")
        self.live_led_next_send = {display_id: 0.0 for display_id in range(1, 5)}
        self.promo_text = ""
        self.promo_mode = DEFAULT_PROMO_MODE
        self.promo_scroll_ms = DEFAULT_PROMO_SCROLL_MS
        self.promo_active = False
        self.promo_scroll_position = 0
        self.promo_after_id = None
        self.font_scale_var = tk.StringVar(value=self.font_scale)
        self.odd_behavior_var = tk.StringVar(value=self.odd_behavior)
        self.line_width_var = tk.IntVar(value=self.line_width)
        self.timer_menu_var = tk.BooleanVar(value=self.enable_timer)
        self.timer_start_mode_var = tk.StringVar(value=self.timer_start_mode)
        self.pre_round_var = tk.BooleanVar(value=self.pre_round_enabled)
        self.third_place_var = tk.BooleanVar(value=self.third_place_enabled)

        self.third_place = {"a": "", "b": "", "winner": ""}        

        # USB manager (from usb_module)
        if USB_AVAILABLE:
            try:
                self.usb = usb_module.USBManager(self)
            except Exception:
                self.usb = None
        else:
            self.usb = None
        # Gate and panels are restored independently after a USB reconnect.
        self.gate_sync_state = "disconnected"
        self.gate_sync_pending = False
        self.gate_sync_ack_event = None
        self.gate_sync_expected = ""
        # A panel is green only after its current content has been resent.
        # A reconnect is asynchronous so that one unavailable panel never
        # blocks the Tkinter interface or the remaining panels.
        self.panel_sync_state = {display_id: "disconnected" for display_id in range(1, 5)}
        self.panel_sync_pending = set()
        self.panel_retry_after = {display_id: 0.0 for display_id in range(1, 5)}
        # store usb settings for saving into setup file
        self.usb_port = DEFAULT_USB_PORT
        self.usb_baud = DEFAULT_USB_BAUD
        self.usb_timeout = DEFAULT_USB_TIMEOUT

        # 7 seg LED display
        self.display_port_a = ""
        self.display_port_b = ""
        self.display_baud_a = DEFAULT_USB_DISPLAY_A_BAUD
        self.display_baud_b = DEFAULT_USB_DISPLAY_B_BAUD
        self.display_timeout_a = DEFAULT_PANEL_TIMEOUT
        self.display_timeout_b = DEFAULT_PANEL_TIMEOUT
        self.matrix_port_a = ""
        self.matrix_port_b = ""
        self.matrix_baud_a = DEFAULT_MATRIX_DISPLAY_A_BAUD
        self.matrix_baud_b = DEFAULT_MATRIX_DISPLAY_B_BAUD
        self.matrix_timeout_a = DEFAULT_PANEL_TIMEOUT
        self.matrix_timeout_b = DEFAULT_PANEL_TIMEOUT
        self.display_content_a = "lap_a"
        self.display_content_b = "lap_b"
        self.matrix_content_a = "countdown"
        self.matrix_content_b = "team_a"
        self.display_content_a_playoff = self.display_content_a
        self.display_content_a_laps = self.display_content_a
        self.display_content_b_playoff = self.display_content_b
        self.display_content_b_laps = self.display_content_b
        self.matrix_content_a_playoff = self.matrix_content_a
        self.matrix_content_a_laps = self.matrix_content_a
        self.matrix_content_b_playoff = self.matrix_content_b
        self.matrix_content_b_laps = self.matrix_content_b
        self.display_scroll_ms_a = DEFAULT_SEVEN_SEGMENT_SCROLL_MS
        self.display_scroll_ms_b = DEFAULT_SEVEN_SEGMENT_SCROLL_MS
        self.matrix_scroll_ms_a = DEFAULT_MATRIX_SCROLL_MS
        self.matrix_scroll_ms_b = DEFAULT_MATRIX_SCROLL_MS

        # view mode
        self.view_mode = "playoff"
        self.view_mode_var = tk.StringVar(value=self.view_mode)
        
        # laps mode data
        self.laps_max_teams = DEFAULT_LAPS_MAX_TEAMS
        self.laps_active_team_a = 1
        self.laps_teams = {}
        self.laps_a = []
        self.laps_b = []
        self.lap_id_a = 1
        self.lap_id_b = 1
        self._load_laps_team_pair(1, store_current=False, redraw=False)

        # Top toolbar: left settings (calls existing menu), right Start button and status label
        toolbar = tk.Frame(root)
        toolbar.pack(side='top', fill='x', padx=4, pady=4)
        ver_txt = f"app verze: {APP_current} ({APP_date})"

        # --- Settings icon (gear wheel) ---
        try:
            settings_img_path = os.path.join(BASE_PATH, "settings.ico")

            if PIL_AVAILABLE:
                img = Image.open(settings_img_path)

                if hasattr(img, "n_frames"):
                    best_pixels = 0
                    best_frame = 0
                    for i in range(img.n_frames):
                        img.seek(i)
                        w, h = img.size
                        if w * h > best_pixels:
                            best_pixels = w * h
                            best_frame = i
                    img.seek(best_frame)

                TARGET_H = 44

                w, h = img.size
                scale = TARGET_H / h
                new_w = int(w * scale)
                new_h = int(h * scale)

                img = img.resize((new_w, new_h), Image.LANCZOS)
                settings_raw = ImageTk.PhotoImage(img)

            else:
                # fallback bez Pillow
                settings_raw = tk.PhotoImage(file=settings_img_path)

            self.settings_btn = tk.Menubutton(toolbar, image=settings_raw, relief=tk.FLAT)
            self.settings_btn.image = settings_raw  # nutné pro garbage-collector

            self.settings_menu = tk.Menu(self.settings_btn, tearoff=0)
            self.settings_btn.config(menu=self.settings_menu)
            self.settings_btn.pack(side='left', padx=4)
            self._create_header_info(toolbar, ver_txt)

            # --- USB STATUS INDICATOR ---
            self.usb_status_canvas = tk.Canvas(toolbar, width=12, height=12, highlightthickness=0, bd=0, bg=toolbar.cget("bg"))
            self.usb_status_id = self.usb_status_canvas.create_oval(2, 2, 10, 10, fill="red", outline="red")
            self.usb_status_canvas.pack(side="left", padx=(10, 2))

            self.usb_status_label = tk.Label(toolbar, text="GATE", fg="#333333", font=("Arial", 8, "bold"))
            self.usb_status_label.pack(side="left", padx=(0, 10))

            # --- DISPLAY ID-1 STATUS ---
            self.disp1_status_canvas = tk.Canvas(
                toolbar,
                width=12,
                height=12,
                highlightthickness=0,
                bd=0,
                bg=toolbar.cget("bg")
            )

            self.disp1_status_id = self.disp1_status_canvas.create_oval(
                2, 2, 10, 10,
                fill="red",
                outline="red"
            )

            self.disp1_status_canvas.pack(side="left", padx=(5, 2))

            self.disp1_status_label = tk.Label(
                toolbar,
                text="ID1",
                fg="#333333",
                font=("Arial", 8, "bold")
            )

            self.disp1_status_label.pack(side="left", padx=(0, 10))


            # --- DISPLAY ID-2 STATUS ---
            self.disp2_status_canvas = tk.Canvas(
                toolbar,
                width=12,
                height=12,
                highlightthickness=0,
                bd=0,
                bg=toolbar.cget("bg")
            )

            self.disp2_status_id = self.disp2_status_canvas.create_oval(
                2, 2, 10, 10,
                fill="red",
                outline="red"
            )

            self.disp2_status_canvas.pack(side="left", padx=(5, 2))

            self.disp2_status_label = tk.Label(
                toolbar,
                text="ID2",
                fg="#333333",
                font=("Arial", 8, "bold")
            )

            self.disp2_status_label.pack(side="left", padx=(0, 10))

            # --- MATRIX DISPLAY ID-3 STATUS ---
            self.disp3_status_canvas = tk.Canvas(toolbar, width=12, height=12, highlightthickness=0, bd=0, bg=toolbar.cget("bg"))
            self.disp3_status_id = self.disp3_status_canvas.create_oval(2, 2, 10, 10, fill="red", outline="red")
            self.disp3_status_canvas.pack(side="left", padx=(5, 2))
            self.disp3_status_label = tk.Label(toolbar, text="ID3", fg="#333333", font=("Arial", 8, "bold"))
            self.disp3_status_label.pack(side="left", padx=(0, 10))

            # --- MATRIX DISPLAY ID-4 STATUS ---
            self.disp4_status_canvas = tk.Canvas(toolbar, width=12, height=12, highlightthickness=0, bd=0, bg=toolbar.cget("bg"))
            self.disp4_status_id = self.disp4_status_canvas.create_oval(2, 2, 10, 10, fill="red", outline="red")
            self.disp4_status_canvas.pack(side="left", padx=(5, 2))
            self.disp4_status_label = tk.Label(toolbar, text="ID4", fg="#333333", font=("Arial", 8, "bold"))
            self.disp4_status_label.pack(side="left", padx=(0, 10))

            # --------------------------------------------------
            # VIEW MODE
            # --------------------------------------------------
            self.mode_frame = tk.Frame(toolbar)

            self.mode_frame.pack(
                side="left",
                padx=(20, 20)
            )

            mode_button_style = {
                "width": 10,
                "relief": "raised",
                "bd": 2,
                "cursor": "hand2",
                "padx": 8,
                "pady": 3,
                "font": ("Arial", 9),
                "highlightthickness": 0,
            }

            self.mode_playoff_btn = tk.Button(
                self.mode_frame,
                text="PLAYOFF",
                command=lambda: self.change_view_mode("playoff"),
                **mode_button_style,
            )

            self.mode_playoff_btn.pack(
                side="left",
                padx=(0, 2)
            )

            self.mode_laps_btn = tk.Button(
                self.mode_frame,
                text="LAPS",
                command=lambda: self.change_view_mode("laps"),
                **mode_button_style,
            )

            self.mode_laps_btn.pack(
                side="left"
            )

            self.promo_btn = tk.Button(
                self.mode_frame,
                text="PROMO",
                command=self.toggle_promo,
                state="disabled",
                **mode_button_style,
            )
            self.promo_btn.pack(side="left", padx=(2, 0))

            self.update_view_mode_buttons()

        except Exception as e:
            self._log("Nelze načíst settings ikonu:", e)
            self.settings_btn = tk.Menubutton(toolbar, text="⚙", relief=tk.RAISED)
            self.settings_menu = tk.Menu(self.settings_btn, tearoff=0)
            self.settings_btn.config(menu=self.settings_menu)
            self.settings_btn.pack(side='left')
            self._create_header_info(toolbar, ver_txt)


        # teams
        self.menu_icons = self.build_settings_menu_icons()
        self.settings_menu.add_command(
            label=self.t('menu.guide'),
            image=self.menu_icons['guide'],
            compound='left',
            command=self.open_competition_setup_guide,
        )
        language_menu = tk.Menu(self.settings_menu, tearoff=0)
        self.language_var = tk.StringVar(value=self.language)
        self.settings_menu.add_cascade(label=self.t('settings.language'), image=self.menu_icons['language'], compound='left', menu=language_menu)
        for code in i18n.LANGUAGES:
            language_menu.add_radiobutton(
                label=self.t(f'language.name.{code}'),
                variable=self.language_var,
                value=code,
                command=self.change_language,
            )
        self.settings_menu.add_command(
            label=self.t('menu.team_count'),
            image=self.menu_icons['teams'],
            compound='left',
            command=self.ask_team_count,
        )
        self.settings_menu.add_command(label=self.t('menu.generate_teams'), command=self.generate_from_entry)
        self.settings_menu.add_command(
            label=self.t('menu.team_names'),
            image=self.menu_icons['teams'],
            compound='left',
            command=self.open_team_naming_dialog,
        )
        self.settings_menu.add_command(label=self.t('menu.clear_content'), command=self.reset_values)
        self.settings_menu.add_command(label=self.t('menu.clear_all'), command=self.clear_all)
        self.settings_menu.add_checkbutton(label=self.t('menu.pre_round'), variable=self.pre_round_var, command=self.toggle_pre_round)
        self.settings_menu.add_checkbutton(label=self.t('menu.third_place'), variable=self.third_place_var, command=self.toggle_third_place)

        # odd behavior
        odd_menu = tk.Menu(self.settings_menu, tearoff=0)
        self.settings_menu.add_cascade(label=self.t('menu.odd_behavior'), menu=odd_menu)
        odd_menu.add_radiobutton(
            label=self.t('menu.odd_auto'),
            variable=self.odd_behavior_var,
            value='auto',
            command=lambda: self.set_odd_behavior('auto')
        )

        odd_menu.add_radiobutton(
            label=self.t('menu.odd_manual'),
            variable=self.odd_behavior_var,
            value='manual',
            command=lambda: self.set_odd_behavior('manual')
        )

        odd_menu.add_radiobutton(
            label=self.t('menu.odd_waiting'),
            variable=self.odd_behavior_var,
            value='waiting',
            command=lambda: self.set_odd_behavior('waiting')
        )

        laps_menu = tk.Menu(self.settings_menu, tearoff=0)
        self.settings_menu.add_cascade(label=self.t('menu.laps'), menu=laps_menu)
        laps_menu.add_command(
            label=self.t('menu.laps_max_teams'),
            command=self.ask_laps_max_teams,
        )
        laps_menu.add_command(
            label=self.t('menu.clear_laps'),
            command=self.clear_all_laps_history,
        )

        self.robo_import_menu = tk.Menu(self.settings_menu, tearoff=0)
        self.settings_menu.add_cascade(
            label=self.t('menu.robo_import'),
            image=self.menu_icons['teams'],
            compound='left',
            menu=self.robo_import_menu,
        )
        self.robo_import_menu.add_command(
            label=self.t('menu.robo_settings'),
            command=self.open_robo_import_settings,
        )
        self.robo_import_menu.add_separator()
        self.robo_import_menu.add_command(
            label=self.t('menu.robo_preview'),
            command=self.open_robo_import_preview,
        )
        self.robo_import_preview_menu_index = self.robo_import_menu.index('end')
        self.update_robo_import_menu_state()

        self.settings_menu.add_separator()
        self.settings_menu.add_command(
            label=self.t('menu.load_background'),
            image=self.menu_icons['background_image'],
            compound='left',
            command=self.load_bg_image,
        )
        self.settings_menu.add_command(label=self.t('menu.clear_background'), command=self.remove_bg)

        # font submenu
        font_menu = tk.Menu(self.settings_menu, tearoff=0)
        self.settings_menu.add_cascade(
            label=self.t('menu.font_size'),
            image=self.menu_icons['font'],
            compound='left',
            menu=font_menu,
        )
        font_menu.add_radiobutton(
            label=self.t('menu.small'),
            variable=self.font_scale_var,
            value='small',
            command=lambda: self.set_font_scale('small')
        )

        font_menu.add_radiobutton(
            label=self.t('menu.medium'),
            variable=self.font_scale_var,
            value='medium',
            command=lambda: self.set_font_scale('medium')
        )

        font_menu.add_radiobutton(
            label=self.t('menu.large'),
            variable=self.font_scale_var,
            value='large',
            command=lambda: self.set_font_scale('large')
        )
    
        self.settings_menu.add_command(
            label=self.t('menu.background_color'),
            image=self.menu_icons['palette'],
            compound='left',
            command=self.choose_canvas_bg,
        )

        # line width submenu
        lw_menu = tk.Menu(self.settings_menu, tearoff=0)
        self.settings_menu.add_cascade(
            label=self.t('menu.line_width'),
            image=self.menu_icons['line'],
            compound='left',
            menu=lw_menu,
        )
        lw_menu.add_radiobutton(
            label=self.t('menu.normal'),
            variable=self.line_width_var,
            value=2,
            command=lambda: self.set_line_width(2)
        )

        lw_menu.add_radiobutton(
            label=self.t('menu.thick'),
            variable=self.line_width_var,
            value=4,
            command=lambda: self.set_line_width(4)
        )

        self.settings_menu.add_separator()
        self.settings_menu.add_checkbutton(
            label=self.t('menu.lock_edits'),
            image=self.menu_icons['lock'],
            compound='left',
            command=self.toggle_lock_edit,
        )
        self.settings_menu.add_command(
            label=self.t('menu.load_file'),
            image=self.menu_icons['open'],
            compound='left',
            command=self.load_setup,
        )
        self.settings_menu.add_command(
            label=self.t('menu.save_file'),
            image=self.menu_icons['save'],
            compound='left',
            command=self.save_setup,
        )
        self.settings_menu.add_command(
            label=self.t('menu.save_zip'),
            image=self.menu_icons['save'],
            compound='left',
            command=self.save_portable_setup,
        )

        # timer enable
        self.settings_menu.add_separator()        
        self.timer_menu_var = tk.BooleanVar(value=self.enable_timer)
        self.settings_menu.add_checkbutton(label=self.t('menu.enable_countdown'), variable=self.timer_menu_var, command=self.on_toggle_timer)

        # timer mode
        timer_mode_menu = tk.Menu(self.settings_menu, tearoff=0)
        self.settings_menu.add_cascade(label=self.t('menu.countdown_start_mode'), menu=timer_mode_menu)

        timer_mode_menu.add_radiobutton(
            label=self.t('menu.countdown_after_start'),
            variable=self.timer_start_mode_var,
            value='start',
            command=lambda: self.set_timer_start_mode('start')
        )

        timer_mode_menu.add_radiobutton(
            label=self.t('menu.countdown_after_ok'),
            variable=self.timer_start_mode_var,
            value='ok',
            command=lambda: self.set_timer_start_mode('ok')
        )

        self.settings_menu.add_checkbutton(
            label=self.t('menu.lap_timer'),
            variable=self.lap_timer_var,
            command=self.on_toggle_lap_timer
        )

        self.settings_menu.add_checkbutton(
            label=self.t('menu.live_led'),
            variable=self.live_led_var,
            command=self.on_toggle_live_led
        )
        self.settings_menu.add_command(
            label=self.t('menu.promo_text'),
            command=self.open_promo_text_dialog
        )

        led_refresh_menu = tk.Menu(self.settings_menu, tearoff=0)
        self.settings_menu.add_cascade(label=self.t('menu.refresh_rate'), menu=led_refresh_menu)
        for interval in LED_REFRESH_OPTIONS:
            led_refresh_menu.add_radiobutton(
                label=f"{interval:.1f} s",
                variable=self.live_led_refresh_var,
                value=f"{interval:.1f}",
                command=self.on_set_live_led_refresh
            )

        self.settings_menu.add_separator()
        self.settings_menu.add_command(
            label=self.t('menu.usb_settings'),
            image=self.menu_icons['usb'],
            compound='left',
            command=self.open_usb_dialog,
        )
        self.settings_menu.add_command(
            label=self.t('menu.sounds'),
            image=self.menu_icons['speaker'],
            compound='left',
            command=self.open_sounds_dialog,
        )

        self.settings_menu.add_separator()
        self.settings_menu.add_command(
            label=self.t('menu.export_playoff_pdf'),
            image=self.menu_icons['pdf'],
            compound='left',
            command=self.export_pdf,
        )
        self.settings_menu.add_command(
            label=self.t('menu.export_laps_pdf'),
            image=self.menu_icons['pdf'],
            compound='left',
            command=self.export_laps_pdf,
        )

        # Fullscreen mode toggle
        self.fullscreen_var = tk.BooleanVar(value=self.projector_mode)
        self.settings_menu.add_checkbutton(
            label=self.t('menu.fullscreen'),
            image=self.menu_icons['fullscreen'],
            compound='left',
            variable=self.fullscreen_var,
            command=self.toggle_projector
        )

        self.settings_menu.add_command(
            label=self.t('menu.help'),
            image=self.menu_icons['help'],
            compound='left',
            command=self.show_help,
        )
        self.settings_menu.add_command(
            label=self.t('menu.debug'),
            image=self.menu_icons['debug'],
            compound='left',
            command=self.open_debug_dialog,
        )
        
        self.settings_menu.add_command(
            label=self.t('menu.check_updates'),
            image=self.menu_icons['update'],
            compound='left',
            command=self.check_for_update,
        )

        self.settings_btn.config(menu=self.settings_menu)
        self.update_edit_lock_status()

        spacer = tk.Label(toolbar, text='')
        spacer.pack(side='left', expand=True)

        # ----- LAP TIMERS (A/B) -----
        self.lap_label_a = tk.Label(
            toolbar,
            textvariable=self.lap_time_a_var,
            font=("Consolas", 22, "bold"),
            fg="#FF8C00",
            bg="black",
            relief="ridge",
            bd=3,
            padx=12,
            pady=4
        )

        self.lap_label_b = tk.Label(
            toolbar,
            textvariable=self.lap_time_b_var,
            font=("Consolas", 22, "bold"),
            fg="#FF8C00",
            bg="black",
            relief="ridge",
            bd=3,
            padx=12,
            pady=4
        )

        # default hidden
        self.lap_label_a.pack_forget()
        self.lap_label_b.pack_forget()

        # ----- Live time and date -----
        self.datetime_var = tk.StringVar(value="")
        self.datetime_label = tk.Label(toolbar, textvariable=self.datetime_var, font=("Consolas", 22, "bold"))
        self.datetime_label.pack(side='left', expand=True)

        # Start button
        self.start_btn = tk.Button(
            toolbar,
            text=self.t('common.start'),
            command=self.on_start,
            font=("Arial", 12, "bold"),   # ← larger and bold text
            padx=15,                      # ← horizontal padding
            pady=5                        # ← vertical padding
        )

        self.start_btn.pack(side='right', padx=4)
        tk.Button(toolbar, text=self.t('common.stop_sound'), command=self.sound_player.stop).pack(side="right", padx=4)
        if not USB_AVAILABLE:
            self.start_btn.config(state='disabled')
            self.status_var.set(self.t('status.usb_missing'))

        # top controls
        self.team_var = tk.StringVar(value="16")

        # canvas
        self.canvas = tk.Canvas(root, bg=self.canvas_bg)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind('<Configure>', lambda e: self.redraw())

        # Timer overlay (canvas create_window)
        self.timer_label = tk.Label( # timer MM:SS box size
            self.root, 
            text=self.timer_value,
            font=("Consolas", 100, "bold"), 
            bg='black', 
            fg='white',
            bd=4,         # larger margin
            relief='ridge',
            padx=20,      # horizontal inner edge
            pady=10       # vertical inner edge
        ) 
        self.timer_label.bind('<Button-1>', self.on_timer_left_click)
        self.timer_label.bind('<Button-3>', self.on_timer_right_click)
        self.timer_window = None

        self.rect_items = {}
        self.text_items = {}
        self.title_items = {}
        self.line_items = []

        # initial bracket: empty list of N empty team slots based on team_var
        try:
            n = int(self.team_var.get())
        except Exception:
            n = 16

        self.update_datetime()
        self.apply_lap_timer_visibility()
        # Startup checks stay silent and run outside Tk's event loop. The menu
        # command still reports a manual check explicitly.
        self.check_for_update(manual=False)
        
        # automatic USB check every 1.5 s
        self.root.after(1500, self.auto_check_usb)

        root.bind('<Escape>', lambda e: self.exit_fullscreen())

        # try load usb settings from previous setup file if available
        try:
            settings_path = os.path.join(
                os.path.expanduser('~'),
                '.playoff_settings.json'
            )

            if os.path.exists(settings_path):
                with open(settings_path, 'r', encoding='utf-8') as f:
                    s = json.load(f)

                self.load_sound_settings(s)
                self.bg_path = s.get('bg_path')
                self.restore_background()
                self.usb_port = s.get('usb_port', self.usb_port)
                self.usb_baud = s.get('usb_baud', self.usb_baud)
                self.usb_timeout = s.get('usb_timeout', self.usb_timeout)
                self.display_port_a = s.get('display_port_a', self.display_port_a)
                self.display_port_b = s.get('display_port_b', self.display_port_b)
                self.display_baud_a = s.get('display_baud_a', self.display_baud_a)
                self.display_baud_b = s.get('display_baud_b', self.display_baud_b)
                self.display_timeout_a = normalize_panel_timeout(s.get('display_timeout_a'), self.display_timeout_a)
                self.display_timeout_b = normalize_panel_timeout(s.get('display_timeout_b'), self.display_timeout_b)
                self.matrix_port_a = s.get('matrix_port_a', self.matrix_port_a)
                self.matrix_port_b = s.get('matrix_port_b', self.matrix_port_b)
                self.matrix_baud_a = s.get('matrix_baud_a', self.matrix_baud_a)
                self.matrix_baud_b = s.get('matrix_baud_b', self.matrix_baud_b)
                self.matrix_timeout_a = normalize_panel_timeout(s.get('matrix_timeout_a'), self.matrix_timeout_a)
                self.matrix_timeout_b = normalize_panel_timeout(s.get('matrix_timeout_b'), self.matrix_timeout_b)
                self.display_scroll_ms_a = normalize_panel_scroll_ms(s.get('display_scroll_ms_a'), DEFAULT_SEVEN_SEGMENT_SCROLL_MS)
                self.display_scroll_ms_b = normalize_panel_scroll_ms(s.get('display_scroll_ms_b'), DEFAULT_SEVEN_SEGMENT_SCROLL_MS)
                self.matrix_scroll_ms_a = normalize_panel_scroll_ms(s.get('matrix_scroll_ms_a'), DEFAULT_MATRIX_SCROLL_MS)
                self.matrix_scroll_ms_b = normalize_panel_scroll_ms(s.get('matrix_scroll_ms_b'), DEFAULT_MATRIX_SCROLL_MS)
                self.display_content_a = normalize_panel_content(s.get('display_content_a'), 'lap_a')
                self.display_content_b = normalize_panel_content(s.get('display_content_b'), 'lap_b')
                self.matrix_content_a = normalize_panel_content(s.get('matrix_content_a'), 'countdown')
                self.matrix_content_b = normalize_panel_content(s.get('matrix_content_b'), 'team_a')
                self.display_content_a_playoff, self.display_content_a_laps = load_panel_content_modes(s, 'display_content_a', 'lap_a')
                self.display_content_b_playoff, self.display_content_b_laps = load_panel_content_modes(s, 'display_content_b', 'lap_b')
                self.matrix_content_a_playoff, self.matrix_content_a_laps = load_panel_content_modes(s, 'matrix_content_a', 'countdown')
                self.matrix_content_b_playoff, self.matrix_content_b_laps = load_panel_content_modes(s, 'matrix_content_b', 'team_a')
                self.enable_timer = bool(s.get('enable_timer', self.enable_timer))
                self.timer_menu_var.set(self.enable_timer)
                saved_timer_value = str(s.get('timer_value', self.timer_value))
                if self.validate_time_format(saved_timer_value):
                    self.timer_value = saved_timer_value
                self.laps_countdown_seconds = self.time_to_seconds(self.timer_value)
                self.timer_label.config(text=self.timer_value)
                self.lap_timer_enabled = bool(s.get('lap_timer_enabled', self.lap_timer_enabled))
                self.lap_timer_var.set(self.lap_timer_enabled)
                self.live_led_enabled = bool(s.get('live_led_enabled', self.live_led_enabled))
                self.live_led_var.set(self.live_led_enabled)
                self.live_led_refresh = normalize_led_refresh(
                    s.get('live_led_refresh', self.live_led_refresh)
                )
                self.live_led_refresh_var.set(f"{self.live_led_refresh:.1f}")
                self.laps_max_teams = normalize_laps_max_teams(
                    s.get('laps_max_teams', self.laps_max_teams),
                    self.laps_max_teams,
                )
                self.laps_headers = normalize_laps_headers(s.get('laps_headers'))
                promo_valid, promo_text, _promo_error = validate_promo_text(
                    s.get('promo_text', self.promo_text)
                )
                self.promo_text = promo_text if promo_valid else ""
                self.promo_mode = normalize_promo_mode(
                    s.get('promo_mode', self.promo_mode)
                )
                self.promo_scroll_ms = normalize_promo_scroll_ms(
                    s.get('promo_scroll_ms', self.promo_scroll_ms)
                )
                self.robo_import_endpoint = str(
                    s.get('robo_import_endpoint', self.robo_import_endpoint) or ROBO_IMPORT_DEFAULT_ENDPOINT
                ).strip()
                self.robo_import_api_key = str(s.get('robo_import_api_key', self.robo_import_api_key) or '')
                self.robo_import_rules = normalize_robo_import_rules(
                    s.get('robo_import_rules', self.robo_import_rules)
                )
                self.apply_lap_timer_visibility()

                self.view_mode = s.get('view_mode', 'playoff')
                self.view_mode_var.set(self.view_mode)

                self.root.after(100, self.update_view_mode_gui)

                try:
                    self.update_view_mode_buttons()
                except:
                    pass

                # A configured panel is yellow until its actual current
                # content is restored after the serial connection opens.
                for display_id in range(1, 5):
                    self.update_display_status(display_id, False)

                if self.usb:
                    try:
                        if self.usb_port:
                            self.usb.validate_and_set(
                                self.usb_port,
                                self.usb_baud,
                                self.usb_timeout
                            )

                            # The gate is marked ready only after firmware
                            # confirms the active mode through the reopened port.
                            self.gate_sync_state = "disconnected"
                            self.schedule_gate_resync()
                            self._log(f"USB AUTO CONNECT: port {self.usb_port} speed {self.usb_baud}")
                        else:
                            self.usb.disconnect()
                            self.finish_gate_resync(False)

                        # LED displays are independent of the measuring gate;
                        # opening an Arduino COM port waits for its bootloader,
                        # therefore never do it in Tk's startup thread.
                        self.initialize_configured_panels_async()
                    except Exception as e:
                        self._log("USB AUTO CONNECT ERROR:", e)
                        self.finish_gate_resync(False)

        except Exception as e:
            self._log("USB SETTINGS LOAD ERROR:", e)

        self.update_promo_button_state()
        self.update_robo_import_menu_state()

    def set_playoff_icon(self, window):
        icon_path = os.path.join(BASE_PATH, "playoff.ico")
        try:
            window.iconbitmap(icon_path)
        except Exception as exc:
            self._log(f"Ikonu okna se nepodařilo nastavit: {exc}")

    def build_settings_menu_icons(self):
        """Create small retained Tk images for the most frequently used settings actions."""
        def image():
            return tk.PhotoImage(width=16, height=16)

        def rectangle(icon, x1, y1, x2, y2, color):
            icon.put(color, to=(x1, y1, x2, y2))

        def circle(icon, center_x, center_y, radius, color):
            radius_squared = radius * radius
            for y in range(max(0, center_y - radius), min(16, center_y + radius + 1)):
                for x in range(max(0, center_x - radius), min(16, center_x + radius + 1)):
                    if (x - center_x) ** 2 + (y - center_y) ** 2 <= radius_squared:
                        icon.put(color, (x, y))

        icons = {}

        language = image()
        circle(language, 8, 8, 7, '#1976d2')
        rectangle(language, 1, 7, 15, 8, '#e3f2fd')
        rectangle(language, 7, 1, 8, 15, '#e3f2fd')
        for x, y in ((4, 4), (11, 4), (4, 11), (11, 11)):
            circle(language, x, y, 1, '#ffffff')
        icons['language'] = language

        teams = image()
        circle(teams, 8, 5, 3, '#1976d2')
        circle(teams, 4, 11, 3, '#64b5f6')
        circle(teams, 12, 11, 3, '#64b5f6')
        icons['teams'] = teams

        guide = image()
        rectangle(guide, 2, 1, 13, 14, '#ffffff')
        rectangle(guide, 2, 1, 13, 2, '#1976d2')
        rectangle(guide, 2, 1, 3, 14, '#1976d2')
        rectangle(guide, 12, 1, 13, 14, '#1976d2')
        for y in (5, 8, 11):
            circle(guide, 5, y, 1, '#43a047')
            rectangle(guide, 8, y, 11, y + 1, '#455a64')
        icons['guide'] = guide

        background_image = image()
        rectangle(background_image, 1, 2, 14, 14, '#64b5f6')
        rectangle(background_image, 2, 9, 13, 13, '#81c784')
        for x, y in ((3, 8), (4, 7), (5, 6), (6, 5), (7, 4), (8, 3), (9, 2)):
            background_image.put('#ffffff', (x, y))
        for x, y in ((10, 4), (11, 5), (12, 6), (12, 7), (11, 8), (10, 8)):
            background_image.put('#fdd835', (x, y))
        icons['background_image'] = background_image

        font_icon = image()
        for x, y in ((2, 13), (3, 9), (4, 5), (5, 2), (6, 5), (7, 9), (8, 13), (4, 9), (5, 9), (6, 9)):
            font_icon.put('#1565c0', (x, y))
        for x, y in ((10, 8), (11, 6), (12, 5), (13, 6), (14, 8), (10, 9), (14, 9), (10, 10), (11, 11), (12, 11), (13, 11), (14, 10), (14, 12)):
            font_icon.put('#ef6c00', (x, y))
        icons['font'] = font_icon

        line = image()
        rectangle(line, 1, 3, 14, 4, '#1565c0')
        rectangle(line, 1, 7, 14, 9, '#42a5f5')
        rectangle(line, 1, 12, 14, 14, '#0d47a1')
        icons['line'] = line

        palette = image()
        circle(palette, 8, 8, 7, '#f8d66d')
        circle(palette, 12, 12, 3, '#ffffff')
        circle(palette, 5, 5, 2, '#e53935')
        circle(palette, 10, 4, 2, '#1e88e5')
        circle(palette, 4, 10, 2, '#43a047')
        icons['palette'] = palette

        usb = image()
        rectangle(usb, 6, 1, 9, 11, '#455a64')
        rectangle(usb, 4, 3, 11, 7, '#78909c')
        rectangle(usb, 7, 1, 8, 3, '#bbdefb')
        rectangle(usb, 3, 10, 6, 12, '#26a69a')
        rectangle(usb, 10, 10, 13, 12, '#ffb300')
        rectangle(usb, 7, 11, 8, 15, '#455a64')
        icons['usb'] = usb

        speaker = image()
        rectangle(speaker, 1, 6, 4, 10, '#1976d2')
        for x in range(4, 8):
            rectangle(speaker, x, 9 - x, x + 1, 7 + x, '#1976d2')
        for x, y in ((10, 6), (11, 7), (11, 8), (10, 9),
                     (12, 4), (13, 5), (14, 6), (14, 9), (13, 10), (12, 11)):
            speaker.put('#f9a825', (x, y))
        icons['speaker'] = speaker

        fullscreen = image()
        rectangle(fullscreen, 1, 1, 6, 3, '#1565c0')
        rectangle(fullscreen, 1, 1, 3, 6, '#1565c0')
        rectangle(fullscreen, 10, 1, 14, 3, '#1565c0')
        rectangle(fullscreen, 12, 1, 14, 6, '#1565c0')
        rectangle(fullscreen, 1, 12, 6, 14, '#1565c0')
        rectangle(fullscreen, 1, 10, 3, 14, '#1565c0')
        rectangle(fullscreen, 10, 12, 14, 14, '#1565c0')
        rectangle(fullscreen, 12, 10, 14, 14, '#1565c0')
        icons['fullscreen'] = fullscreen

        open_icon = image()
        rectangle(open_icon, 1, 4, 15, 14, '#f6b73c')
        rectangle(open_icon, 1, 2, 8, 6, '#f6b73c')
        rectangle(open_icon, 2, 7, 14, 13, '#ffe08a')
        icons['open'] = open_icon

        save_icon = image()
        rectangle(save_icon, 2, 1, 14, 15, '#1976d2')
        rectangle(save_icon, 5, 2, 11, 6, '#e3f2fd')
        rectangle(save_icon, 4, 9, 12, 14, '#ffffff')
        rectangle(save_icon, 10, 2, 12, 7, '#0d47a1')
        icons['save'] = save_icon

        lock = image()
        rectangle(lock, 3, 7, 13, 15, '#f9a825')
        rectangle(lock, 4, 8, 12, 14, '#ffd54f')
        for x in range(5, 11):
            for y in range(1, 9):
                if 10 <= (x - 8) ** 2 + (y - 7) ** 2 <= 20:
                    lock.put('#455a64', (x, y))
        rectangle(lock, 7, 10, 9, 13, '#5d4037')
        icons['lock'] = lock

        pdf = image()
        rectangle(pdf, 3, 1, 13, 15, '#d32f2f')
        rectangle(pdf, 4, 2, 11, 13, '#fbe9e7')
        rectangle(pdf, 5, 5, 10, 7, '#d32f2f')
        rectangle(pdf, 5, 9, 11, 10, '#ef5350')
        rectangle(pdf, 5, 11, 9, 12, '#ef5350')
        icons['pdf'] = pdf

        help_icon = image()
        circle(help_icon, 8, 8, 7, '#1976d2')
        for x, y in ((6, 5), (7, 4), (8, 4), (9, 5), (9, 6), (8, 7), (7, 8), (7, 9), (7, 11)):
            help_icon.put('#ffffff', (x, y))
        icons['help'] = help_icon

        update = image()
        for x, y in ((5, 2), (6, 2), (7, 2), (8, 2), (9, 3), (10, 4), (11, 5), (11, 6), (10, 11), (9, 12), (8, 13), (7, 13), (6, 13), (5, 12), (4, 11), (3, 10), (3, 9), (12, 3), (12, 4), (12, 5), (2, 10), (3, 11), (4, 12)):
            update.put('#388e3c', (x, y))
        rectangle(update, 10, 2, 14, 6, '#388e3c')
        rectangle(update, 2, 10, 6, 14, '#388e3c')
        icons['update'] = update

        debug = image()
        rectangle(debug, 2, 2, 13, 13, '#455a64')
        rectangle(debug, 4, 4, 11, 11, '#eceff1')
        for x, y in ((6, 6), (7, 6), (8, 6), (9, 6), (6, 8), (7, 8), (8, 8), (9, 8), (6, 10), (7, 10), (8, 10), (9, 10)):
            debug.put('#1565c0', (x, y))
        icons['debug'] = debug

        return icons

    def _now(self):
        return time.strftime("%H:%M:%S")

    def _log(self, msg: str, param=""):
        entry = f"{msg} {param}".rstrip()
        self.record_debug_event(entry)
        print(f"[playoff {self._now()}] {entry}", file=sys.stderr)

    def record_debug_event(self, message):
        """Keep a bounded, thread-safe diagnostic history without storing secrets."""
        try:
            with self.debug_lock:
                self.debug_events.append(f"{datetime.now():%d.%m.%Y %H:%M:%S}  {message}")
        except Exception:
            pass

    def open_debug_dialog(self):
        """Show live USB state, detected COM ports and the application event log."""
        dlg = tk.Toplevel(self.root)
        self.set_playoff_icon(dlg)
        dlg.title(self.t('debug.title'))
        dlg.transient(self.root)
        dlg.geometry("1050x700")

        outer = tk.Frame(dlg)
        outer.pack(fill="both", expand=True, padx=10, pady=10)
        summary_var = tk.StringVar(value=self.t('debug.loading_usb'))
        tk.Label(outer, textvariable=summary_var, justify="left", anchor="w", font=("Consolas", 10)).pack(fill="x")

        ports_frame = tk.LabelFrame(outer, text=self.t('debug.detected_ports'), padx=6, pady=5)
        ports_frame.pack(fill="x", pady=(8, 6))
        ports_text = tk.Text(ports_frame, height=6, wrap="none", font=("Consolas", 9), state="disabled")
        ports_text.pack(fill="x")

        log_frame = tk.LabelFrame(outer, text=self.t('debug.events'), padx=6, pady=5)
        log_frame.pack(fill="both", expand=True, pady=(0, 8))
        scrollbar = tk.Scrollbar(log_frame)
        scrollbar.pack(side="right", fill="y")
        log_text = tk.Text(log_frame, wrap="none", yscrollcommand=scrollbar.set, font=("Consolas", 9), state="disabled")
        log_text.pack(side="left", fill="both", expand=True)
        scrollbar.config(command=log_text.yview)

        def clear_log():
            with self.debug_lock:
                self.debug_events.clear()
            self.record_debug_event("Historie debug událostí byla vymazána ručně.")

        def probe_usb():
            if not self.usb:
                self.record_debug_event("USB test nelze spustit: USB modul není dostupný.")
                return

            def worker():
                self.record_debug_event("Začíná diagnostický PING panelů ID-1 až ID-4.")
                for display_id in self.configured_display_ids():
                    success, detail = self.usb.probe_display(display_id)
                    self.record_debug_event(f"ID-{display_id} PING: {'PONG' if success else 'CHYBA'} – {detail}")
                if self.usb.handler.is_open():
                    try:
                        self.usb.handler.send(b"ping\n")
                        self.record_debug_event("GATE PING odeslán; odpověď pong je v historii, pokud je v bráně nahrán firmware s podporou PING.")
                    except Exception as error:
                        self.record_debug_event(f"GATE PING chyba: {error}")
                else:
                    self.record_debug_event("GATE PING přeskočen: brána není otevřená.")

            threading.Thread(target=worker, daemon=True).start()

        buttons = tk.Frame(outer)
        buttons.pack(fill="x", side="bottom")
        tk.Button(buttons, text=self.t('debug.clear_history'), command=clear_log).pack(side="left")
        tk.Button(buttons, text=self.t('debug.test_usb'), command=probe_usb).pack(side="left", padx=6)
        tk.Button(buttons, text=self.t('common.close'), command=dlg.destroy).pack(side="right")

        def refresh():
            if not dlg.winfo_exists():
                return
            snapshot = self.usb.diagnostic_snapshot() if self.usb else None
            if snapshot is None:
                summary_var.set(self.t('debug.usb_missing'))
                port_lines = [self.t('debug.usb_missing')]
            else:
                gate = snapshot["gate"]
                panel_parts = []
                for display_id, panel in snapshot["panels"].items():
                    state = "otevřen" if panel["open"] else "zavřen"
                    detail = panel["error"] or "bez chyby"
                    panel_parts.append(f"ID-{display_id}: {panel['port'] or 'nepoužívá se'} / {state} / {detail}")
                summary_var.set(
                    f"Aktualizováno: {snapshot['at']}\n"
                    f"GATE: {gate['port'] or 'nepoužívá se'} / {gate['baud']} Bd / {'otevřen' if gate['open'] else 'zavřen'} / čtení: {'běží' if gate['reader'] else 'stojí'}\n"
                    + "\n".join(panel_parts)
                )
                port_lines = [
                    f"{port['device']:<8} {port['description']:<35} VID:PID={port['vid'] or '-'}:{port['pid'] or '-'}  S/N={port['serial_number'] or '-'}"
                    for port in snapshot["available_ports"]
                ] or [self.t('debug.no_ports')]
            ports_text.config(state="normal")
            ports_text.delete("1.0", tk.END)
            ports_text.insert("1.0", "\n".join(port_lines))
            ports_text.config(state="disabled")
            with self.debug_lock:
                entries = list(self.debug_events)
            log_text.config(state="normal")
            log_text.delete("1.0", tk.END)
            log_text.insert("1.0", "\n".join(entries))
            log_text.see(tk.END)
            log_text.config(state="disabled")
            dlg.after(750, refresh)

        refresh()

    def on_close(self):
        self.sound_player.close()
        self.media_executor.shutdown(wait=False, cancel_futures=True)
        if self.usb:
            self.usb.disconnect_displays()
            self.usb.disconnect()
        self.root.destroy()

    def update_third_place_from_semifinal(self):
        if not self.bracket or not self.third_place_enabled:
            return

        rounds = self.bracket.rounds

        if len(rounds) < 3:
            return

        semifinal_round = len(rounds) - 3
        final_round = len(rounds) - 2

        semifinal_matches = rounds[semifinal_round]
        final_match = rounds[final_round][0]

        losers = []

        for m_idx, match in enumerate(semifinal_matches):
            a = match.a.text.strip()
            b = match.b.text.strip()

            finalist_a = final_match.a.text.strip()
            finalist_b = final_match.b.text.strip()

            if a == finalist_a or a == finalist_b:
                loser = b
            elif b == finalist_a or b == finalist_b:
                loser = a
            else:
                loser = ""

            if loser:
                losers.append(loser)

        if len(losers) >= 2:
            self.third_place["a"] = losers[0]
            self.third_place["b"] = losers[1]


    def toggle_pre_round(self):
        self.pre_round_enabled = self.pre_round_var.get()
        if not self.bracket:
            self.update_robo_import_menu_state()
            self.redraw()
            return

        if self.pre_round_enabled:
            if not self.bracket.pre_rounds:
                n = self.bracket.team_count
                pre_round_list = [""] * n
                self.bracket._build_pre(pre_round_list)
        else:
            pass

        self.update_robo_import_menu_state()

        self.redraw()

    def update_robo_import_menu_state(self):
        """Keep configuration available, but never offer a pre-round import without a pre-round."""
        if not hasattr(self, 'robo_import_menu'):
            return
        state = 'normal' if self.pre_round_enabled else 'disabled'
        self.robo_import_menu.entryconfig(self.robo_import_preview_menu_index, state=state)

    def open_robo_import_settings(self):
        dlg = tk.Toplevel(self.root)
        self.set_playoff_icon(dlg)
        dlg.title(self.t('robo.import_title'))
        dlg.transient(self.root)
        dlg.grab_set()
        dlg.geometry('900x650')
        dlg.minsize(820, 540)

        endpoint_var = tk.StringVar(value=self.robo_import_endpoint)
        api_key_var = tk.StringVar(value=self.robo_import_api_key)
        rules = normalize_robo_import_rules(self.robo_import_rules)
        pre_vars = [tk.StringVar(value=str(rank)) for rank in rules['pre_round']]
        round_vars = [tk.StringVar(value=robo_import_rule_label(rule)) for rule in rules['round_1']]

        form = tk.Frame(dlg)
        form.pack(fill='x', padx=14, pady=(14, 6))
        tk.Label(form, text=self.t('robo.api_url')).grid(row=0, column=0, sticky='w', pady=4)
        tk.Entry(form, textvariable=endpoint_var, width=72).grid(row=0, column=1, sticky='ew', pady=4)
        tk.Label(form, text=self.t('robo.api_key')).grid(row=1, column=0, sticky='w', pady=4)
        tk.Entry(form, textvariable=api_key_var, width=72, show='•').grid(row=1, column=1, sticky='ew', pady=4)
        form.columnconfigure(1, weight=1)

        tk.Label(
            dlg,
            text=self.t('robo.rules_description'),
            anchor='w',
        ).pack(fill='x', padx=14, pady=(4, 2))
        tables = tk.Frame(dlg)
        tables.pack(fill='both', expand=True, padx=14, pady=6)
        pre_frame = tk.LabelFrame(tables, text=self.t('robo.pre_round'))
        final_frame = tk.LabelFrame(tables, text=self.t('robo.round_of_16'))
        pre_frame.pack(side='left', fill='both', expand=True, padx=(0, 6))
        final_frame.pack(side='left', fill='both', expand=True, padx=(6, 0))
        tk.Label(pre_frame, text=self.t('robo.position')).grid(row=0, column=0, padx=6, pady=4)
        tk.Label(pre_frame, text=self.t('robo.rank')).grid(row=0, column=1, padx=6, pady=4)
        tk.Label(final_frame, text=self.t('robo.position')).grid(row=0, column=0, padx=6, pady=4)
        tk.Label(final_frame, text=self.t('robo.team_source')).grid(row=0, column=1, padx=6, pady=4)
        rule_choices = ([self.t('robo.rank_choice', rank=rank) for rank in range(1, 65)]
                        + [self.t('robo.pre_winner_choice', match=match) for match in range(1, 9)])
        for index, (pre_var, round_var) in enumerate(zip(pre_vars, round_vars), start=1):
            tk.Label(pre_frame, text=str(index)).grid(row=index, column=0, padx=6, pady=1)
            tk.Spinbox(pre_frame, from_=1, to=64, width=8, textvariable=pre_var).grid(
                row=index, column=1, padx=6, pady=1
            )
            tk.Label(final_frame, text=str(index)).grid(row=index, column=0, padx=6, pady=1)
            ttk.Combobox(
                final_frame, textvariable=round_var, values=rule_choices, width=24, state='readonly'
            ).grid(row=index, column=1, padx=6, pady=1, sticky='ew')

        def restore_defaults():
            defaults = robo_import_default_rules()
            for variable, rank in zip(pre_vars, defaults['pre_round']):
                variable.set(str(rank))
            for variable, rule in zip(round_vars, defaults['round_1']):
                variable.set(robo_import_rule_label(rule))

        def parse_round_rule(value):
            value = value.strip()
            for rank in range(1, 65):
                if value == self.t('robo.rank_choice', rank=rank):
                    return {'source': 'rank', 'rank': rank}
            for match in range(1, 9):
                if value == self.t('robo.pre_winner_choice', match=match):
                    return {'source': 'pre_winner', 'match': match}
            raise ValueError(self.t('robo.invalid_source'))

        def save():
            try:
                new_rules = validate_robo_import_rules({
                    'pre_round': [int(variable.get()) for variable in pre_vars],
                    'round_1': [parse_round_rule(variable.get()) for variable in round_vars],
                })
                endpoint = endpoint_var.get().strip()
                if not endpoint.startswith('https://'):
                    raise ValueError(self.t('robo.invalid_url'))
            except ValueError as error:
                messagebox.showerror(self.t('robo.settings_title'), str(error), parent=dlg)
                return
            self.robo_import_endpoint = endpoint
            self.robo_import_api_key = api_key_var.get().strip()
            self.robo_import_rules = new_rules
            self.persist_user_settings(
                robo_import_endpoint=self.robo_import_endpoint,
                robo_import_api_key=self.robo_import_api_key,
                robo_import_rules=self.robo_import_rules,
            )
            dlg.destroy()

        buttons = tk.Frame(dlg)
        buttons.pack(fill='x', padx=14, pady=(2, 14))
        tk.Button(buttons, text=self.t('robo.restore_defaults'), command=restore_defaults).pack(side='left')
        tk.Button(buttons, text=self.t('common.save'), command=save).pack(side='right', padx=(6, 0))
        tk.Button(buttons, text=self.t('common.cancel'), command=dlg.destroy).pack(side='right')
        dlg.bind('<Escape>', lambda _event: dlg.destroy())
        self.root.wait_window(dlg)

    def _robo_import_structure_error(self):
        if not self.bracket:
            return self.t('robo.bracket_required')
        if not self.pre_round_enabled or len(self.bracket.pre_rounds) != 1 or len(self.bracket.pre_rounds[0]) != 8:
            return self.t('robo.pre_round_structure_required')
        if not self.bracket.rounds or len(self.bracket.rounds[0]) != 8:
            return self.t('robo.round_of_16_structure_required')
        return ''

    def open_robo_import_preview(self):
        if not self.pre_round_enabled:
            messagebox.showwarning(
                self.t('robo.import_title'),
                self.t('robo.pre_round_required'),
            )
            return
        if self.view_mode != 'playoff':
            messagebox.showwarning(self.t('robo.import_title'), self.t('robo.playoff_mode_required'))
            return
        try:
            payload = download_robo_import(self.robo_import_endpoint, self.robo_import_api_key)
            plan = robo_import_plan(payload, self.robo_import_rules)
        except ValueError as error:
            messagebox.showerror(self.t('robo.import_title'), str(error))
            return

        dlg = tk.Toplevel(self.root)
        self.set_playoff_icon(dlg)
        dlg.title(self.t('robo.preview_title'))
        dlg.transient(self.root)
        dlg.grab_set()
        dlg.geometry('720x610')
        competition = plan['competition'] if isinstance(plan['competition'], dict) else {}
        tk.Label(
            dlg,
            text=self.t('robo.preview_created', year=competition.get('year', '—'), created_at=format_robo_generated_at(plan['generated_at'])),
            font=('Arial', 10, 'bold'),
        ).pack(anchor='w', padx=14, pady=(14, 4))
        tk.Label(
            dlg,
            text=self.t('robo.preview_description'),
            wraplength=680, justify='left',
        ).pack(anchor='w', padx=14, pady=(0, 8))
        tables = tk.Frame(dlg)
        tables.pack(fill='both', expand=True, padx=14, pady=4)
        for title, values in ((self.t('robo.pre_round'), plan['pre_round']), (self.t('robo.round_of_16'), plan['round_1'])):
            frame = tk.LabelFrame(tables, text=title)
            frame.pack(side='left', fill='both', expand=True, padx=5)
            for index, value in enumerate(values, start=1):
                if title == self.t('robo.pre_round'):
                    label = self.t('robo.rank_team', rank=plan['rules']['pre_round'][index - 1], team=value)
                else:
                    rule_label = robo_import_rule_label(plan['rules']['round_1'][index - 1])
                    label = self.t('robo.rule_team', rule=rule_label, team=value) if value else self.t('robo.rule_empty', rule=rule_label)
                tk.Label(frame, text=f'{index:>2}. {label}', anchor='w').pack(fill='x', padx=10, pady=1)

        structure_error = self._robo_import_structure_error()
        if structure_error:
            tk.Label(dlg, text=structure_error, fg='#b00020', wraplength=680, justify='left').pack(
                anchor='w', padx=14, pady=8
            )

        def confirm():
            try:
                self.apply_robo_import_plan(plan)
            except ValueError as error:
                messagebox.showerror(self.t('robo.import_title'), str(error), parent=dlg)
                return
            dlg.destroy()
            messagebox.showinfo(self.t('robo.import_title'), self.t('robo.imported'))

        buttons = tk.Frame(dlg)
        buttons.pack(fill='x', padx=14, pady=14)
        tk.Button(buttons, text=self.t('common.close'), command=dlg.destroy).pack(side='right')
        tk.Button(buttons, text=self.t('robo.confirm_and_fill'), command=confirm, state='disabled' if structure_error else 'normal').pack(side='right', padx=(0, 6))
        dlg.bind('<Escape>', lambda _event: dlg.destroy())
        self.root.wait_window(dlg)

    def apply_robo_import_plan(self, plan):
        if not self.pre_round_enabled:
            raise ValueError(self.t('robo.pre_round_required'))
        structure_error = self._robo_import_structure_error()
        if structure_error:
            raise ValueError(structure_error)
        for index, match in enumerate(self.bracket.pre_rounds[0]):
            match.a.text = plan['pre_round'][index * 2]
            match.b.text = plan['pre_round'][index * 2 + 1]
        for match, left, right in zip(self.bracket.rounds[0], plan['round_1'][::2], plan['round_1'][1::2]):
            match.a.text = left
            match.b.text = right
        self.robo_import_links = {int(source): dict(target) for source, target in plan['links'].items()}
        self.redraw()

    def promote_pre_round(self, match_index, side):
        if not self.bracket or match_index not in self.robo_import_links:
            messagebox.showwarning(self.t('robo.pre_round_title'), self.t('robo.no_target'))
            return
        match = self.bracket.pre_rounds[0][match_index]
        winner = match.a.text.strip() if side == 'a' else match.b.text.strip()
        if not winner:
            messagebox.showwarning(self.t('robo.pre_round_title'), self.t('bracket.empty_slot_warning'))
            return
        target_info = self.robo_import_links[match_index]
        target_match = self.bracket.rounds[0][target_info['match']]
        target = target_match.a if target_info['side'] == 'a' else target_match.b
        if target.text and target.text != winner:
            if not messagebox.askyesno(self.t('bracket.overwrite_title'), self.t('robo.overwrite_target')):
                return
        target.text = winner
        self.play_sound("click")
        self.redraw()

    def check_for_update(self, manual=True):
        """Check in a worker so a slow network never blocks the competition UI."""
        if getattr(self, "update_check_in_progress", False):
            if manual:
                self.status_var.set(self.t('update.already_checking'))
            return
        self.update_check_in_progress = True
        if manual:
            self.status_var.set(self.t('update.checking'))

        def worker():
            try:
                result = fetch_update_info()
                error = None
            except Exception as exc:
                result = None
                error = exc

            def finish():
                self.update_check_in_progress = False
                if error is not None:
                    self._log(f"UPDATE CHECK ERROR: {error}")
                    if manual:
                        messagebox.showwarning(self.t('update.title'), self.t('update.download_failed'))
                    return
                self.handle_update_info(result, manual=manual)

            try:
                self.root.after(0, finish)
            except tk.TclError as exc:
                self._log(f"UPDATE CHECK CALLBACK ERROR: {exc}")

        threading.Thread(target=worker, daemon=True, name="PlayoffUpdateCheck").start()

    def handle_update_info(self, info, *, manual):
        """Handle a completed update check in Tk's main thread."""
        latest = info.get("version")
        if is_newer_version(latest, APP_current):
            self._log(f"UPDATE AVAILABLE: {latest}")
            if self.ask_update_confirmation(latest, update_notes_text(info)):
                # path to the file to be updated
                if getattr(sys, 'frozen', False):
                    # runs as EXE
                    exe_path = sys.executable
                    app_dir = os.path.dirname(sys.executable)
                else:
                    # runs as .py
                    exe_path = os.path.abspath(__file__)
                    app_dir = os.path.dirname(exe_path)

                updater = os.path.join(app_dir, "updater.exe")

                try:
                    if not os.path.isfile(updater):
                        raise FileNotFoundError(self.t('update.updater_missing', path=updater))
                    updater_command = build_updater_command(updater, exe_path, info)
                    subprocess.Popen(updater_command, close_fds=True)
                except Exception as e:
                    messagebox.showerror(self.t('update.updater_error_title'), self.t('update.updater_error_message', error=e))
                    return

                self.root.destroy()
                sys.exit(0)
        elif manual:
            messagebox.showinfo(self.t('update.title'), self.t('update.current'))
        else:
            self._log("UPDATE CHECK: aplikace je aktuální.")

    def ask_update_confirmation(self, latest, notes):
        """Show the release notes before the user starts the installer download."""
        dlg = tk.Toplevel(self.root)
        self.set_playoff_icon(dlg)
        dlg.title(self.t('update.title'))
        dlg.transient(self.root)
        dlg.grab_set()
        dlg.resizable(False, False)

        body = tk.Frame(dlg, padx=16, pady=14)
        body.pack(fill="both", expand=True)
        tk.Label(
            body,
            text=self.t('update.available', latest=latest, current=APP_current),
            font=("Arial", 11, "bold"),
            anchor="w",
        ).pack(fill="x", pady=(0, 8))
        tk.Label(body, text=self.t('update.whats_new'), anchor="w").pack(fill="x")
        notes_box = tk.Text(body, width=64, height=7, wrap="word", padx=7, pady=6)
        notes_box.insert("1.0", notes)
        notes_box.config(state="disabled")
        notes_box.pack(fill="both", expand=True, pady=(3, 12))

        result = {"update": False}

        def choose_update():
            result["update"] = True
            dlg.destroy()

        buttons = tk.Frame(body)
        buttons.pack(fill="x")
        tk.Button(buttons, text=self.t('update.later'), width=12, command=dlg.destroy).pack(side="right")
        tk.Button(buttons, text=self.t('update.install'), width=12, command=choose_update).pack(side="right", padx=(0, 8))
        dlg.protocol("WM_DELETE_WINDOW", dlg.destroy)
        dlg.wait_window()
        return result["update"]

    def edit_pre_title(self):
        if self.lock_edit:
            return

        current = self.bracket.pre_titles[0] if self.bracket.pre_titles else "Předkolo"

        dlg = tk.Toplevel(self.root)
        self.set_playoff_icon(dlg)
        dlg.title(self.t('bracket.edit_pre_round_title'))
        dlg.transient(self.root)
        dlg.grab_set()

        tk.Label(dlg, text=self.t('bracket.title_label')).pack(padx=10, pady=(10,4))
        ent = tk.Entry(dlg, width=40)
        ent.insert(0, current)
        ent.pack(padx=10, pady=6)
        ent.focus_set()

        def on_ok():
            new = ent.get().strip()
            if not self.bracket.pre_titles:
                self.bracket.pre_titles = [new]
            else:
                self.bracket.pre_titles[0] = new
            dlg.destroy()
            self.redraw()

        tk.Button(dlg, text=self.t('common.ok'), command=on_ok).pack(pady=10)
        dlg.bind("<Return>", lambda e: on_ok())
        dlg.bind("<Escape>", lambda e: dlg.destroy())

        self.root.wait_window(dlg)

    def edit_pre_slot(self, m_idx, side):
        if self.lock_edit:
            return

        match = self.bracket.pre_rounds[0][m_idx]
        slot = match.a if side == 'a' else match.b

        dlg = tk.Toplevel(self.root)
        self.set_playoff_icon(dlg)
        dlg.title(self.t('bracket.enter_pre_round_team_title'))
        dlg.transient(self.root)
        dlg.grab_set()

        tk.Label(dlg, text=self.t('bracket.enter_team_label')).pack(padx=10, pady=(10, 4))
        ent = tk.Entry(dlg, width=40)
        ent.pack(padx=10, pady=6)
        ent.insert(0, slot.text)
        ent.focus_set()

        def on_ok():
            slot.text = ent.get()
            dlg.destroy()
            self.redraw()

        tk.Button(dlg, text=self.t('common.ok'), command=on_ok).pack(pady=10)
        dlg.bind("<Return>", lambda e: on_ok())
        dlg.bind("<Escape>", lambda e: dlg.destroy())

        self.root.wait_window(dlg)    

    def ask_team_count(self):
        dlg = tk.Toplevel(self.root)
        self.set_playoff_icon(dlg)
        dlg.title(self.t('bracket.team_count_title'))
        dlg.transient(self.root)
        dlg.grab_set()

        tk.Label(dlg, text=self.t('bracket.team_count_label')).pack(padx=10, pady=6)
        ent = tk.Entry(dlg, width=10)
        ent.insert(0, self.team_var.get())
        ent.pack(padx=10, pady=4)
        ent.focus_set()

        def on_ok():
            val = ent.get()
            if not val.isdigit() or int(val) < 1:
                messagebox.showerror(self.t('common.error'), self.t('bracket.team_count_positive'))
                return

            if not val.isdigit() or int(val) > 24:
                messagebox.showerror(self.t('common.error'), self.t('bracket.team_count_maximum'))
                return                

            self.team_var.set(val)
            dlg.destroy()

            self.generate_bracket_with_empty(int(val))

        tk.Button(dlg, text=self.t('common.ok'), command=on_ok).pack(pady=8)
        dlg.bind("<Return>", lambda e: on_ok())
        dlg.bind("<Escape>", lambda e: dlg.destroy())
    
    def update_datetime(self):
        import datetime
        now = datetime.datetime.now()
        self.datetime_var.set(now.strftime("%d.%m.%Y  %H:%M:%S"))
        self.root.after(1000, self.update_datetime)

    def start_lap_timer(self):
        self.stop_promo()
        self.lap_running_a = True
        self.lap_running_b = True
        self.update_promo_button_state()

        if self.lap_after_id:
            try:
                self.root.after_cancel(self.lap_after_id)
            except:
                pass

        import time
        self.lap_last_time = time.time()
        self.reset_live_led_schedule(1, 2)

        self.lap_loop()

    def lap_loop(self):
        import time

        if not self.lap_running_a and not self.lap_running_b:
            return

        now = time.time()
        delta = now - self.lap_last_time
        self.lap_last_time = now

        delta_ms = int(delta * 1000)

        if self.lap_running_a:
            self.lap_time_a += delta_ms

        if self.lap_running_b:
            self.lap_time_b += delta_ms

        self.lap_time_a_var.set("A " + self.format_lap(self.lap_time_a))
        self.lap_time_b_var.set("B " + self.format_lap(self.lap_time_b))

        self.send_live_led_times()

        self.lap_after_id = self.root.after(50, self.lap_loop)

    def format_lap(self, ms):
        return format_lap_ms(ms)

    def start_laps_timer(self):
        self.stop_promo()
        self.update_promo_button_state()
        import time
        if self.lap_after_id:
            try:
                self.root.after_cancel(self.lap_after_id)
            except:
                pass
        self.lap_last_time = time.time()
        self.lap_after_id = self.root.after(50, self.laps_loop)        

    def laps_loop(self):
        import time
        if not self.lap_running_a and not self.lap_running_b:
            self.lap_after_id = None
            return

        now = time.time()
        delta = now - self.lap_last_time
        self.lap_last_time = now
        delta_ms = int(delta * 1000)
        if self.lap_running_a:
            self.lap_time_a += delta_ms
        if self.lap_running_b:
            self.lap_time_b += delta_ms
        self.lap_time_a_var.set(
            "A " + self.format_lap(self.lap_time_a)
        )
        self.lap_time_b_var.set(
            "B " + self.format_lap(self.lap_time_b)
        )
        self.send_live_led_times()
        self.lap_after_id = self.root.after(50, self.laps_loop)

    def finish_a(self):
        if not self.lap_running_a:
            return

        self._log("FINISH A")
        self.lap_running_a = False
        self.lap_label_a.config(fg="green")
        self.update_promo_button_state()


    def finish_b(self):
        if not self.lap_running_b:
            return

        self._log("FINISH B")
        self.lap_running_b = False
        self.lap_label_b.config(fg="green")
        self.update_promo_button_state()


    def format_display_time(self, ms):
        total_seconds = ms / 1000.0
        # 00.000 to 59.999
        if total_seconds < 60:
            return f"{total_seconds:06.3f}"
        # 01.00.0 to 99.59.9
        minutes = int(total_seconds // 60)
        seconds = int(total_seconds % 60)
        tenths = int((total_seconds * 10) % 10)
        return f"{minutes:02d}.{seconds:02d}.{tenths}"

    def send_display_latest(self, display_id, text):
        if not self.usb:
            return False

        sender = getattr(self.usb, 'send_display_latest', None)
        if callable(sender):
            return sender(display_id, text)
        return self.usb.send_display(display_id, text)

    def panel_settings(self, display_id):
        settings = {
            1: ("display_port_a", "display_content_a"),
            2: ("display_port_b", "display_content_b"),
            3: ("matrix_port_a", "matrix_content_a"),
            4: ("matrix_port_b", "matrix_content_b"),
        }
        return settings.get(display_id)

    def panel_scroll_speed(self, display_id):
        settings = {
            1: ("display_scroll_ms_a", DEFAULT_SEVEN_SEGMENT_SCROLL_MS),
            2: ("display_scroll_ms_b", DEFAULT_SEVEN_SEGMENT_SCROLL_MS),
            3: ("matrix_scroll_ms_a", DEFAULT_MATRIX_SCROLL_MS),
            4: ("matrix_scroll_ms_b", DEFAULT_MATRIX_SCROLL_MS),
        }
        name, default = settings.get(display_id, (None, DEFAULT_MATRIX_SCROLL_MS))
        return normalize_panel_scroll_ms(getattr(self, name, default), default) if name else default

    def apply_panel_scroll_speeds(self, *display_ids):
        """Restore each panel's own speed after a PROMO or reconnection."""
        if not self.usb:
            return
        sender = getattr(self.usb, "send_display", None)
        for display_id in display_ids or tuple(self.configured_display_ids()):
            command = f"SPD:{self.panel_scroll_speed(display_id)}"
            if callable(sender):
                sender(display_id, command)
            else:
                self.send_display_latest(display_id, command)

    def panel_content(self, display_id, view_mode=None):
        settings = self.panel_settings(display_id)
        if settings is None:
            return ""
        _port_name, content_name = settings
        default = "lap_a" if display_id == 1 else "lap_b" if display_id == 2 else "countdown"
        mode = view_mode or getattr(self, "view_mode", "playoff")
        if mode not in ("playoff", "laps"):
            mode = "playoff"
        legacy = normalize_panel_content(getattr(self, content_name, default), default)
        return normalize_panel_content(getattr(self, f"{content_name}_{mode}", legacy), legacy)

    def panel_ids_for_content(self, content):
        return [
            display_id
            for display_id in self.configured_display_ids()
            if panel_uses_content(self.panel_content(display_id), content)
        ]

    def panel_team_text(self, lane):
        team_id = int(getattr(self, "laps_active_team_a", 1)) + (1 if lane == "b" else 0)
        record = self.team_record_by_id(team_id)
        participant = str((record or {}).get("participant", "") or "").strip()
        return f"Tým {team_id}: {participant}" if participant else f"Tým: {team_id}"

    def panel_countdown_text(self):
        if getattr(self, "laps_countdown_running", False):
            return self.seconds_to_time(self.laps_countdown_seconds)
        if getattr(self, "timer_running", False):
            return self.seconds_to_time(self.current_seconds)
        return str(getattr(self, "timer_value", "00:00"))

    def panel_text(self, display_id):
        content = self.panel_content(display_id)
        if content == "lap_a":
            text = self.format_display_time(getattr(self, "lap_time_a", 0))
        elif content == "lap_b":
            text = self.format_display_time(getattr(self, "lap_time_b", 0))
        elif content in ("team_a", "team_a_fixed"):
            text = self.panel_team_text("a")
        elif content in ("team_b", "team_b_fixed"):
            text = self.panel_team_text("b")
        else:
            text = self.panel_countdown_text()
        if display_id in (1, 2):
            text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
        return text

    def panel_command(self, display_id, lap_a=None, lap_b=None):
        """Build the serial command for one panel in the active application mode."""
        content = self.panel_content(display_id)
        if display_id in (3, 4) and content in PANEL_COMBINED_CONTENTS:
            lap_content = PANEL_COMBINED_CONTENTS[content][1]
            lap_value = lap_a if lap_content == "lap_a" else lap_b
            if lap_value is None:
                lap_value = getattr(self, "lap_time_a" if lap_content == "lap_a" else "lap_time_b", 0)
            lap_text = self.format_display_time(lap_value)
            return f"TXT:{self.panel_countdown_text()}     {lap_text}"
        if display_id in (3, 4) and content in ("team_a_fixed", "team_b_fixed"):
            lane = "a" if content == "team_a_fixed" else "b"
            team_id = int(getattr(self, "laps_active_team_a", 1)) + (1 if lane == "b" else 0)
            record = self.team_record_by_id(team_id)
            participant = str((record or {}).get("participant", "") or "").strip()
            return f"FIX:Tým {team_id}: |{participant}"
        command = "SCR" if display_id in (3, 4) and content in ("team_a", "team_b") else "TXT"
        return f"{command}:{self.panel_text(display_id)}"

    def refresh_panel_contents(self, *display_ids):
        ids = display_ids or tuple(self.configured_display_ids())
        for display_id in ids:
            self.send_display_latest(display_id, self.panel_command(display_id))

    def panel_resync_commands(self, display_id):
        """Return the ordered commands that restore one panel after reconnect."""
        return (
            "CLS",
            f"SPD:{self.panel_scroll_speed(display_id)}",
            self.panel_command(display_id),
        )

    def schedule_configured_panel_resync(self):
        for display_id in self.configured_display_ids():
            self.schedule_panel_resync(display_id)

    def initialize_configured_panels_async(self):
        """Release changed panel handles and restore every configured panel asynchronously."""
        if not self.usb:
            return
        configured = tuple(self.configured_display_ids())
        pending_reset = getattr(self, "panel_reset_pending", set())
        pending_reset.update(configured)
        self.panel_reset_pending = pending_reset

        def worker():
            for display_id in configured:
                try:
                    self.usb.reset_display(display_id)
                except Exception as exc:
                    self._log(f"PANEL ID-{display_id} RESET ERROR: {exc}")
            try:
                def continue_in_gui():
                    self.panel_reset_pending.difference_update(configured)
                    for display_id in configured:
                        self.schedule_panel_resync(display_id)
                self.root.after(0, continue_in_gui)
            except tk.TclError as exc:
                self._log(f"PANEL ASYNC CALLBACK ERROR: {exc}")

        threading.Thread(target=worker, daemon=True, name="PlayoffPanelReset").start()

    def schedule_panel_resync(self, display_id):
        """Reset and restore one panel without blocking the GUI or other ports."""
        if not self.usb or display_id not in self.configured_display_ids():
            return False
        retry_after = getattr(self, "panel_retry_after", {}).get(display_id, 0.0)
        if time.monotonic() < retry_after:
            return False
        pending = getattr(self, "panel_sync_pending", None)
        if pending is None:
            pending = self.panel_sync_pending = set()
        if display_id in pending:
            return True

        pending.add(display_id)
        if not hasattr(self, "panel_sync_state"):
            self.panel_sync_state = {}
        self.panel_sync_state[display_id] = "syncing"
        self.update_display_status(display_id, "syncing")
        commands = self.panel_resync_commands(display_id)
        threading.Thread(
            target=self._resync_panel_worker,
            args=(display_id, commands),
            daemon=True,
        ).start()
        return True

    def _resync_panel_worker(self, display_id, commands):
        """Give a reset panel time to boot, then restore its speed and content."""
        success = False
        try:
            sender = getattr(self.usb, "send_display", None)
            if not callable(sender):
                raise RuntimeError("USB modul neumí přímé odeslání panelu.")
            success = bool(sender(display_id, commands[0]))
            if success:
                # After USB reconnect the Arduino can still be completing its boot.
                time.sleep(0.4)
                success = bool(sender(display_id, commands[1]))
            if success:
                success = bool(sender(display_id, commands[2]))
            if success:
                probe = getattr(self.usb, "probe_display", None)
                if callable(probe):
                    success, detail = probe(display_id)
                    if not success:
                        self._log(f"PANEL ID-{display_id} PING ERROR: {detail}")
        except Exception as exc:
            self._log(f"PANEL ID-{display_id} SYNC ERROR: {exc}")
            success = False

        try:
            self.root.after(
                0,
                lambda: self.finish_panel_resync(display_id, success),
            )
        except tk.TclError as exc:
            self._log(f"PANEL ID-{display_id} UI CALLBACK ERROR: {exc}")

    def finish_panel_resync(self, display_id, success):
        pending = getattr(self, "panel_sync_pending", set())
        pending.discard(display_id)
        if not hasattr(self, "panel_sync_state"):
            self.panel_sync_state = {}
        self.panel_sync_state[display_id] = "ready" if success else "disconnected"
        if not hasattr(self, "panel_retry_after"):
            self.panel_retry_after = {}
        self.panel_retry_after[display_id] = 0.0 if success else time.monotonic() + 5.0
        self.update_display_status(display_id, "ready" if success else False)

    def refresh_panels_for_content(self, content):
        display_ids = self.panel_ids_for_content(content)
        if display_ids:
            self.refresh_panel_contents(*display_ids)

    def reset_live_led_schedule(self, *display_ids):
        next_send = time.monotonic() + getattr(self, "live_led_refresh", DEFAULT_LED_REFRESH)
        if not hasattr(self, "live_led_next_send"):
            self.live_led_next_send = {}
        for display_id in display_ids or tuple(self.configured_display_ids()):
            self.live_led_next_send[display_id] = next_send

    def reset_led_times(self, *lanes):
        contents = tuple("lap_a" if lane == 1 else "lap_b" for lane in (lanes or (1, 2)))
        ids = [display_id for content in contents for display_id in self.panel_ids_for_content(content)]
        for display_id in ids:
            content = self.panel_content(display_id)
            if content in PANEL_COMBINED_CONTENTS:
                self.send_display_latest(
                    display_id,
                    self.panel_command(
                        display_id,
                        lap_a=0 if "lap_a" in contents else None,
                        lap_b=0 if "lap_b" in contents else None,
                    ),
                )
            else:
                self.send_display_latest(display_id, "TXT:00.000")
        self.reset_live_led_schedule(*ids)

    def send_live_led_times(self, now=None):
        if not self.live_led_enabled or not self.usb:
            return

        current = time.monotonic() if now is None else now
        displays = (
            ("lap_a", self.lap_running_a),
            ("lap_b", self.lap_running_b),
        )

        for content, running in displays:
            for display_id in self.panel_ids_for_content(content):
                if not running or current < self.live_led_next_send[display_id]:
                    continue
                self.send_display_latest(display_id, self.panel_command(display_id))
                self.live_led_next_send[display_id] = current + self.live_led_refresh

    # small helper to open the existing settings menu -> we will just show the menubar cascade
    def _open_menu_settings(self):
        # open ask_team_count as a representative settings entry
        try:
            self.ask_team_count()
        except Exception:
            pass

    def update_usb_status(self, state):
        """Show red for disconnect, yellow while reconnecting and green when ready."""
        self.notify_usb_sound("GATE", getattr(self, "usb_port", ""), state)
        try:
            color = {
                "ready": "green",
                "syncing": "#fbc02d",
            }.get(state, "green" if state is True else "red")
            self.usb_status_canvas.itemconfig(self.usb_status_id, fill=color, outline=color)
        except:
            pass

    def schedule_gate_resync(self):
        """Reopen the gate and restart its reader after its COM port returns."""
        if not self.usb or not str(getattr(self, "usb_port", "") or "").strip():
            return False
        if getattr(self, "gate_sync_pending", False):
            return True

        self.gate_sync_pending = True
        self.gate_sync_state = "syncing"
        self.update_usb_status("syncing")
        threading.Thread(target=self._resync_gate_worker, daemon=True).start()
        return True

    def _resync_gate_worker(self):
        success = False
        try:
            success = bool(self.usb.reconnect(self.on_usb_line))
            if success:
                # A physically reconnected Arduino may still be finishing its
                # boot even though Windows has already reopened the COM port.
                # Current gate firmware confirms the active mode, so a green GATE LED
                # means the Arduino has received and applied it.
                time.sleep(3.0)
                mode_command = b"mode_laps\n" if self.view_mode == "laps" else b"mode_playoff\n"
                expected = "ready_laps" if self.view_mode == "laps" else "ready_playoff"
                ack_event = threading.Event()
                self.gate_sync_expected = expected
                self.gate_sync_ack_event = ack_event
                success = False
                for _attempt in range(3):
                    ack_event.clear()
                    self.usb.handler.send(b"sync\n")
                    time.sleep(0.2)
                    self.usb.handler.send(mode_command)
                    if ack_event.wait(1.5):
                        success = True
                        break
        except Exception as exc:
            self._log(f"GATE SYNC ERROR: {exc}")
            success = False
        finally:
            self.gate_sync_ack_event = None
            self.gate_sync_expected = ""

        try:
            self.root.after(0, lambda: self.finish_gate_resync(success))
        except tk.TclError as exc:
            self._log(f"GATE SYNC UI CALLBACK ERROR: {exc}")

    def finish_gate_resync(self, success):
        self.gate_sync_pending = False
        self.gate_sync_state = "ready" if success else "disconnected"
        self.update_usb_status("ready" if success else False)
        status_var = getattr(self, "status_var", None)
        status_label = getattr(self, "status_label", None)

        def report(message, color):
            if status_var is not None:
                status_var.set(message)
            if status_label is not None:
                status_label.config(fg=color)

        if getattr(self, "gate_resync_after_current", False):
            self.gate_resync_after_current = False
            self.gate_sync_state = "disconnected"
            report(f"Dokončuji změnu režimu {self.view_mode.upper()}…", "#f57c00")
            self.schedule_gate_resync()
            return
        if success and not getattr(self, "race_active", False):
            report(self.t('status.gate_confirmed', mode=self.view_mode.upper()), "#2e7d32")
        elif not success and str(getattr(self, "usb_port", "") or "").strip():
            report(self.t('status.gate_not_confirmed'), "#c62828")

    def gate_ready_for_start(self):
        """A configured gate may start only after its latest sync completed."""
        if not (self.usb and str(getattr(self, "usb_port", "") or "").strip()):
            return True
        return (
            not getattr(self, "gate_sync_pending", False)
            and getattr(self, "gate_sync_state", "disconnected") == "ready"
        )

    def on_view_mode_change(self):
        new_mode = self.view_mode_var.get()
        if new_mode == self.view_mode:
            return

        if not messagebox.askyesno(
            "Změna režimu",
            f"Opravdu přepnout do režimu "
            f"{new_mode.upper()} ?"
        ):
            self.view_mode_var.set(self.view_mode)
            return

        self.stop_promo()
        self.stop_countdowns_for_mode_change()
        self.race_active = False
        self.view_mode = new_mode
        self.update_view_mode_gui()
        self.refresh_panel_contents()
        self._log(f"VIEW MODE = {self.view_mode}")
        self.redraw()
        self.sync_gate_after_mode_change()

    def change_view_mode(self, new_mode):
        if new_mode == self.view_mode:
            return

        if not messagebox.askyesno(
            "Změna režimu",
            f"Opravdu přepnout do režimu "
            f"{new_mode.upper()} ?"
        ):
            return

        self.stop_promo()
        self.stop_countdowns_for_mode_change()
        self.race_active = False
        self.lap_time_a = 0
        self.lap_time_b = 0
        self.lap_running_a = False
        self.lap_running_b = False
        self.lap_after_id = None
        self.view_mode = new_mode
        self.view_mode_var.set(new_mode)
        self.update_view_mode_buttons()
        self.update_view_mode_gui()
        self.refresh_panel_contents()
        self._log(f"VIEW MODE = {self.view_mode}")
        if new_mode == "laps":
            self.status_var.set("")
        self.root.update_idletasks()
        self.canvas.update_idletasks()
        self.redraw()
        self.sync_gate_after_mode_change()

    def sync_gate_after_mode_change(self):
        """Require the gate firmware to acknowledge the newly selected mode."""
        if not (self.usb and str(getattr(self, "usb_port", "") or "").strip()):
            return
        self.gate_sync_state = "disconnected"
        self.status_var.set(self.t('status.setting_gate', mode=self.view_mode.upper()))
        self.status_label.config(fg="#f57c00")
        if getattr(self, "gate_sync_pending", False):
            # The current worker may already be waiting for the old mode.
            # Keep START blocked and request one fresh confirmation afterwards.
            self.gate_resync_after_current = True
            return
        if not self.schedule_gate_resync():
            self._log("MODE SYNC: bránu se nepodařilo zařadit do synchronizace.")

    def update_view_mode_buttons(self):
        if self.view_mode == "playoff":
            self.mode_playoff_btn.config(
                bg="#4CAF50",
                fg="white",
                relief="sunken"
            )

            self.mode_laps_btn.config(
                bg=self.root.cget("bg"),
                fg="black",
                relief="raised"
            )
        else:
            self.mode_laps_btn.config(
                bg="#4CAF50",
                fg="white",
                relief="sunken"
            )

            self.mode_playoff_btn.config(
                bg=self.root.cget("bg"),
                fg="black",
                relief="raised"
            )

    def update_view_mode_gui(self):
        self.start_btn.pack_forget()
        if self.view_mode == "playoff":
            self.start_btn.pack(side='right', padx=4)               

    def update_display_status(self, disp_id, state):
        port_names = ("display_port_a", "display_port_b", "matrix_port_a", "matrix_port_b")
        if 1 <= disp_id <= len(port_names):
            self.notify_usb_sound(f"ID{disp_id}", getattr(self, port_names[disp_id - 1], ""), state)
        try:
            color = {
                "ready": "green",
                "syncing": "#fbc02d",
            }.get(state, "green" if state is True else "red")
            if disp_id == 1:
                self.disp1_status_canvas.itemconfig(self.disp1_status_id, fill=color, outline=color)
            elif disp_id == 2:
                self.disp2_status_canvas.itemconfig(self.disp2_status_id, fill=color, outline=color)
            elif disp_id == 3:
                self.disp3_status_canvas.itemconfig(self.disp3_status_id, fill=color, outline=color)
            elif disp_id == 4:
                self.disp4_status_canvas.itemconfig(self.disp4_status_id, fill=color, outline=color)
        except:
            pass            

    def auto_check_displays(self):
        ports = self.usb.list_ports() if self.usb else []
        panels = (
            (1, "display_port_a", "display_a"),
            (2, "display_port_b", "display_b"),
            (3, "matrix_port_a", "matrix_a"),
            (4, "matrix_port_b", "matrix_b"),
        )
        for display_id, port_name, connection_name in panels:
            if display_id in getattr(self, "panel_reset_pending", set()):
                self.update_display_status(display_id, "syncing")
                continue
            try:
                port = getattr(self, port_name, "")
                connection = getattr(self.usb, connection_name, None) if self.usb else None
                connected = bool(port and port in ports and connection and connection.is_open)
            except Exception:
                connected = False
                port = ""

            if not port or port not in ports:
                # Drop a stale serial handle, otherwise a reappearing COM port
                # could be shown as connected without receiving current content.
                disconnect = getattr(self.usb, "disconnect_display", None) if self.usb else None
                if callable(disconnect):
                    disconnect(display_id)
                if hasattr(self, "panel_sync_state"):
                    self.panel_sync_state[display_id] = "disconnected"
                self.update_display_status(display_id, False)
                continue

            state = getattr(self, "panel_sync_state", {}).get(display_id, "disconnected")
            if connected and state == "ready":
                self.update_display_status(display_id, "ready")
            else:
                self.schedule_panel_resync(display_id)

    def auto_check_usb(self):
        """Automatic USB port check."""
        try:
            gate_port = str(getattr(self, "usb_port", "") or "").strip()
            ports = self.usb.list_ports() if self.usb else []
            if not self.usb or not gate_port:
                self.gate_sync_state = "disconnected"
                self.update_usb_status(False)
            elif gate_port not in ports:
                # Close an old handle while the physical device is absent.
                handler = getattr(self.usb, "handler", None)
                is_open = getattr(handler, "is_open", lambda: False)
                if self.gate_sync_state != "disconnected" or is_open():
                    self.usb.disconnect()
                self.gate_sync_state = "disconnected"
                self.update_usb_status(False)
            else:
                handler = getattr(self.usb, "handler", None)
                is_open = getattr(handler, "is_open", lambda: False)
                if is_open() and self.gate_sync_state == "ready":
                    self.update_usb_status("ready")
                else:
                    self.schedule_gate_resync()
        except Exception:
            self.gate_sync_state = "disconnected"
            self.update_usb_status(False)

        # refresh for 1500 ms
        self.root.after(1500, self.auto_check_usb)
        self.root.after(1500, self.auto_check_displays)
        self.update_promo_button_state()

    def on_usb_line(self, line):
        line = line.strip().lower()
        self._log(f"USB RX: {repr(line)}")

        if line == getattr(self, "gate_sync_expected", ""):
            ack_event = getattr(self, "gate_sync_ack_event", None)
            if ack_event is not None:
                ack_event.set()

        def gui():
            if line == "ok":
                self.status_var.set(self.t('status.received_ok'))
                self.status_label.config(fg="green")   
                if self.enable_timer and self.timer_start_mode == "ok":
                    self.reset_led_times(1, 2)
                    self.start_countdown()
                    self.lap_time_a = 0
                    self.lap_time_b = 0
                    self.lap_time_a_var.set("A 00:00:000")
                    self.lap_time_b_var.set("B 00:00:000")
                    if self.lap_timer_enabled:
                        self.start_lap_timer()

            elif line == "finish_a":
                self.finish_a()
                self.refresh_panels_for_content("lap_a")

            elif line == "finish_b":
                self.finish_b()
                self.refresh_panels_for_content("lap_b")

            elif line == "race_finished":
                if self.view_mode == "playoff":
                    self.status_var.set(self.t('status.race_finished'))
                    self.status_label.config(fg="blue")
                else:
                    self.status_var.set("")
                self.timer_running = False
                self.lap_running_a = False
                self.lap_running_b = False
                self.race_active = False
                self.update_promo_button_state()
                if self.lap_after_id:
                    try:
                        self.root.after_cancel(self.lap_after_id)
                    except:
                        pass
                    self.lap_after_id = None

            elif line == "start_a":
                self._log("LAPS START A")
                if self.view_mode == "laps":
                    self.reset_led_times(1)
                    self.lap_label_a.config(fg="#FF8C00")
                    self.lap_time_a = 0
                    self.lap_running_a = True
                    self._log(f"lap_after_id={self.lap_after_id}")
                    self.start_laps_timer()

            elif line == "start_b":
                self._log("LAPS START B")
                if self.view_mode == "laps":
                    self.reset_led_times(2)
                    self.lap_label_b.config(fg="#FF8C00")
                    self.lap_time_b = 0
                    self.lap_running_b = True
                    self._log(f"lap_after_id={self.lap_after_id}")
                    self.start_laps_timer()

            elif line == "stop_a":
                self._log("LAPS STOP A")
                self.lap_running_a = False
                self.update_promo_button_state()
                if self.view_mode == "laps":
                    self.lap_label_a.config(fg="green")
                    from datetime import datetime
                    rec = {
                        "id": self.laps_active_team_a,
                        "ride": self.lap_id_a,
                        "date": datetime.now().strftime("%d.%m.%Y %H:%M:%S"),
                        "time": self.format_lap(self.lap_time_a),
                        "ms": self.lap_time_a,
                        "invalid": False,
                    }
                    self.laps_a.insert(0, rec)
                    self.lap_id_a += 1
                    self.redraw()
                    self.refresh_panels_for_content("lap_a")

            elif line == "stop_b":
                self._log("LAPS STOP B")
                self.lap_running_b = False
                self.update_promo_button_state()
                if self.view_mode == "laps":
                    self.lap_label_b.config(fg="green")
                    from datetime import datetime
                    rec = {
                        "id": self.laps_active_team_a + 1,
                        "ride": self.lap_id_b,
                        "date": datetime.now().strftime("%d.%m.%Y %H:%M:%S"),
                        "time": self.format_lap(self.lap_time_b),
                        "ms": self.lap_time_b,
                        "invalid": False,
                    }
                    self.laps_b.insert(0, rec)
                    self.lap_id_b += 1
                    self.redraw() 
                    self.refresh_panels_for_content("lap_b")

        self.root.after(0, gui)        

    def on_start(self):
        if not self.gate_ready_for_start():
            self.play_sound("start_error")
            self.status_var.set(self.t('status.gate_syncing'))
            self.status_label.config(fg="#f57c00")
            return

        self.stop_promo()
        self.race_active = True
        self.update_promo_button_state()
        self.lap_label_a.config(fg="#FF8C00")
        self.lap_label_b.config(fg="#FF8C00")
        self._log(f"usb_port= {self.usb_port} usb_baud= {self.usb_baud} usb_timeout= {self.usb_timeout} usb obj existuje: {bool(self.usb)} timer_start_mode= {self.timer_start_mode}")

        # STOP old countdown
        try:
            self.timer_running = False
            if getattr(self, 'countdown_after_id', None):
                self.root.after_cancel(self.countdown_after_id)
                self.countdown_after_id = None
        except Exception:
            pass

        # STOP old lap timer
        try:
            self.lap_running_a = False
            self.lap_running_b = False
            if self.lap_after_id:
                self.root.after_cancel(self.lap_after_id)
                self.lap_after_id = None

        except Exception:
            pass

        self.start_btn.config(state='disabled')

        self.status_var.set(self.t('status.sending'))
        self.status_label.config(fg='black')

        # ---------------------------------------------------------
        # CALLBACK FROM USB MODULE
        # ---------------------------------------------------------
        def on_result(ok, reason):
            def cb():
                if ok:
                    # START packet was successfully sent
                    # WAITING FOR "ok" FROM ARDUINO
                    self.play_sound("start")
                    self.status_var.set(self.t('status.start_sent'))
                    self.status_label.config(fg='orange')

                else:
                    self.play_sound("start_error")
                    if reason == 'timeout':
                        self.status_var.set(self.t('status.connection_timeout'))
                    elif isinstance(reason, str) and reason.startswith('open_error'):
                        self.status_var.set(self.t('status.connection_open'))
                    elif reason == 'pyserial_missing':
                        self.status_var.set(self.t('status.pyserial_missing'))
                    else:
                        self.status_var.set(self.t('status.connection_unknown'))
                    self.status_label.config(fg='red')
                    self.timer_running = False
                    self.race_active = False
                    self.finish_gate_resync(False)
                    self.update_promo_button_state()

                self.start_btn.config(state='normal')

            try:
                self.root.after(0, cb)

            except Exception:
                pass

        # ---------------------------------------------------------
        # PREPARE TIMER DISPLAY
        # ---------------------------------------------------------
        try:

            if self.enable_timer:

                self.current_seconds = self.time_to_seconds(self.timer_value)

                self.timer_label.config(
                    text=self.seconds_to_time(self.current_seconds)
                )

                # START MODE = start
                if self.timer_start_mode == 'start':

                    self.start_countdown()

                    # reset lap timer
                    self.lap_time_a = 0
                    self.lap_time_b = 0

                    self.lap_time_a_var.set("A 00:00:000")
                    self.lap_time_b_var.set("B 00:00:000")
                    self.reset_led_times(1, 2)

                    if self.lap_timer_enabled:
                        self.start_lap_timer()

                else:

                    # MODE "ok"
                    # only prepare display
                    # countdown starts after RX "ok"

                    self.timer_running = False

        except Exception as e:
            self._log("Timer prepare error:", e)

        # ---------------------------------------------------------
        # SEND START
        # ---------------------------------------------------------
        try:

            usb_available = bool(self.usb and self.usb_port)

            if usb_available:

                self.usb.validate_and_set(
                    self.usb_port,
                    self.usb_baud,
                    self.usb_timeout
                )

                self.usb.send_start_async(on_result)

            else:

                self.play_sound("start_error")
                self.status_var.set(self.t('status.connection_error'))
                self.status_label.config(fg='red')

                self.timer_running = False
                self.race_active = False

                self.finish_gate_resync(False)

                self.start_btn.config(state='normal')
                self.update_promo_button_state()

        except Exception as e:

            self.play_sound("start_error")
            self.status_var.set(f'Chyba: {e}')
            self.status_label.config(fg='red')

            self.timer_running = False
            self.race_active = False

            self.start_btn.config(state='normal')
            self.update_promo_button_state()

            self.finish_gate_resync(False)

    def open_team_naming_dialog(self):
        dlg = tk.Toplevel(self.root)
        self.set_playoff_icon(dlg)
        dlg.title(self.t('teams.title'))
        dlg.transient(self.root)
        dlg.grab_set()
        dlg.geometry("1200x620")
        dlg.minsize(900, 420)

        # --- MAIN TEAM NAMES ---
        if not hasattr(self, "team_names"):
            self.team_names = []
        self.team_names = normalize_team_records(self.team_names)

        # --- SCROLL ---
        container = tk.Frame(dlg)
        container.pack(fill="both", expand=True, padx=10, pady=10)

        canvas = tk.Canvas(container, borderwidth=0, highlightthickness=0)
        scrollbar = tk.Scrollbar(container, orient="vertical", command=canvas.yview)
        scroll_frame = tk.Frame(canvas)

        scroll_frame.bind(
            "<Configure>",
            lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )

        canvas.create_window((0, 0), window=scroll_frame, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)

        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        def scroll_with_wheel(event):
            """Scroll only this live dialog; never retain a destroyed canvas."""
            if not canvas.winfo_exists():
                return "break"
            try:
                canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
            except tk.TclError:
                return "break"
            return "break"

        canvas.bind("<MouseWheel>", scroll_with_wheel)
        scroll_frame.bind("<MouseWheel>", scroll_with_wheel)

        # --- HEADS ---
        headers = tuple(self.t(key) for key in ('teams.id', 'teams.school', 'teams.participant', 'teams.best_time', 'teams.actions'))
        for column, header in enumerate(headers):
            tk.Label(scroll_frame, text=header, font=("Arial", 10, "bold")).grid(row=0, column=column, padx=5, pady=5)

        row_widgets = []

        def refresh_table():
            nonlocal row_widgets
            for w in row_widgets:
                for el in w:
                    el.destroy()
            row_widgets.clear()

            for i, item in enumerate(self.team_names):
                id_var = tk.StringVar(value=item.get("id", ""))
                school_var = tk.StringVar(value=item.get("school", ""))
                participant_var = tk.StringVar(value=item.get("participant", ""))
                best_time_var = tk.StringVar(value=self.team_best_time_display(item.get("id", "")))

                e1 = tk.Entry(scroll_frame, textvariable=id_var, width=10)
                e2 = tk.Entry(scroll_frame, textvariable=school_var, width=52)
                e3 = tk.Entry(scroll_frame, textvariable=participant_var, width=30)
                e4 = tk.Entry(scroll_frame, textvariable=best_time_var, width=22, state="readonly")

                e1.grid(row=i+1, column=0, padx=5, pady=2)
                e2.grid(row=i+1, column=1, padx=5, pady=2)
                e3.grid(row=i+1, column=2, padx=5, pady=2)
                e4.grid(row=i+1, column=3, padx=5, pady=2)

                def make_delete(idx):
                    return lambda: delete_row(idx)

                btn_del = tk.Button(scroll_frame, text=self.t('common.delete'), command=make_delete(i))

                btn_del.grid(row=i+1, column=4, padx=5)

                def make_trace(index, var_id, var_school, var_participant, var_best_time):
                    def tracer(*args):
                        self.team_names[index]["id"] = var_id.get()
                        self.team_names[index]["school"] = var_school.get()
                        self.team_names[index]["participant"] = var_participant.get()
                        var_best_time.set(self.team_best_time_display(var_id.get()))
                    return tracer

                trace = make_trace(i, id_var, school_var, participant_var, best_time_var)
                for variable in (id_var, school_var, participant_var):
                    variable.trace_add("write", trace)

                row_widgets.append((e1, e2, e3, e4, btn_del))

        def add_row():
            self.team_names.append(normalize_team_record({}))
            refresh_table()

        def delete_row(index):
            if index < 0 or index >= len(self.team_names):
                return
            self.team_names.pop(index)
            refresh_table()

        def clear_all_rows():
            if not messagebox.askyesno(self.t('common.confirmation'), self.t('teams.clear_confirmation')):
                return
            self.team_names.clear()
            refresh_table()

        def export_to_excel():
            if not self.team_names:
                messagebox.showinfo(self.t('common.info'), self.t('teams.no_data_export'))
                return

            path = filedialog.asksaveasfilename(
                defaultextension=".xlsx",
                filetypes=[(self.t('teams.excel_file_type'), "*.xlsx")]
            )
            if not path:
                return

            wb = Workbook()
            ws = wb.active
            ws.title = self.t('teams.title')

            ws.append([self.t(key) for key in ('teams.id', 'teams.school', 'teams.participant', 'teams.best_time')])

            for item in self.team_names:
                ws.append(self.team_export_row(item))

            wb.save(path)
            messagebox.showinfo(self.t('common.done'), self.t('teams.export_done', path=path))

        def import_from_excel():
            path = filedialog.askopenfilename(
                filetypes=[(self.t('teams.excel_file_type'), "*.xlsx")]
            )
            if not path:
                return

            wb = load_workbook(path)
            ws = wb.active

            self.team_names.clear()

            for i, row in enumerate(ws.iter_rows(min_row=2, values_only=True)):
                if not any(value is not None for value in row):
                    continue
                self.team_names.append(team_record_from_excel_row(row))

            refresh_table()

        # --- BUTTONS ---
        btn_frame = tk.Frame(dlg)
        btn_frame.pack(fill="x", pady=8)

        tk.Button(btn_frame, text=self.t('teams.add_row'), command=add_row).pack(side="left", padx=5)
        tk.Button(btn_frame, text=self.t('teams.clear_all'), command=clear_all_rows).pack(side="left", padx=5)
        tk.Button(btn_frame, text=self.t('teams.import_excel'), command=import_from_excel).pack(side="left", padx=5)
        tk.Button(btn_frame, text=self.t('teams.export_excel'), command=export_to_excel).pack(side="left", padx=5)

        def on_save():
            dlg.destroy()
            self.redraw()

        tk.Button(btn_frame, text=self.t('common.save'), command=on_save).pack(side="right", padx=5)
        tk.Button(btn_frame, text=self.t('common.cancel'), command=dlg.destroy).pack(side="right", padx=5)

        refresh_table()
        self.root.wait_window(dlg)


    # --- settings handlers ---
    def set_odd_behavior(self, mode):
        self.odd_behavior = mode
        self.odd_behavior_var.set(mode)
        self.redraw()

    def set_font_scale(self, size):
        self.font_scale = size
        self.font_scale_var.set(size)
        self.redraw()

    def choose_canvas_bg(self):
        c = colorchooser.askcolor()[1]
        if c:
            self.canvas_bg = c
            self.canvas.config(bg=self.canvas_bg)
            self.redraw()

    def set_line_width(self, w):
        self.line_width = w
        self.line_width_var.set(w)
        self.redraw()

    def toggle_lock_edit(self):
        self.lock_edit = not self.lock_edit
        self.update_edit_lock_status()
        self.redraw()
        if self.lock_edit:
            messagebox.showinfo(
                self.t('edit.locked_title'),
                self.t('edit.locked_message'),
                parent=self.root,
            )
        else:
            messagebox.showinfo(self.t('edit.unlocked_title'), self.t('edit.unlocked_message'), parent=self.root)

    def _create_header_info(self, toolbar, version_text):
        """Create the compact, three-line information block next to settings."""
        self.header_info_frame = tk.Frame(toolbar)
        self.header_info_frame.pack(side='left', padx=(8, 12), pady=2)
        self.ver_label = tk.Label(
            self.header_info_frame,
            text=version_text,
            fg='#666666',
            font=('Arial', 7),
            anchor='w',
        )
        self.ver_label.pack(anchor='w')
        self.edit_lock_status_label = tk.Label(
            self.header_info_frame,
            font=('Arial', 7),
            anchor='w',
        )
        self.edit_lock_status_label.pack(anchor='w')
        self.status_var = tk.StringVar(value='')
        self.status_label = tk.Label(
            self.header_info_frame,
            textvariable=self.status_var,
            font=('Arial', 7),
            anchor='w',
            justify='left',
            wraplength=150,
        )
        self.status_label.pack(anchor='w')

    def update_edit_lock_status(self):
        label = getattr(self, 'edit_lock_status_label', None)
        if label is None:
            return
        if self.lock_edit:
            label.config(text=self.t('status.edits_locked'), fg='#c62828')
        else:
            label.config(text=self.t('status.edits_allowed'), fg='#2e7d32')

    def open_competition_setup_guide(self):
        """Offer a short, non-destructive checklist for preparing a competition."""
        dlg = tk.Toplevel(self.root)
        self.set_playoff_icon(dlg)
        dlg.title(self.t('guide.title'))
        dlg.transient(self.root)
        dlg.grab_set()
        dlg.resizable(False, False)

        frame = ttk.Frame(dlg, padding=16)
        frame.pack(fill='both', expand=True)
        ttk.Label(frame, text=self.t('guide.title'), font=('Arial', 15, 'bold')).pack(anchor='w')
        ttk.Label(
            frame,
            text=self.t('guide.description'),
            wraplength=560,
        ).pack(anchor='w', pady=(6, 12))

        steps = (
            (self.t('guide.step1'), self.ask_team_count, self.t('guide.step1_description')),
            (self.t('guide.step2'), self.open_team_naming_dialog, self.t('guide.step2_description')),
            (self.t('guide.step3'), self.open_usb_dialog, self.t('guide.step3_description')),
            (self.t('guide.step4'), self.start_guide_test, self.t('guide.step4_description')),
            (self.t('guide.step5'), self.save_setup, self.t('guide.step5_description')),
        )
        for title, command, description in steps:
            row = ttk.Frame(frame)
            row.pack(fill='x', pady=4)
            tk.Button(row, text=title, command=command, width=25, anchor='w', padx=10).pack(side='left')
            ttk.Label(row, text=description, wraplength=330, justify='left').pack(side='left', padx=10)

        ttk.Button(frame, text=self.t('common.close'), command=dlg.destroy).pack(anchor='e', pady=(12, 0))
        dlg.bind('<Escape>', lambda _event: dlg.destroy())

    def start_guide_test(self):
        if not messagebox.askyesno(
            self.t('guide.test_start_title'),
            self.t('guide.test_start_message'),
            icon='warning',
            parent=self.root,
        ):
            return
        self.on_start()

    def set_timer_start_mode(self, mode):
        self.timer_start_mode = mode
        self.timer_start_mode_var.set(mode)

    def toggle_third_place(self):
        self.third_place_enabled = self.third_place_var.get()
        self.redraw()        

    # --- USB wrapper ---
    def _legacy_open_usb_dialog(self):
        """Historical two-panel dialog retained temporarily for source comparison only.

        The active dialog is the four-panel implementation below. New changes
        must target ``open_usb_dialog``.
        """
        return self.open_usb_dialog()

        dlg = tk.Toplevel(self.root)
        self.set_playoff_icon(dlg)
        dlg.title("USB spojení")
        dlg.transient(self.root)
        dlg.grab_set()
        w = 860; h = 650
        x = (dlg.winfo_screenwidth()-w)//2; y = (dlg.winfo_screenheight()-h)//2
        dlg.geometry(f"{w}x{h}+{x}+{y}")

        content_frame = tk.Frame(dlg)
        content_frame.pack(fill="both", expand=True)
        settings_panel = tk.Frame(content_frame, width=520)
        settings_panel.pack(side="left", fill="both", expand=True)
        detected_panel = tk.LabelFrame(
            content_frame,
            text="Nalezená zařízení",
            padx=12,
            pady=10,
            width=310,
        )
        detected_panel.pack(side="right", fill="y", padx=(0, 12), pady=12)
        detected_panel.pack_propagate(False)
        detected_rows = tk.Frame(detected_panel)
        detected_rows.pack(fill="x")
        tk.Label(
            detected_panel,
            text="Oba Nano panely jsou stejné. ID-1 a ID-2 určuje pouze přiřazení vlevo.",
            justify="left",
            wraplength=275,
            fg="#555555",
        ).pack(side="bottom", fill="x", pady=(12, 0))

        # --- PORTS LIST ---
        if self.usb:
            ports = self.usb.list_ports()
        else:
            ports = []

        def selected_ports():
            return (
                normalize_usb_port_choice(port_var.get()),
                normalize_usb_port_choice(display_port_a_var.get()),
                normalize_usb_port_choice(display_port_b_var.get()),
            )

        def validate_port_assignments():
            gate_port, display_a_port, display_b_port = selected_ports()
            conflict = find_usb_port_conflict(
                gate_port,
                display_a_port,
                display_b_port,
            )
            if conflict:
                port, first_device, second_device = conflict
                messagebox.showerror(
                    "Port je již použitý",
                    f"Port {port} je zvolený pro zařízení „{first_device}“ i „{second_device}“.\n\n"
                    "Každé připojené zařízení musí mít vlastní COM port. U nepoužívaného zařízení zvolte „Nepoužívat“.",
                    parent=dlg,
                )
                return None
            return gate_port, display_a_port, display_b_port

        def selected_display_baud(id):
            value = baud_var_A.get() if id == 1 else baud_var_B.get()
            try:
                return int(value)
            except (TypeError, ValueError):
                messagebox.showerror(
                    "Neplatná rychlost",
                    f"Rychlost LED displeje ID-{id} musí být celé číslo.",
                    parent=dlg,
                )
                return None

        def test_display(id=0):
            try:
                if not self.usb:
                    raise RuntimeError("USB modul není dostupný.")

                ports_for_devices = validate_port_assignments()
                if ports_for_devices is None:
                    return

                display_ports = {1: ports_for_devices[1], 2: ports_for_devices[2]}
                ids = (1, 2) if id == 0 else (id,)
                for display_id in ids:
                    port = display_ports[display_id]
                    if not port:
                        if id != 0:
                            messagebox.showwarning(
                                "Displej není používán",
                                f"Pro LED displej ID-{display_id} je zvoleno „Nepoužívat“.",
                                parent=dlg,
                            )
                        continue
                    baud = selected_display_baud(display_id)
                    if baud is None:
                        return
                    command = "CLS" if id == 0 else f"TXT:ID-{display_id}"
                    if not self.usb.send_display_to_port(display_id, command, port, baud):
                        detail = self.usb.display_error(display_id)
                        raise RuntimeError(
                            f"LED displej ID-{display_id} se nepodařilo otevřít na portu {port}."
                            + (f"\n\n{detail}" if detail else "")
                        )

            except Exception as e:
                self._log(f"Display error {e}")
                messagebox.showerror("Displej chyba", str(e), parent=dlg)

        # --- GATE A/B device ---
        tk.Label(settings_panel, text="Měřící brána", font=("Arial",10,"bold")).pack(anchor='w', padx=10, pady=(12,0))
        port_var = tk.StringVar(value=self.usb_port)
        combo = ttk.Combobox(
            settings_panel,
            textvariable=port_var,
            values=[USB_PORT_DISABLED_LABEL, *ports],
            state="readonly",
            width=20
        )
        combo.pack(padx=10, pady=4)

        frame = tk.Frame(settings_panel)
        frame.pack(fill='x', padx=10)

        # --- Preselect current port if available ---
        if self.usb_port in ports:
            port_var.set(self.usb_port)
        else:
            port_var.set(USB_PORT_DISABLED_LABEL)

        # --- REFRESH BUTTON ---
        def refresh_ports():
            new = self.usb.list_ports() if self.usb else []

            choices = [USB_PORT_DISABLED_LABEL, *new]
            combo["values"] = choices
            display_combo_a["values"] = choices
            display_combo_b["values"] = choices

            for variable in (port_var, display_port_a_var, display_port_b_var):
                if normalize_usb_port_choice(variable.get()) not in new:
                    variable.set(USB_PORT_DISABLED_LABEL)
            update_detected_devices()

        tk.Button(frame, text='Obnovit', command=refresh_ports).pack(side='right', padx=6)

        # --- BAUD ---
        tk.Label(settings_panel, text="Baud (rychlost) — výchozí 115200:").pack(anchor='w', padx=10, pady=(8,0))
        baud_var = tk.StringVar(value=str(self.usb_baud))
        tk.Entry(settings_panel, textvariable=baud_var, width=10).pack(padx=10, pady=4)

        # --- TIMEOUT ---
        tk.Label(settings_panel, text="Timeout (s) — výchozí 10.0:").pack(anchor='w', padx=10, pady=(8,0))
        to_var = tk.StringVar(value=str(self.usb_timeout))
        tk.Entry(settings_panel, textvariable=to_var, width=10).pack(padx=10, pady=4)

        # --- LED PANEL A ---
        ttk.Separator(settings_panel, orient="horizontal").pack(fill="x", padx=10, pady=8)
        tk.Label(settings_panel, text="LED displej ID-1",font=("Arial",10,"bold")).pack(anchor='w', padx=10, pady=(12,0))
        display_port_a_var = tk.StringVar(value=usb_port_choice(self.display_port_a))
        display_combo_a = ttk.Combobox(
            settings_panel,
            textvariable=display_port_a_var,
            values=[USB_PORT_DISABLED_LABEL, *ports],
            state="readonly",
            width=20
        )
        display_combo_a.pack(padx=10, pady=4)

        # --- BAUD LED A ---
        tk.Label(settings_panel, text="Baud (rychlost) — výchozí 115200:").pack(anchor='w', padx=10, pady=(8,0))
        baud_var_A = tk.StringVar(
            value=str(self.display_baud_a)
        )

        tk.Entry(
            settings_panel,
            textvariable=baud_var_A,
            width=10
        ).pack(padx=10, pady=4)

        # --- LED PANEL B ---
        ttk.Separator(settings_panel, orient="horizontal").pack(fill="x", padx=10, pady=8)
        tk.Label(settings_panel, text="LED displej ID-2",font=("Arial",10,"bold")).pack(anchor='w', padx=10, pady=(12,0))
        display_port_b_var = tk.StringVar(value=usb_port_choice(self.display_port_b))
        display_combo_b = ttk.Combobox(
            settings_panel,
            textvariable=display_port_b_var,
            values=[USB_PORT_DISABLED_LABEL, *ports],
            state="readonly",
            width=20
        )
        display_combo_b.pack(padx=10, pady=4)

        # --- BAUD LED B ---
        tk.Label(settings_panel, text="Baud (rychlost) — výchozí 115200:").pack(anchor='w', padx=10, pady=(8,0))
        baud_var_B = tk.StringVar(
            value=str(self.display_baud_b)
        )

        tk.Entry(
            settings_panel,
            textvariable=baud_var_B,
            width=10
        ).pack(padx=10, pady=4)        

        def update_detected_devices():
            for child in detected_rows.winfo_children():
                child.destroy()

            details = self.usb.list_port_details() if self.usb else []
            gate_port, display_a_port, display_b_port = selected_ports()
            detected = classify_usb_devices(
                details,
                gate_port,
                display_a_port,
                display_b_port,
            )

            def add_row(text, color="#222222"):
                tk.Label(
                    detected_rows,
                    text=text,
                    justify="left",
                    anchor="w",
                    fg=color,
                    wraplength=275,
                ).pack(fill="x", pady=3)

            configured_gate = detected["gate"]
            if configured_gate["port"]:
                status = "nalezeno" if configured_gate["found"] else "nenalezeno"
                color = "#147a24" if configured_gate["found"] else "#b00020"
                add_row(f"Brána: {configured_gate['port']} ({status})", color)
            else:
                for port in detected["detected_gates"]:
                    add_row(f"Brána: {port} (Arduino Mega)", "#147a24")

            for port in detected["detected_displays"]:
                add_row(f"LED displej: {port}", "#147a24")

            configured_display_ports = {
                detected["display_a"]["port"],
                detected["display_b"]["port"],
            }
            for key in ("display_a", "display_b"):
                item = detected[key]
                if item["port"] and not item["found"]:
                    add_row(f"LED displej: {item['port']} (nenalezeno)", "#b00020")

            for item in detected["unassigned"]:
                port = str(item.get("device") or "")
                description = str(item.get("description") or "Sériové zařízení")
                if port in configured_display_ports:
                    continue
                add_row(f"Neurčeno: {port}\n{description}", "#555555")

            if not detected_rows.winfo_children():
                add_row("Nebylo nalezeno žádné sériové zařízení.", "#777777")

        for port_combo in (combo, display_combo_a, display_combo_b):
            port_combo.bind(
                "<<ComboboxSelected>>",
                lambda _event: update_detected_devices(),
            )
        update_detected_devices()

        ttk.Separator(settings_panel, orient="horizontal").pack(fill="x", padx=10, pady=8)

        # --- TEST BUTTONS ---
        test_frame = tk.Frame(settings_panel)
        test_frame.pack(pady=10)

        tk.Button(
            test_frame,
            text="TEST ID-1",
            width=12,
            command=lambda: test_display(1)
        ).pack(side="left", padx=5)

        tk.Button(
            test_frame,
            text="TEST ID-2",
            width=12,
            command=lambda: test_display(2)
        ).pack(side="left", padx=5) 

        tk.Button(
            test_frame,
            text="SMAZAT",
            width=12,
            command=lambda: test_display(0)
        ).pack(side="left", padx=5)                      

        ttk.Separator(settings_panel, orient="horizontal").pack(fill="x", padx=10, pady=8)
        # --- OK HANDLER ---
        def on_ok():
            ports_for_devices = validate_port_assignments()
            if ports_for_devices is None:
                return

            self.usb_port, self.display_port_a, self.display_port_b = ports_for_devices
            self.update_display_status(1, bool(self.display_port_a))
            self.update_display_status(2, bool(self.display_port_b))            

            try:
                self.usb_baud = int(baud_var.get())
            except:
                self.usb_baud = DEFAULT_USB_BAUD

            try:
                self.display_baud_a = int(baud_var_A.get())
            except:
                self.display_baud_a = DEFAULT_USB_DISPLAY_A_BAUD

            try:
                self.display_baud_b = int(baud_var_B.get())
            except:
                self.display_baud_b = DEFAULT_USB_DISPLAY_B_BAUD                               

            try:
                self.usb_timeout = float(to_var.get())
            except:
                self.usb_timeout = DEFAULT_USB_TIMEOUT

            # save settings
            try:
                spath = os.path.join(os.path.expanduser('~'), '.playoff_settings.json')
                data = {}
                if os.path.exists(spath):
                    try:
                        with open(spath, 'r', encoding='utf-8') as f:
                            data = json.load(f)
                    except:
                        data = {}

                data['usb_port'] = self.usb_port
                data['usb_baud'] = self.usb_baud
                data['usb_timeout'] = self.usb_timeout
                data['display_port_a'] = self.display_port_a
                data['display_port_b'] = self.display_port_b
                data['display_baud_a'] = self.display_baud_a
                data['display_baud_b'] = self.display_baud_b
                data['view_mode'] = self.view_mode

                with open(spath, 'w', encoding='utf-8') as f:
                    json.dump(data, f, ensure_ascii=False, indent=2)
            except:
                pass

            # validate port
            try:
                if self.usb:
                    self.usb.validate_and_set(self.usb_port, self.usb_baud, self.usb_timeout)
                    self.gate_sync_state = "disconnected"
                    self.schedule_gate_resync()
            except Exception as e:
                messagebox.showwarning("USB", f"Port nastaven, ale spojení selhalo:\n{e}")
                self.finish_gate_resync(False)

            try:
                display_results = self.usb.connect_displays()
                display_ports = {
                    1: self.display_port_a,
                    2: self.display_port_b,
                    3: self.matrix_port_a,
                    4: self.matrix_port_b,
                }
                failures = []
                for display_id, port in display_ports.items():
                    if port and not display_results[display_id]:
                        detail = self.usb.display_error(display_id)
                        failures.append(
                            f"Panel ID-{display_id} ({port})"
                            + (f": {detail}" if detail else "")
                        )

                if failures:
                    messagebox.showerror(
                        "Displej se nepodařilo připojit",
                        "Nastavení bylo uloženo, ale připojení selhalo:\n\n"
                        + "\n".join(failures)
                        + "\n\nZkontrolujte, zda port nepoužívá jiné zařízení nebo jiná spuštěná aplikace.",
                        parent=dlg,
                    )
                    return

                self.schedule_configured_panel_resync()
            except Exception as e:
                messagebox.showerror(
                    "Displej chyba",
                    f"Nastavení bylo uloženo, ale displeje se nepodařilo připojit:\n\n{e}",
                    parent=dlg,
                )
                return

            dlg.destroy()

        def on_cancel():
            dlg.destroy()

        # --- BUTTONS ---
        btnf = tk.Frame(settings_panel)
        btnf.pack(pady=8)
        tk.Button(btnf, text='OK', width=10, command=on_ok).pack(side='left', padx=6)
        tk.Button(btnf, text='Zrušit', width=10, command=on_cancel).pack(side='left', padx=6)

        dlg.bind('<Return>', lambda e: on_ok())
        dlg.bind('<Escape>', lambda e: on_cancel())
        self.root.wait_window(dlg)


    def open_usb_dialog(self):
        """Configure the gate plus two seven-segment and two matrix panels."""
        dlg = tk.Toplevel(self.root)
        self.set_playoff_icon(dlg)
        dlg.title(self.t('usb.title'))
        dlg.transient(self.root)
        dlg.grab_set()
        screen_w = dlg.winfo_screenwidth()
        screen_h = dlg.winfo_screenheight()
        dialog_w = min(1080, max(680, screen_w - 40))
        dialog_h = min(800, max(440, screen_h - 80))
        dialog_x = max(0, (screen_w - dialog_w) // 2)
        dialog_y = max(0, (screen_h - dialog_h) // 2)
        dlg.geometry(f"{dialog_w}x{dialog_h}+{dialog_x}+{dialog_y}")
        dlg.minsize(min(680, dialog_w), min(440, dialog_h))

        viewport = tk.Canvas(dlg, highlightthickness=0)
        scrollbar = ttk.Scrollbar(dlg, orient="vertical", command=viewport.yview)
        viewport.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        viewport.pack(side="left", fill="both", expand=True)
        outer = tk.Frame(viewport)
        outer_window = viewport.create_window((0, 0), window=outer, anchor="nw")

        def refresh_scroll_region(_event=None):
            viewport.configure(scrollregion=viewport.bbox("all"))

        def fit_scroll_width(event):
            viewport.itemconfigure(outer_window, width=max(event.width, outer.winfo_reqwidth()))

        outer.bind("<Configure>", refresh_scroll_region)
        viewport.bind("<Configure>", fit_scroll_width)
        dlg.bind("<MouseWheel>", lambda event: viewport.yview_scroll(-int(event.delta / 120), "units"))
        outer.configure(padx=12, pady=12)
        tk.Label(
            outer,
            text=self.t('usb.test_hint'),
            justify="left",
            fg="#555555",
        ).pack(anchor="w", pady=(0, 8))

        ports = self.usb.list_ports() if self.usb else []
        disabled_label = self.t('usb.disabled')
        def display_port_choice(port):
            return str(port or '').strip() or disabled_label
        choices = [disabled_label, *ports]
        gate_port_var = tk.StringVar(value=display_port_choice(self.usb_port))
        gate_baud_var = tk.StringVar(value=str(self.usb_baud))
        timeout_var = tk.StringVar(value=str(self.usb_timeout))
        panel_specs = (
            (1, self.t('usb.seven_segment_panel', display_id=1), "display_port_a", "display_baud_a", "display_content_a"),
            (2, self.t('usb.seven_segment_panel', display_id=2), "display_port_b", "display_baud_b", "display_content_b"),
            (3, self.t('usb.matrix_panel', display_id=3), "matrix_port_a", "matrix_baud_a", "matrix_content_a"),
            (4, self.t('usb.matrix_panel', display_id=4), "matrix_port_b", "matrix_baud_b", "matrix_content_b"),
        )
        port_vars = {}
        baud_vars = {}
        panel_timeout_vars = {}
        scroll_speed_vars = {}
        playoff_content_vars = {}
        laps_content_vars = {}
        port_combos = []

        gate_box = tk.LabelFrame(outer, text=self.t('usb.gate'), padx=8, pady=6)
        gate_box.pack(fill="x", pady=(0, 6))
        ttk.Combobox(gate_box, textvariable=gate_port_var, values=choices, state="readonly", width=18).grid(row=0, column=0, padx=4, pady=2, sticky="w")
        tk.Label(gate_box, text=self.t('usb.baud')).grid(row=0, column=1, padx=(18, 2), sticky="e")
        tk.Entry(gate_box, textvariable=gate_baud_var, width=9).grid(row=0, column=2, padx=4, sticky="w")
        tk.Label(gate_box, text=self.t('usb.timeout')).grid(row=0, column=3, padx=(18, 2), sticky="e")
        tk.Entry(gate_box, textvariable=timeout_var, width=7).grid(row=0, column=4, padx=4, sticky="w")

        panels_box = tk.LabelFrame(outer, text=self.t('usb.panels'), padx=8, pady=6)
        panels_box.pack(fill="x", pady=6)
        tk.Label(panels_box, text=self.t('usb.panel'), font=("Arial", 9, "bold")).grid(row=0, column=0, sticky="w", padx=4)
        tk.Label(panels_box, text=self.t('usb.com_port'), font=("Arial", 9, "bold")).grid(row=0, column=1, sticky="w", padx=4)
        tk.Label(panels_box, text=self.t('usb.panel_baud'), font=("Arial", 9, "bold")).grid(row=0, column=2, sticky="w", padx=4)
        tk.Label(panels_box, text=self.t('usb.timeout'), font=("Arial", 9, "bold")).grid(row=0, column=3, sticky="w", padx=4)
        tk.Label(panels_box, text=self.t('usb.scroll_ms'), font=("Arial", 9, "bold")).grid(row=0, column=4, sticky="w", padx=4)
        tk.Label(panels_box, text=self.t('usb.mode_playoff'), font=("Arial", 9, "bold")).grid(row=0, column=5, sticky="w", padx=4)
        tk.Label(panels_box, text=self.t('usb.mode_laps'), font=("Arial", 9, "bold")).grid(row=0, column=6, sticky="w", padx=4)
        for row, (display_id, title, port_name, baud_name, content_name) in enumerate(panel_specs, start=1):
            port_vars[display_id] = tk.StringVar(value=display_port_choice(getattr(self, port_name)))
            baud_vars[display_id] = tk.StringVar(value=str(getattr(self, baud_name)))
            timeout_name = {1: "display_timeout_a", 2: "display_timeout_b", 3: "matrix_timeout_a", 4: "matrix_timeout_b"}[display_id]
            panel_timeout_vars[display_id] = tk.StringVar(value=str(getattr(self, timeout_name)))
            scroll_speed_vars[display_id] = tk.StringVar(value=str(self.panel_scroll_speed(display_id)))
            content_labels_by_key = {key: self.t(f'panel.{key}') for key in PANEL_CONTENT_LABELS}
            playoff_content_vars[display_id] = tk.StringVar(value=content_labels_by_key[self.panel_content(display_id, "playoff")])
            laps_content_vars[display_id] = tk.StringVar(value=content_labels_by_key[self.panel_content(display_id, "laps")])
            content_labels = list(content_labels_by_key.values())
            if display_id in (1, 2):
                content_labels = [content_labels_by_key[key] for key in PANEL_CONTENT_LABELS if key not in PANEL_COMBINED_CONTENTS]
            tk.Label(panels_box, text=title).grid(row=row, column=0, padx=4, pady=4, sticky="w")
            combo = ttk.Combobox(panels_box, textvariable=port_vars[display_id], values=choices, state="readonly", width=18)
            combo.grid(row=row, column=1, padx=4, pady=4, sticky="w")
            port_combos.append(combo)
            tk.Entry(panels_box, textvariable=baud_vars[display_id], width=9).grid(row=row, column=2, padx=4, pady=4, sticky="w")
            tk.Entry(panels_box, textvariable=panel_timeout_vars[display_id], width=7).grid(row=row, column=3, padx=4, pady=4, sticky="w")
            ttk.Combobox(
                panels_box,
                textvariable=scroll_speed_vars[display_id],
                values=[str(value) for value in PANEL_SCROLL_MS_OPTIONS],
                state="readonly",
                width=8,
            ).grid(row=row, column=4, padx=4, pady=4, sticky="w")
            ttk.Combobox(
                panels_box,
                textvariable=playoff_content_vars[display_id],
                values=content_labels,
                state="readonly",
                width=28,
            ).grid(row=row, column=5, padx=4, pady=4, sticky="w")
            ttk.Combobox(
                panels_box,
                textvariable=laps_content_vars[display_id],
                values=content_labels,
                state="readonly",
                width=28,
            ).grid(row=row, column=6, padx=4, pady=4, sticky="w")

        def selected_content(display_id, mode):
            label = (playoff_content_vars if mode == "playoff" else laps_content_vars)[display_id].get()
            for key, candidate in content_labels_by_key.items():
                if candidate == label:
                    return key
            return "countdown"

        def selected_ports():
            return (
                normalize_usb_port_choice(gate_port_var.get()),
                *(normalize_usb_port_choice(port_vars[display_id].get()) for display_id in range(1, 5)),
            )

        def validate_ports():
            assigned = selected_ports()
            conflict = find_usb_port_conflict(*assigned)
            if conflict:
                port, first, second = conflict
                messagebox.showerror(self.t('usb.port_conflict_title'), self.t('usb.port_conflict_message', port=port, first=first, second=second), parent=dlg)
                return None
            return assigned

        def refresh_ports():
            values = [disabled_label, *(self.usb.list_ports() if self.usb else [])]
            for combo in port_combos:
                combo["values"] = values

        def reset_gate():
            assigned = validate_ports()
            if assigned is None:
                return
            if not assigned[0]:
                messagebox.showwarning(self.t('usb.gate_not_used_title'), self.t('usb.gate_not_used_message'), parent=dlg)
                return
            if not self.usb:
                messagebox.showerror('USB', self.t('status.usb_missing'), parent=dlg)
                return
            self.usb.reset_gate()
            self.gate_sync_state = "disconnected"
            self.record_debug_event("GATE: ruční reset z USB nastavení.")
            self.schedule_gate_resync()

        test_buttons = {}

        def test_panel(display_id):
            assigned = validate_ports()
            if assigned is None:
                return
            port = assigned[display_id]
            if not port:
                messagebox.showwarning(self.t('usb.panel_not_used_title'), self.t('usb.panel_not_used_message', display_id=display_id), parent=dlg)
                return
            try:
                baud = int(baud_vars[display_id].get())
            except ValueError:
                messagebox.showerror(self.t('usb.invalid_speed_title'), self.t('usb.invalid_speed_message', display_id=display_id), parent=dlg)
                return
            timeout = normalize_panel_timeout(panel_timeout_vars[display_id].get())
            button = test_buttons.get(display_id)
            if button is not None:
                button.config(state="disabled", text=self.t('usb.test_panel', display_id=display_id, ellipsis='…'))
            self.status_var.set(self.t('usb.testing_panel', display_id=display_id))
            self.status_label.config(fg="#f57c00")

            def worker():
                try:
                    success = bool(self.usb and self.usb.send_display_to_port(
                        display_id, f"TXT:ID-{display_id}", port, baud, timeout
                    ))
                    detail = self.usb.display_error(display_id) if self.usb else "USB modul není dostupný."
                except Exception as exc:
                    success = False
                    detail = str(exc)
                    self._log(f"PANEL ID-{display_id} TEST ERROR: {exc}")

                def finish():
                    if not dlg.winfo_exists():
                        return
                    if button is not None:
                        button.config(state="normal", text=self.t('usb.test_panel', display_id=display_id, ellipsis=''))
                    if success:
                        self.status_var.set(self.t('usb.panel_test_ok', display_id=display_id))
                        self.status_label.config(fg="#2e7d32")
                        self.record_debug_event(f"ID-{display_id}: TEST úspěšný.")
                    else:
                        messagebox.showerror(
                            self.t('usb.panel_connect_failed_title'),
                            detail or self.t('usb.panel_connect_failed_message', display_id=display_id),
                            parent=dlg,
                        )
                        self.status_var.set(self.t('usb.panel_test_failed', display_id=display_id))
                        self.status_label.config(fg="#c62828")
                        self.record_debug_event(f"ID-{display_id}: TEST selhal: {detail or 'bez podrobností'}")

                try:
                    self.root.after(0, finish)
                except tk.TclError as exc:
                    self._log(f"PANEL ID-{display_id} TEST CALLBACK ERROR: {exc}")

            threading.Thread(
                target=worker,
                daemon=True,
                name=f"PlayoffPanelTest{display_id}",
            ).start()

        def reset_panel(display_id):
            if not self.usb:
                messagebox.showerror(self.t('common.error'), self.t('status.usb_missing'), parent=dlg)
                return
            assigned = validate_ports()
            if assigned is None:
                return
            if not assigned[display_id]:
                messagebox.showwarning(self.t('usb.panel_not_used_title'), self.t('usb.panel_not_used_message', display_id=display_id), parent=dlg)
                return
            self.usb.reset_display(display_id)
            self.panel_sync_state[display_id] = "disconnected"
            self.panel_retry_after[display_id] = 0.0
            self.record_debug_event(f"ID-{display_id}: ruční reset z USB nastavení.")
            self.schedule_panel_resync(display_id)

        test_box = tk.Frame(outer)
        test_box.pack(fill="x", pady=8)
        tk.Button(gate_box, text=self.t('usb.reset_gate'), command=reset_gate).grid(row=1, column=0, columnspan=2, padx=4, pady=(6, 0), sticky="w")
        for display_id in range(1, 5):
            panel_buttons = tk.Frame(test_box)
            panel_buttons.pack(side="left", padx=3)
            test_buttons[display_id] = tk.Button(
                panel_buttons,
                text=self.t('usb.test_panel', display_id=display_id, ellipsis=''),
                command=lambda current=display_id: test_panel(current),
            )
            test_buttons[display_id].pack()
            tk.Button(panel_buttons, text=self.t('usb.reset_panel', display_id=display_id), command=lambda current=display_id: reset_panel(current)).pack(pady=(3, 0))
        tk.Button(test_box, text=self.t('usb.refresh_ports'), command=refresh_ports).pack(side="right", padx=3)

        def save_settings():
            assigned = validate_ports()
            if assigned is None:
                return
            try:
                gate_baud = int(gate_baud_var.get())
                panel_bauds = {display_id: int(baud_vars[display_id].get()) for display_id in range(1, 5)}
                panel_timeouts = {display_id: normalize_panel_timeout(panel_timeout_vars[display_id].get()) for display_id in range(1, 5)}
                panel_speeds = {display_id: int(scroll_speed_vars[display_id].get()) for display_id in range(1, 5)}
                timeout = float(timeout_var.get())
            except ValueError:
                messagebox.showerror(self.t('usb.invalid_settings_title'), self.t('usb.invalid_settings_message'), parent=dlg)
                return
            self.usb_port = assigned[0]
            self.usb_baud = gate_baud
            self.usb_timeout = timeout
            for display_id, (_title, port_name, baud_name, content_name) in enumerate(tuple(spec[1:] for spec in panel_specs), start=1):
                setattr(self, port_name, assigned[display_id])
                setattr(self, baud_name, panel_bauds[display_id])
                timeout_name = {1: "display_timeout_a", 2: "display_timeout_b", 3: "matrix_timeout_a", 4: "matrix_timeout_b"}[display_id]
                setattr(self, timeout_name, panel_timeouts[display_id])
                speed_name = {1: "display_scroll_ms_a", 2: "display_scroll_ms_b", 3: "matrix_scroll_ms_a", 4: "matrix_scroll_ms_b"}[display_id]
                speed_default = DEFAULT_SEVEN_SEGMENT_SCROLL_MS if display_id in (1, 2) else DEFAULT_MATRIX_SCROLL_MS
                setattr(self, speed_name, normalize_panel_scroll_ms(panel_speeds[display_id], speed_default))
                playoff_content = selected_content(display_id, "playoff")
                laps_content = selected_content(display_id, "laps")
                setattr(self, content_name, playoff_content)
                setattr(self, f"{content_name}_playoff", playoff_content)
                setattr(self, f"{content_name}_laps", laps_content)
            self.persist_user_settings(
                usb_port=self.usb_port, usb_baud=self.usb_baud, usb_timeout=self.usb_timeout,
                display_port_a=self.display_port_a, display_port_b=self.display_port_b,
                display_baud_a=self.display_baud_a, display_baud_b=self.display_baud_b,
                display_timeout_a=self.display_timeout_a, display_timeout_b=self.display_timeout_b,
                matrix_port_a=self.matrix_port_a, matrix_port_b=self.matrix_port_b,
                matrix_baud_a=self.matrix_baud_a, matrix_baud_b=self.matrix_baud_b,
                matrix_timeout_a=self.matrix_timeout_a, matrix_timeout_b=self.matrix_timeout_b,
                display_scroll_ms_a=self.display_scroll_ms_a, display_scroll_ms_b=self.display_scroll_ms_b,
                matrix_scroll_ms_a=self.matrix_scroll_ms_a, matrix_scroll_ms_b=self.matrix_scroll_ms_b,
                display_content_a=self.display_content_a, display_content_b=self.display_content_b,
                matrix_content_a=self.matrix_content_a, matrix_content_b=self.matrix_content_b,
                display_content_a_playoff=self.display_content_a_playoff, display_content_a_laps=self.display_content_a_laps,
                display_content_b_playoff=self.display_content_b_playoff, display_content_b_laps=self.display_content_b_laps,
                matrix_content_a_playoff=self.matrix_content_a_playoff, matrix_content_a_laps=self.matrix_content_a_laps,
                matrix_content_b_playoff=self.matrix_content_b_playoff, matrix_content_b_laps=self.matrix_content_b_laps,
            )
            if self.usb:
                self.usb.validate_and_set(self.usb_port, self.usb_baud, self.usb_timeout)
                self.gate_sync_state = "disconnected"
                self.schedule_gate_resync()
                self.initialize_configured_panels_async()
                self.status_var.set(self.t('usb.settings_saved'))
                self.status_label.config(fg="#f57c00")
            dlg.destroy()

        buttons = tk.Frame(outer)
        buttons.pack(pady=8)
        tk.Button(buttons, text=self.t('common.save'), width=12, command=save_settings).pack(side="left", padx=5)
        tk.Button(buttons, text=self.t('common.cancel'), width=12, command=dlg.destroy).pack(side="left", padx=5)
        dlg.bind("<Escape>", lambda _event: dlg.destroy())
        self.root.wait_window(dlg)

    # --- bracket generation (exact number of teams) ---
    def generate_bracket_with_empty(self, n):
        # create list of n empty slots
        team_list = [""] * int(max(0, n))
        use_pre_round=self.pre_round_enabled
        if use_pre_round:
            pre_round_list = [""] * int(max(0, n))
        else:
            pre_round_list = []   
        self.bracket = Bracket(team_list, pre_round_list=pre_round_list, use_pre_round=use_pre_round)
        # resolve automatic BYE if requested
        if self.odd_behavior == 'auto':
            self._auto_resolve_byes()
        self.redraw()

    def generate_from_entry(self):
        try:
            n = int(self.team_var.get())
            if n < 1:
                raise ValueError('Musí být alespoň 1 tým')
            self.generate_bracket_with_empty(n)
        except Exception:
            messagebox.showerror(self.t('common.error'), self.t('setup.invalid_team_count'))

    # --- save / load setup ---
    def load_sound_settings(self, data):
        self.sound_settings = sounds.normalize_sounds(data.get("sounds"))
        self.laps_sound_warning_seconds = sounds.bounded_int(
            data.get("laps_sound_warning_seconds"), 1, 3599, 10)

    def notify_usb_sound(self, device, port, state):
        states = getattr(self, "sound_usb_states", None)
        if states is None:
            return
        previous_port, previous = states.get(device, ("", None))
        if previous_port != port:
            previous = None
        if not port:
            states.pop(device, None)
        elif state == "syncing":
            states[device] = (port, previous)
        else:
            if state is True:
                return
            ready = state == "ready"
            states[device] = (port, ready)
            if previous is not None and previous != ready:
                self.play_sound(f"{device}_{'restored' if ready else 'lost'}")

    def play_sound(self, event):
        assignment = getattr(self, "sound_settings", {}).get(event)
        if assignment and assignment["enabled"] and assignment["volume"]:
            job = self.sound_player.play(assignment["sound"], assignment["volume"])
            self.report_sound_result(job, event)

    def report_sound_result(self, job, event, dialog=None):
        if dialog is not None and not dialog.winfo_exists():
            return
        if not job.done():
            self.root.after(75, self.report_sound_result, job, event, dialog)
            return
        try:
            job.result()
        except Exception as error:
            self._log(f"Zvuk ({event}): {error}")
            if dialog is not None:
                messagebox.showerror(self.t('sounds.test_title'), str(error), parent=dialog)

    def run_media_job(self, operation, on_success, title="Chyba", dialog=None):
        if self.media_job is not None:
            messagebox.showinfo(self.t('app.title'), self.t('common.processing'), parent=dialog)
            return
        job = self.media_job = self.media_executor.submit(operation)

        def check():
            if not job.done():
                self.root.after(75, check)
                return
            self.media_job = None
            if dialog is not None and not dialog.winfo_exists():
                return
            try:
                on_success(job.result())
            except Exception as error:
                messagebox.showerror(title, str(error), parent=dialog)

        self.root.after(75, check)

    def open_sounds_dialog(self):
        dialog = tk.Toplevel(self.root)
        self.set_playoff_icon(dialog)
        dialog.title(self.t('sounds.title'))
        dialog.transient(self.root)
        dialog.grab_set()

        tabs = ttk.Notebook(dialog)
        tabs.pack(fill="both", expand=True, padx=10, pady=8)
        general = ttk.Frame(tabs, padding=8)
        usb = ttk.Frame(tabs, padding=8)
        library = ttk.Frame(tabs, padding=8)
        tabs.add(general, text=self.t('sounds.events'))
        tabs.add(usb, text="USB")
        tabs.add(library, text=self.t('sounds.library'))
        selections = {}
        labels = {}
        warning = tk.StringVar(dialog, value=str(self.laps_sound_warning_seconds))

        def test_sound(sound, volume):
            try:
                volume = int(volume)
                if not 0 <= volume <= 100:
                    raise ValueError
            except ValueError:
                messagebox.showerror(self.t('sounds.volume_title'), self.t('sounds.volume_message'), parent=dialog)
                return
            self.report_sound_result(self.sound_player.play(sound, volume), sound, dialog)

        for frame in (general, usb):
            frame.columnconfigure(1, weight=1)
            for column, title in enumerate((self.t('sounds.event'), self.t('sounds.sound'), self.t('sounds.enabled'), self.t('sounds.volume'))):
                ttk.Label(frame, text=title).grid(row=0, column=column, padx=4, sticky="w")
            events = [event for event in sounds.EVENTS if
                      (event.endswith(("_lost", "_restored"))) == (frame is usb)]
            for row, event in enumerate(events, start=1):
                item = self.sound_settings[event]
                enabled = tk.BooleanVar(dialog, value=item["enabled"])
                volume = tk.StringVar(dialog, value=str(item["volume"]))
                choice = ttk.Combobox(frame, state="readonly", width=35)
                ttk.Label(frame, text=sounds.EVENTS[event]).grid(row=row, column=0, padx=4, pady=2, sticky="w")
                choice.grid(row=row, column=1, padx=4, sticky="ew")
                ttk.Checkbutton(frame, variable=enabled).grid(row=row, column=2)
                ttk.Spinbox(frame, from_=0, to=100, textvariable=volume, width=5).grid(row=row, column=3)
                ttk.Button(frame, text=self.t('common.test'), command=lambda c=choice, v=volume:
                           test_sound(labels[c.get()], v.get())).grid(row=row, column=4, padx=4)
                selections[event] = (choice, enabled, volume)

        ttk.Label(general, text=self.t('sounds.laps_warning')).grid(row=9, column=0, padx=4, pady=8, sticky="w")
        ttk.Spinbox(general, from_=1, to=3599, textvariable=warning, width=7).grid(row=9, column=1, sticky="w", padx=4)
        library.columnconfigure(0, weight=1)
        library.rowconfigure(1, weight=1)
        ttk.Label(library, text=self.t('sounds.library_description')).grid(row=0, column=0, sticky="w")
        listing = tk.Listbox(library, height=9, exportselection=False)
        listing.grid(row=1, column=0, columnspan=2, pady=6, sticky="nsew")
        scrollbar = ttk.Scrollbar(library, orient="vertical", command=listing.yview)
        scrollbar.grid(row=1, column=2, sticky="ns")
        listing.configure(yscrollcommand=scrollbar.set)

        def refresh_library(select=None):
            assigned = {event: labels.get(choice.get(), self.sound_settings[event]["sound"])
                        for event, (choice, _, _) in selections.items()}
            available = sounds.sound_library()
            listing.delete(0, "end")
            for index, (sound, name) in enumerate(available.items()):
                listing.insert("end", name)
                if sound == select:
                    listing.selection_set(index)
                    listing.see(index)
            for sound in assigned.values():
                available.setdefault(sound, self.t('sounds.missing_prefix', name=sound[66:]))
            labels.clear()
            labels.update({name: sound for sound, name in available.items()})
            for event, (choice, _, _) in selections.items():
                choice.configure(values=[name for sound, name in available.items()
                                         if not name.startswith(self.t('sounds.missing_prefix', name="").rstrip()) or sound == assigned[event]])
                choice.set(available[assigned[event]])

        def import_sound():
            filenames = filedialog.askopenfilenames(parent=dialog,
                filetypes=[(self.t('sounds.file_type'), "*.wav *.mp3")])
            if filenames:
                def import_finished(result):
                    added, errors = result
                    refresh_library(added[-1] if added else None)
                    if errors:
                        messagebox.showwarning(self.t('sounds.import_title'), self.t('sounds.import_failed') + "\n" + "\n".join(errors), parent=dialog)

                self.run_media_job(lambda: sounds.add_sounds(filenames), import_finished,
                                    title=self.t('sounds.add'), dialog=dialog)

        def test_library_sound():
            selection = listing.curselection()
            if selection:
                test_sound(labels[listing.get(selection[0])], "75")

        def save():
            try:
                seconds = int(warning.get())
                settings = {event: {"sound": labels[choice.get()], "enabled": enabled.get(),
                                    "volume": int(volume.get())}
                            for event, (choice, enabled, volume) in selections.items()}
                if not 1 <= seconds <= 3599 or any(not 0 <= item["volume"] <= 100 for item in settings.values()):
                    raise ValueError(self.t('sounds.validation_message'))
                self.persist_user_settings(raise_errors=True, sounds=settings, laps_sound_warning_seconds=seconds)
            except (OSError, ValueError) as error:
                messagebox.showerror(self.t('sounds.save_title'), str(error), parent=dialog)
                return
            self.sound_settings = settings
            self.laps_sound_warning_seconds = seconds
            dialog.destroy()

        ttk.Button(library, text=self.t('sounds.add'), command=import_sound).grid(row=2, column=0, sticky="w")
        ttk.Button(library, text=self.t('common.test'), command=test_library_sound).grid(row=2, column=1, sticky="e")
        buttons = ttk.Frame(dialog, padding=(10, 0, 10, 10))
        buttons.pack(fill="x")
        ttk.Button(buttons, text=self.t('common.stop_sound'), command=self.sound_player.stop).pack(side="left")
        ttk.Button(buttons, text=self.t('common.save'), command=save).pack(side="right")
        ttk.Button(buttons, text=self.t('common.close'), command=dialog.destroy).pack(side="right", padx=6)
        refresh_library()

    def save_setup(self):
        self.export_setup(portable=False)

    def save_portable_setup(self):
        self.export_setup(portable=True)

    def export_setup(self, portable):
        self._log("SAVE_SETUP CALLED")
        types = [(self.t('setup.portable_file_type'), '*.zip')] if portable else [
            (self.t('setup.file_type'), '*.setup'), (self.t('setup.json_file_type'), '*.json')]
        fname = filedialog.asksaveasfilename(
            defaultextension='.zip' if portable else '.setup', filetypes=types)

        if not fname:
            return

        if self.bracket:
            team_count = self.bracket.team_count
            titles = self.bracket.titles
            pre_titles = self.bracket.pre_titles
        else:
            team_count = 0
            titles = []
            pre_titles = []

        self._store_active_laps_pair()
        data = {
            'language': self.language,
            'team_count': team_count,
            'odd_behavior': self.odd_behavior,
            'font_scale': self.font_scale,
            'canvas_bg': self.canvas_bg,
            'line_width': self.line_width,
            'bg_path': self.bg_path,
            'lock_edit': self.lock_edit,
            'titles': titles,
            'rounds': [],
            'winner': self.current_winner,
            'enable_timer': self.enable_timer,
            'timer_value': self.timer_value, 
            'timer_start_mode': self.timer_start_mode,
            'pre_round_enabled': self.pre_round_enabled,                       
            'robo_import_endpoint': self.robo_import_endpoint,
            'robo_import_api_key': self.robo_import_api_key,
            'robo_import_rules': self.robo_import_rules,
            'robo_import_links': self.robo_import_links,
            # USB fields
            'usb_port': self.usb_port,
            'usb_baud': self.usb_baud,
            'usb_timeout': self.usb_timeout,
            # USB LED panels fields
            'display_port_a': self.display_port_a,
            'display_port_b': self.display_port_b,
            'display_baud_a': self.display_baud_a,
            'display_baud_b': self.display_baud_b,
            'display_timeout_a': self.display_timeout_a,
            'display_timeout_b': self.display_timeout_b,
            'matrix_port_a': self.matrix_port_a,
            'matrix_port_b': self.matrix_port_b,
            'matrix_baud_a': self.matrix_baud_a,
            'matrix_baud_b': self.matrix_baud_b,
            'matrix_timeout_a': self.matrix_timeout_a,
            'matrix_timeout_b': self.matrix_timeout_b,
            'display_scroll_ms_a': self.display_scroll_ms_a,
            'display_scroll_ms_b': self.display_scroll_ms_b,
            'matrix_scroll_ms_a': self.matrix_scroll_ms_a,
            'matrix_scroll_ms_b': self.matrix_scroll_ms_b,
            'display_content_a': self.display_content_a,
            'display_content_b': self.display_content_b,
            'matrix_content_a': self.matrix_content_a,
            'matrix_content_b': self.matrix_content_b,
            'display_content_a_playoff': self.display_content_a_playoff,
            'display_content_a_laps': self.display_content_a_laps,
            'display_content_b_playoff': self.display_content_b_playoff,
            'display_content_b_laps': self.display_content_b_laps,
            'matrix_content_a_playoff': self.matrix_content_a_playoff,
            'matrix_content_a_laps': self.matrix_content_a_laps,
            'matrix_content_b_playoff': self.matrix_content_b_playoff,
            'matrix_content_b_laps': self.matrix_content_b_laps,
            # mode (playoff/laps)
            'view_mode': self.view_mode,
            # TEAMS names
            'team_names': normalize_team_records(self.team_names),
            'team_table_title': self.team_table_title,
            'team_table_headers': self.get_team_table_headers(),
            'laps_headers': normalize_laps_headers(getattr(self, 'laps_headers', None)),
            # THIRD place
            'third_place_enabled': self.third_place_enabled,
            'third_place': self.third_place,
            'third_place_title': self.third_place_title,
            # PRE ROUNDS
            'pre_titles': pre_titles,
            'pre_rounds': [],
            'lap_timer_enabled': self.lap_timer_enabled,
            'live_led_enabled': self.live_led_enabled,
            'live_led_refresh': self.live_led_refresh,
            'promo_text': self.promo_text,
            'promo_mode': self.promo_mode,
            'promo_scroll_ms': self.promo_scroll_ms,
            'laps_max_teams': self.laps_max_teams,
            'laps_active_team_a': self.laps_active_team_a,
            'laps_teams': self.laps_teams,
            'sounds': self.sound_settings,
            'laps_sound_warning_seconds': self.laps_sound_warning_seconds,
        }
        if (self.bracket and self.pre_round_enabled and self.bracket.pre_rounds):
            data['pre_rounds'] = [
                [
                    {
                        'a': m.a.text,
                        'b': m.b.text
                    }
                    for m in self.bracket.pre_rounds[0]
                ]
            ]
        if self.bracket:
            for r in self.bracket.rounds:
                rd = []
                for m in r:
                    rd.append({'a': m.a.text, 'b': m.b.text})
                data['rounds'].append(rd)
        try:
            if portable:
                snapshot = deepcopy(data)
                background = self.bg_image
                self.run_media_job(lambda: sounds.save_portable_setup(fname, snapshot, background),
                                   lambda _: messagebox.showinfo(
                                       self.t('setup.saved_title'),
                                       self.t('setup.saved_message', path=fname)))
                return
            else:
                with open(fname, 'w', encoding='utf-8') as f:
                    json.dump(data, f, ensure_ascii=False, indent=2)
            messagebox.showinfo(self.t('setup.saved_title'), self.t('setup.saved_message', path=fname))
        except Exception as e:
            messagebox.showerror(self.t('common.error'), str(e))

    def load_setup(self):
        self._log("LOAD setup.json")
        fname = filedialog.askopenfilename(filetypes=[
            (self.t('setup.open_file_type'), '*.setup *.json *.zip'),
            (self.t('setup.all_files'), '*')])
        if not fname:
            return
        if os.path.splitext(fname)[1].lower() == '.zip':
            def read_zip():
                data = sounds.load_setup_file(fname)
                return data, self.read_background(data.get('bg_path'))

            self.run_media_job(read_zip, lambda result: self.apply_setup(*result, portable=True),
                               title=self.t('setup.zip_load_failed_title'))
            return
        try:
            data = sounds.load_setup_file(fname)
        except Exception as e:
            messagebox.showerror(self.t('common.error'), self.t('setup.load_failed_message', error=e))
            self._log(self.t('common.error'), self.t('setup.load_failed_message', error=e))
            return
        self.apply_setup(data)

    def apply_setup(self, data, background=None, *, portable=False):
        self.stop_countdowns_for_mode_change()
        self.load_sound_settings(data)
        self.language = i18n.normalize_language(data.get('language', self.language))
        sounds.set_language(self.language)
        self.root.title(self.t('app.title'))
        # rebuild bracket with exact count
        n = data.get('team_count', 0)
        self.odd_behavior = data.get('odd_behavior', 'manual')
        self.font_scale = data.get('font_scale', 'medium')
        self.canvas_bg = data.get('canvas_bg', CANVAS_BG_DEFAULT)
        self.line_width = data.get('line_width', DEFAULT_LINE_WIDTH)
        self.line_width_var.set(self.line_width)
        self.bg_path = data.get('bg_path')
        self.lock_edit = data.get('lock_edit', False)
        self.update_edit_lock_status()
        self.canvas.config(bg=self.canvas_bg)
        self.enable_timer = data.get('enable_timer', getattr(self, 'enable_timer', True))
        self.timer_value = data.get('timer_value', getattr(self, 'timer_value', '05:00'))
        if not self.validate_time_format(str(self.timer_value)):
            self.timer_value = '05:00'
        self.timer_value = str(self.timer_value)
        self.laps_countdown_seconds = self.time_to_seconds(self.timer_value)
        self.timer_start_mode = data.get('timer_start_mode', 'start')
        self.timer_start_mode_var.set(self.timer_start_mode)
        self.team_names = normalize_team_records(data.get('team_names', []))
        self.team_table_title = str(data.get('team_table_title', TEAM_TABLE_DEFAULT_TITLE) or TEAM_TABLE_DEFAULT_TITLE)
        self.team_table_headers = normalize_team_table_headers(data.get('team_table_headers'))
        self.laps_headers = normalize_laps_headers(data.get('laps_headers'))
        self.pre_round_enabled = data.get('pre_round_enabled', True)
        self.pre_round_var.set(self.pre_round_enabled)
        self.robo_import_endpoint = str(
            data.get('robo_import_endpoint', self.robo_import_endpoint) or ROBO_IMPORT_DEFAULT_ENDPOINT
        ).strip()
        self.robo_import_api_key = str(data.get('robo_import_api_key', self.robo_import_api_key) or '')
        self.robo_import_rules = normalize_robo_import_rules(
            data.get('robo_import_rules', self.robo_import_rules)
        )
        self.robo_import_links = normalize_robo_import_links(data.get('robo_import_links', {}))
        self.third_place_enabled = data.get('third_place_enabled', False)
        self.third_place_var.set(self.third_place_enabled)
        self.third_place = data.get('third_place', {"a": "", "b": "", "winner": ""})
        self.third_place_title = data.get('third_place_title', "3. místo")
        self.lap_timer_enabled = data.get('lap_timer_enabled', False)
        self.lap_timer_var.set(self.lap_timer_enabled)
        self.live_led_enabled = bool(data.get('live_led_enabled', False))
        self.live_led_var.set(self.live_led_enabled)
        self.live_led_refresh = normalize_led_refresh(
            data.get('live_led_refresh', DEFAULT_LED_REFRESH)
        )
        self.live_led_refresh_var.set(f"{self.live_led_refresh:.1f}")
        self.reset_live_led_schedule(1, 2)
        promo_valid, promo_text, _promo_error = validate_promo_text(
            data.get('promo_text', self.promo_text)
        )
        self.promo_text = promo_text if promo_valid else ""
        self.promo_mode = normalize_promo_mode(
            data.get('promo_mode', self.promo_mode)
        )
        self.promo_scroll_ms = normalize_promo_scroll_ms(
            data.get('promo_scroll_ms', self.promo_scroll_ms)
        )
        self.promo_active = False
        self.promo_scroll_position = 0
        self.promo_after_id = None
        self._restore_laps_history(
            data.get('laps_teams', {}),
            data.get('laps_max_teams', DEFAULT_LAPS_MAX_TEAMS),
            data.get('laps_active_team_a', 1),
        )
        self.display_port_a = data.get('display_port_a', self.display_port_a)
        self.display_port_b = data.get('display_port_b', self.display_port_b)
        self.display_baud_a = data.get('display_baud_a', self.display_baud_a)
        self.display_baud_b = data.get('display_baud_b', self.display_baud_b)
        self.display_timeout_a = normalize_panel_timeout(data.get('display_timeout_a'), self.display_timeout_a)
        self.display_timeout_b = normalize_panel_timeout(data.get('display_timeout_b'), self.display_timeout_b)
        self.matrix_port_a = data.get('matrix_port_a', self.matrix_port_a)
        self.matrix_port_b = data.get('matrix_port_b', self.matrix_port_b)
        self.matrix_baud_a = data.get('matrix_baud_a', self.matrix_baud_a)
        self.matrix_baud_b = data.get('matrix_baud_b', self.matrix_baud_b)
        self.matrix_timeout_a = normalize_panel_timeout(data.get('matrix_timeout_a'), self.matrix_timeout_a)
        self.matrix_timeout_b = normalize_panel_timeout(data.get('matrix_timeout_b'), self.matrix_timeout_b)
        self.display_scroll_ms_a = normalize_panel_scroll_ms(data.get('display_scroll_ms_a'), DEFAULT_SEVEN_SEGMENT_SCROLL_MS)
        self.display_scroll_ms_b = normalize_panel_scroll_ms(data.get('display_scroll_ms_b'), DEFAULT_SEVEN_SEGMENT_SCROLL_MS)
        self.matrix_scroll_ms_a = normalize_panel_scroll_ms(data.get('matrix_scroll_ms_a'), DEFAULT_MATRIX_SCROLL_MS)
        self.matrix_scroll_ms_b = normalize_panel_scroll_ms(data.get('matrix_scroll_ms_b'), DEFAULT_MATRIX_SCROLL_MS)
        self.display_content_a = normalize_panel_content(data.get('display_content_a'), 'lap_a')
        self.display_content_b = normalize_panel_content(data.get('display_content_b'), 'lap_b')
        self.matrix_content_a = normalize_panel_content(data.get('matrix_content_a'), 'countdown')
        self.matrix_content_b = normalize_panel_content(data.get('matrix_content_b'), 'team_a')
        self.display_content_a_playoff, self.display_content_a_laps = load_panel_content_modes(data, 'display_content_a', 'lap_a')
        self.display_content_b_playoff, self.display_content_b_laps = load_panel_content_modes(data, 'display_content_b', 'lap_b')
        self.matrix_content_a_playoff, self.matrix_content_a_laps = load_panel_content_modes(data, 'matrix_content_a', 'countdown')
        self.matrix_content_b_playoff, self.matrix_content_b_laps = load_panel_content_modes(data, 'matrix_content_b', 'team_a')
        self.view_mode = data.get('view_mode', 'playoff')
        self.view_mode_var.set(self.view_mode)
        self.update_view_mode_gui()
        self.update_view_mode_buttons()
        self.update_promo_button_state()
        self.update_robo_import_menu_state()
        # apply UI lap timer state
        self.apply_lap_timer_visibility()
        self.generate_bracket_with_empty(n)

        # --- LOAD PRE ROUND ---
        pre_titles = data.get('pre_titles', [])
        pre_rounds = data.get('pre_rounds', [])

        if self.pre_round_enabled and pre_rounds:
            if not self.bracket.pre_rounds:
                self.bracket._build_pre([""] * n)

            self.bracket.pre_titles = pre_titles if pre_titles else ["Předkolo"]

            for m_idx, mdata in enumerate(pre_rounds[0]):
                if m_idx < len(self.bracket.pre_rounds[0]):
                    self.bracket.pre_rounds[0][m_idx].a.text = mdata.get('a', '')
                    self.bracket.pre_rounds[0][m_idx].b.text = mdata.get('b', '')
        try:
            # ensure timer menu var exists
            self.timer_menu_var.set(self.enable_timer)
        except Exception:
            pass
        # update timer display/visibility
        try:
            self.timer_label.config(text=self.timer_value)
            self.update_timer_visibility()
        except Exception:
            pass

        # rebuild rounds exactly as in setup
        rounds_in = data.get('rounds', [])
        if rounds_in:
            self.bracket.rounds = []
            for rdata in rounds_in:
                round_list = []
                for m in rdata:
                    a = Slot(m.get('a', ''))
                    b = Slot(m.get('b', ''))
                    round_list.append(Match(a, b))
                self.bracket.rounds.append(round_list)

        # load titles
        titles = data.get('titles', [])
        for i, t in enumerate(titles):
            if i < len(self.bracket.titles):
                self.bracket.titles[i] = t
        if self.bracket.rounds:
            if len(self.bracket.rounds[-1]) > 1:
                self.bracket.rounds[-1] = [self.bracket.rounds[-1][0]]

        # load rounds text
        rounds_in = data.get('rounds', [])
        for r_idx, rd in enumerate(rounds_in):
            if r_idx >= len(self.bracket.rounds):
                break
            matches = self.bracket.rounds[r_idx]
            for m_idx, mdata in enumerate(rd):
                if m_idx >= len(matches):
                    break
                matches[m_idx].a.text = mdata.get('a', '')
                matches[m_idx].b.text = mdata.get('b', '')

        if portable:
            self.bg_image = background
            self.bg_tk = None
        else:
            self.restore_background()

        self.current_winner = data.get('winner', '')
        
        # load USB fields if present in setup file
        self.usb_port = data.get('usb_port', self.usb_port)
        self.usb_baud = data.get('usb_baud', self.usb_baud)
        self.usb_timeout = data.get('usb_timeout', self.usb_timeout)
        if self.usb:
            try:
                self.usb.validate_and_set(self.usb_port, self.usb_baud, self.usb_timeout)
                if self.usb_port:
                    self.gate_sync_state = "disconnected"
                    self.update_usb_status("syncing")
                    self.schedule_gate_resync()
                else:
                    self.finish_gate_resync(False)
            except Exception:
                self.finish_gate_resync(False)

        self.root.update_idletasks()
        self.root.after(50, self.redraw)
        self.persist_user_settings(
            sounds=self.sound_settings, laps_sound_warning_seconds=self.laps_sound_warning_seconds,
            bg_path=self.bg_path, laps_headers=self.laps_headers,
        )
        messagebox.showinfo(self.t('common.done'), self.t('common.loaded'))
        self._log(self.t('common.done'), self.t('common.loaded'))

    # --- Timer methods (MM:SS input, countdown, blinking) ---
    def stop_countdowns_for_mode_change(self):
        self.timer_running = False
        countdown_after_id = getattr(self, 'countdown_after_id', None)
        if countdown_after_id:
            try:
                self.root.after_cancel(countdown_after_id)
            except Exception:
                pass
            self.countdown_after_id = None
        self.stop_blinking()
        self.stop_laps_countdown(reset=True)
        self.update_promo_button_state()

    def on_toggle_timer(self):
        self.enable_timer = self.timer_menu_var.get()
        # persist small settings to user home file
        try:
            spath = os.path.join(os.path.expanduser('~'), '.playoff_settings.json')
            data = {}
            if os.path.exists(spath):
                try:
                    with open(spath, 'r', encoding='utf-8') as f:
                        data = json.load(f)
                except Exception:
                    data = {}
            data['enable_timer'] = self.enable_timer
            data['timer_value'] = self.timer_value
            with open(spath, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except Exception:
            pass
        try:
            self.update_timer_visibility()
        except Exception:
            pass

        if self.view_mode == "laps":
            self.stop_laps_countdown(reset=True)

        self.redraw()

    def on_toggle_lap_timer(self):
        self.lap_timer_enabled = self.lap_timer_var.get()

        self.apply_lap_timer_visibility()

        # save to file
        self.persist_user_settings(
            lap_timer_enabled=self.lap_timer_enabled
        )

    def apply_lap_timer_visibility(self):
        if self.lap_timer_enabled:
            self.lap_label_a.pack(side='left', padx=(10, 5))
            self.lap_label_b.pack(side='left', padx=(0, 20))
        else:
            self.lap_label_a.pack_forget()
            self.lap_label_b.pack_forget()

    def on_toggle_live_led(self):
        self.live_led_enabled = bool(self.live_led_var.get())
        self.reset_live_led_schedule(1, 2)
        self.persist_user_settings(
            live_led_enabled=self.live_led_enabled,
            live_led_refresh=self.live_led_refresh
        )

    def on_set_live_led_refresh(self):
        self.live_led_refresh = normalize_led_refresh(
            self.live_led_refresh_var.get()
        )
        self.live_led_refresh_var.set(f"{self.live_led_refresh:.1f}")
        self.reset_live_led_schedule(1, 2)
        self.persist_user_settings(
            live_led_enabled=self.live_led_enabled,
            live_led_refresh=self.live_led_refresh
        )

    def open_promo_text_dialog(self):
        dlg = tk.Toplevel(self.root)
        self.set_playoff_icon(dlg)
        dlg.title(self.t('promo.dialog_title'))
        dlg.transient(self.root)
        dlg.grab_set()
        w, h = 620, 360
        x = (dlg.winfo_screenwidth() - w) // 2
        y = (dlg.winfo_screenheight() - h) // 2
        dlg.geometry(f"{w}x{h}+{x}+{y}")

        tk.Label(
            dlg,
            text=self.t('promo.text_label'),
            font=("Arial", 11, "bold"),
        ).pack(anchor="w", padx=18, pady=(18, 5))
        text_var = tk.StringVar(value=self.promo_text)
        entry = tk.Entry(dlg, textvariable=text_var, width=58, font=("Arial", 11))
        entry.pack(fill="x", padx=18)
        entry.select_range(0, "end")
        entry.focus_set()
        tk.Label(
            dlg,
            text=self.t('promo.example_hint', maximum=PROMO_TEXT_MAX_LENGTH),
            fg="#555555",
            wraplength=480,
            justify="left",
        ).pack(anchor="w", padx=18, pady=(6, 10))

        tk.Label(
            dlg,
            text=self.t('promo.display_mode_label'),
            font=("Arial", 10, "bold"),
        ).pack(anchor="w", padx=18, pady=(2, 4))
        mode_by_label = {self.t(f'promo.mode.{mode}'): mode for mode in PROMO_MODE_LABELS}
        mode_var = tk.StringVar(value=self.t(f'promo.mode.{self.promo_mode}'))
        mode_combo = ttk.Combobox(
            dlg,
            textvariable=mode_var,
            values=list(mode_by_label),
            state="readonly",
            width=58,
        )
        mode_combo.pack(fill="x", padx=18)

        speed_label_var = tk.StringVar()
        speed_var = tk.IntVar(value=self.promo_scroll_ms)

        def update_speed_label(*_args):
            interval = normalize_promo_scroll_ms(speed_var.get())
            speed_label_var.set(
                self.t('promo.speed_value', characters=1000 / interval, milliseconds=interval)
            )

        tk.Label(
            dlg,
            textvariable=speed_label_var,
            font=("Arial", 10, "bold"),
        ).pack(anchor="w", padx=18, pady=(12, 0))
        speed_scale = tk.Scale(
            dlg,
            from_=PROMO_SCROLL_MAX_MS,
            to=PROMO_SCROLL_MIN_MS,
            resolution=PROMO_SCROLL_STEP_MS,
            orient="horizontal",
            variable=speed_var,
            command=update_speed_label,
            showvalue=False,
            length=560,
        )
        speed_scale.pack(fill="x", padx=18)
        speed_ends = tk.Frame(dlg)
        speed_ends.pack(fill="x", padx=22)
        tk.Label(speed_ends, text=self.t('promo.slower'), fg="#555555").pack(side="left")
        tk.Label(speed_ends, text=self.t('promo.faster'), fg="#555555").pack(side="right")
        tk.Label(
            dlg,
            text=self.t('promo.speed_hint'),
            fg="#555555",
        ).pack(anchor="w", padx=18, pady=(2, 4))
        update_speed_label()

        def save_text():
            valid, promo_text, error = validate_promo_text(text_var.get())
            if not valid:
                messagebox.showerror(self.t('promo.invalid_text_title'), error, parent=dlg)
                return
            self.stop_promo()
            self.promo_text = promo_text
            self.promo_mode = mode_by_label.get(
                mode_var.get(),
                DEFAULT_PROMO_MODE,
            )
            self.promo_scroll_ms = normalize_promo_scroll_ms(speed_var.get())
            self.persist_user_settings(
                promo_text=self.promo_text,
                promo_mode=self.promo_mode,
                promo_scroll_ms=self.promo_scroll_ms,
            )
            self.update_promo_button_state()
            dlg.destroy()

        buttons = tk.Frame(dlg)
        buttons.pack(pady=4)
        tk.Button(buttons, text=self.t('common.save'), width=12, command=save_text).pack(side="left", padx=5)
        tk.Button(buttons, text=self.t('common.cancel'), width=12, command=dlg.destroy).pack(side="left", padx=5)
        dlg.bind("<Return>", lambda _event: save_text())
        dlg.bind("<Escape>", lambda _event: dlg.destroy())
        self.root.wait_window(dlg)

    def is_timing_active(self):
        return any((
            bool(getattr(self, "race_active", False)),
            bool(getattr(self, "timer_running", False)),
            bool(getattr(self, "laps_countdown_running", False)),
            bool(getattr(self, "lap_running_a", False)),
            bool(getattr(self, "lap_running_b", False)),
        ))

    def configured_display_ids(self):
        configured = [
            display_id
            for display_id in range(1, 5)
            if self.panel_settings(display_id)
            and str(getattr(self, self.panel_settings(display_id)[0], "") or "").strip()
        ]
        return configured

    def update_promo_button_state(self):
        button = getattr(self, "promo_btn", None)
        if button is None:
            return
        active = bool(getattr(self, "promo_active", False))
        enabled = bool(
            active
            or (
                getattr(self, "promo_text", "")
                and getattr(self, "usb", None)
                and self.configured_display_ids()
                and not self.is_timing_active()
            )
        )
        button.config(
            state="normal" if enabled else "disabled",
            relief="sunken" if active else "raised",
            bg="#FF9800" if active else self.root.cget("bg"),
            fg="white" if active else "black",
        )

    def start_promo(self):
        if self.is_timing_active():
            messagebox.showwarning(
                self.t('promo.unavailable_title'),
                self.t('promo.unavailable_message'),
            )
            self.update_promo_button_state()
            return False
        if not self.promo_text:
            messagebox.showwarning(
                self.t('promo.text_missing_title'),
                self.t('promo.text_missing_message'),
            )
            return False
        if not self.usb:
            messagebox.showerror(self.t('promo.error_title'), self.t('promo.usb_missing'))
            return False

        self.promo_mode = normalize_promo_mode(self.promo_mode)
        self.promo_scroll_ms = normalize_promo_scroll_ms(self.promo_scroll_ms)
        if self.promo_mode == "continuous":
            initial_text = promo_display_window(self.promo_text, 0)
            command = f"TXT:{initial_text}"
        elif self.promo_mode == "static":
            command = f"TXT:{self.promo_text[:7]}"
        else:
            command = f"SCR:{self.promo_text}"

        sent_to = []
        for display_id in self.configured_display_ids():
            if self.promo_mode == "firmware":
                self.usb.send_display(
                    display_id,
                    f"SPD:{self.promo_scroll_ms}",
                )
            if self.usb.send_display(display_id, command):
                sent_to.append(display_id)
        if not sent_to:
            messagebox.showerror(
                self.t('promo.error_title'),
                self.t('promo.send_failed'),
            )
            self.promo_active = False
            self.update_promo_button_state()
            return False

        self.promo_active = True
        self.play_sound("promo")
        self.promo_scroll_position = 1
        if self.promo_mode == "continuous":
            self.promo_after_id = self.root.after(
                self.promo_scroll_ms,
                self.promo_rotation_tick,
            )
        self.status_var.set("PROMO: " + self.promo_text)
        self.status_label.config(fg="#d26900")
        self.update_promo_button_state()
        return True

    def promo_rotation_tick(self):
        self.promo_after_id = None
        if (
            not bool(getattr(self, "promo_active", False))
            or normalize_promo_mode(getattr(self, "promo_mode", "")) != "continuous"
        ):
            return

        window = promo_display_window(
            self.promo_text,
            self.promo_scroll_position,
        )
        for display_id in self.configured_display_ids():
            self.send_display_latest(display_id, f"TXT:{window}")
        self.promo_scroll_position = (
            self.promo_scroll_position + 1
        ) % len(self.promo_text)
        self.promo_after_id = self.root.after(
            self.promo_scroll_ms,
            self.promo_rotation_tick,
        )

    def stop_promo(self):
        promo_after_id = getattr(self, "promo_after_id", None)
        if promo_after_id:
            try:
                self.root.after_cancel(promo_after_id)
            except Exception:
                pass
        self.promo_after_id = None

        if not bool(getattr(self, "promo_active", False)):
            self.update_promo_button_state()
            return False

        for display_id in self.configured_display_ids():
            self.send_display_latest(display_id, "CLS")
        self.apply_panel_scroll_speeds()
        self.promo_active = False
        status_var = getattr(self, "status_var", None)
        if status_var is not None and str(status_var.get()).startswith("PROMO:"):
            status_var.set("")
        self.update_promo_button_state()
        return True

    def toggle_promo(self):
        if self.promo_active:
            return self.stop_promo()
        return self.start_promo()

    def persist_user_settings(self, *, raise_errors=False, **updates):
        try:
            spath = user_settings_path()
            data = {}

            if os.path.exists(spath):
                try:
                    with open(spath, 'r', encoding='utf-8') as f:
                        data = json.load(f)
                except Exception:
                    data = {}

            data.update(updates)

            with open(spath, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)

        except Exception as exc:
            self._log(f"USER SETTINGS SAVE ERROR: {exc}")
            if raise_errors:
                raise

    def t(self, key, **values):
        """Translate a stable UI key for the selected interface language."""
        return i18n.translate(getattr(self, 'language', i18n.DEFAULT_LANGUAGE), key, **values)

    def change_language(self):
        language = i18n.normalize_language(self.language_var.get())
        if language == self.language:
            return
        self.language = language
        sounds.set_language(language)
        self.persist_user_settings(language=language)
        messagebox.showinfo(self.t('language.dialog.title'), self.t('language.restart_required'), parent=self.root)
        command = [sys.executable]
        if getattr(sys, 'frozen', False):
            command = [sys.executable]
        else:
            command.append(os.path.abspath(__file__))
        subprocess.Popen(command, close_fds=True)
        self.root.destroy()

    def update_timer_visibility(self):
        try:
            if getattr(self, 'timer_window', None) is None:
                return
            if self.enable_timer:
                self.canvas.itemconfigure(self.timer_window, state='normal')
            else:
                self.canvas.itemconfigure(self.timer_window, state='hidden')
        except Exception:
            try:
                if self.enable_timer:
                    self.timer_label.place(relx=0.98, rely=0.98, anchor='se')
                else:
                    self.timer_label.place_forget()
            except Exception:
                pass

    def update_timer_display(self):
        try:
            self.timer_label.config(text=self.timer_value, bg='black', fg='white')
        except Exception:
            pass

    def on_timer_left_click(self, event=None):
        if self.view_mode != "laps" or not self.enable_timer:
            return None
        self.start_laps_countdown()
        return "break"

    def on_timer_right_click(self, event=None):
        dlg = tk.Toplevel(self.root)
        self.set_playoff_icon(dlg)
        dlg.title(self.t('timer.settings_title'))
        dlg.transient(self.root)
        dlg.grab_set()

        tk.Label(dlg, text=self.t('timer.format_prompt')).pack(padx=14, pady=(14, 4))
        value_var = tk.StringVar(value=getattr(self, 'timer_value', '05:00'))
        entry = tk.Entry(dlg, textvariable=value_var, width=15)
        entry.pack(padx=14, pady=4)
        entry.focus_set()

        def on_ok():
            val = value_var.get().strip()
            if not self.validate_time_format(val):
                messagebox.showerror(self.t('common.error'), self.t('timer.invalid_format'), parent=dlg)
                return
            self.timer_value = val
            if self.view_mode == "laps":
                self.stop_laps_countdown(reset=True)
            else:
                self.timer_label.config(text=self.timer_value)
            try:
                spath = os.path.join(os.path.expanduser('~'), '.playoff_settings.json')
                data = {}
                if os.path.exists(spath):
                    with open(spath, 'r', encoding='utf-8') as f:
                        data = json.load(f)
                data['timer_value'] = self.timer_value
                with open(spath, 'w', encoding='utf-8') as f:
                    json.dump(data, f, ensure_ascii=False, indent=2)
            except Exception:
                pass
            dlg.destroy()

        buttons = tk.Frame(dlg)
        buttons.pack(pady=(6, 14))
        tk.Button(buttons, text=self.t('common.ok'), width=10, command=on_ok).pack(side='left', padx=6)
        tk.Button(buttons, text=self.t('common.cancel'), width=10, command=dlg.destroy).pack(side='left', padx=6)
        dlg.bind('<Return>', lambda _event: on_ok())
        dlg.bind('<Escape>', lambda _event: dlg.destroy())
        self.root.wait_window(dlg)

    def start_laps_countdown(self):
        self.stop_promo()
        if self.view_mode != "laps" or not self.enable_timer:
            return False

        maximum = self.time_to_seconds(self.timer_value)
        if maximum <= 0:
            self.stop_laps_countdown(reset=True)
            messagebox.showerror(
                'Chyba',
                'Pro opakovaný odpočet nastav čas větší než 00:00.'
            )
            return False

        self.stop_laps_countdown(reset=False)
        self.laps_countdown_seconds = maximum
        self.laps_sound_warning_played = False
        self.laps_countdown_running = True
        self.update_promo_button_state()
        self.timer_label.config(
            text=self.seconds_to_time(self.laps_countdown_seconds),
            bg='black',
            fg='white'
        )
        self.laps_countdown_after_id = self.root.after(
            1000,
            self.laps_countdown_tick
        )
        return True

    def laps_countdown_tick(self):
        self.laps_countdown_after_id = None
        if (
            not self.laps_countdown_running
            or self.view_mode != "laps"
            or not self.enable_timer
        ):
            return

        maximum = self.time_to_seconds(self.timer_value)
        if maximum <= 0:
            self.stop_laps_countdown(reset=True)
            return

        cycle_restarted = self.laps_countdown_seconds <= 1
        if cycle_restarted:
            self.play_sound("laps_end")
            self.laps_sound_warning_played = False
            self.laps_countdown_seconds = maximum
            self.stop_laps_countdown_blink()
        else:
            self.laps_countdown_seconds -= 1
            warning = getattr(self, "laps_sound_warning_seconds", 10)
            if (warning < maximum and self.laps_countdown_seconds <= warning
                    and not getattr(self, "laps_sound_warning_played", False)):
                self.laps_sound_warning_played = True
                self.play_sound("laps_warning")

        self.timer_label.config(
            text=self.seconds_to_time(self.laps_countdown_seconds),
            fg='white'
        )
        self.refresh_panels_for_content("countdown")
        if not cycle_restarted:
            self.update_laps_countdown_warning()
        self.laps_countdown_after_id = self.root.after(
            1000,
            self.laps_countdown_tick
        )

    def update_laps_countdown_warning(self):
        warning_active = (
            self.laps_countdown_running
            and 0 < self.laps_countdown_seconds <= LAPS_COUNTDOWN_WARNING
        )
        if warning_active:
            if self.laps_countdown_blink_after_id is None:
                self.laps_countdown_blink_state = False
                self.laps_countdown_blink_step()
        else:
            self.stop_laps_countdown_blink()

    def laps_countdown_blink_step(self):
        self.laps_countdown_blink_after_id = None
        if (
            not self.laps_countdown_running
            or self.view_mode != "laps"
            or not self.enable_timer
            or not (0 < self.laps_countdown_seconds <= LAPS_COUNTDOWN_WARNING)
        ):
            self.stop_laps_countdown_blink()
            return

        self.laps_countdown_blink_state = not self.laps_countdown_blink_state
        self.timer_label.config(
            bg='red' if self.laps_countdown_blink_state else 'black',
            fg='white'
        )
        self.laps_countdown_blink_after_id = self.root.after(
            LAPS_COUNTDOWN_BLINK_MS,
            self.laps_countdown_blink_step
        )

    def stop_laps_countdown_blink(self):
        blink_after_id = getattr(self, 'laps_countdown_blink_after_id', None)
        if blink_after_id:
            try:
                self.root.after_cancel(blink_after_id)
            except Exception:
                pass
        self.laps_countdown_blink_after_id = None
        self.laps_countdown_blink_state = False
        try:
            self.timer_label.config(bg='black', fg='white')
        except Exception:
            pass

    def stop_laps_countdown(self, reset=False):
        self.laps_countdown_running = False
        countdown_after_id = getattr(self, 'laps_countdown_after_id', None)
        if countdown_after_id:
            try:
                self.root.after_cancel(countdown_after_id)
            except Exception:
                pass
        self.laps_countdown_after_id = None
        self.stop_laps_countdown_blink()
        self.update_promo_button_state()

        if reset:
            self.laps_countdown_seconds = self.time_to_seconds(self.timer_value)
            try:
                self.timer_label.config(
                    text=self.seconds_to_time(self.laps_countdown_seconds),
                    bg='black',
                    fg='white'
                )
            except Exception:
                pass

    def validate_time_format(self, text):
        try:
            parts = text.split(':')
            if len(parts) != 2:
                return False
            m = int(parts[0]); s = int(parts[1])
            if m < 0 or s < 0 or s >= 60:
                return False
            return True
        except Exception:
            return False

    def time_to_seconds(self, t):
        parts = t.split(':')
        if len(parts) != 2:
            return 0
        return int(parts[0]) * 60 + int(parts[1])

    def seconds_to_time(self, sec):
        m = sec // 60
        s = sec % 60
        return f"{m:02d}:{s:02d}"

    def start_countdown(self):
        self.stop_promo()
        try:
            # stop blinking if active
            self.stop_blinking()
        except Exception:
            pass
        try:
            if getattr(self, 'countdown_after_id', None):
                try:
                    self.root.after_cancel(self.countdown_after_id)
                except Exception:
                    pass
                self.countdown_after_id = None
        except Exception:
            self.countdown_after_id = None
        try:
            self.current_seconds = self.time_to_seconds(self.timer_value)
            self.timer_label.config(text=self.seconds_to_time(self.current_seconds))
            # Reset only panels explicitly configured for a lane in the active
            # mode. A LAPS panel with a fixed team must keep its own scrolling.
            self.reset_led_times(1, 2)
            self.refresh_panels_for_content("countdown")
            self.timer_running = True
            self.update_promo_button_state()
            # schedule tick
            self.countdown_after_id = self.root.after(1000, self.countdown_tick)
        except Exception:
            pass

    def countdown_tick(self):
        try:
            if not getattr(self, 'timer_running', False):
                return
            if self.current_seconds <= 0:
                self.timer_running = False
                self.lap_running_a = False
                self.lap_running_b = False
                self.update_promo_button_state()
                if self.lap_after_id:
                    try:
                        self.root.after_cancel(self.lap_after_id)
                    except:
                        pass
                self.start_blinking()
                return
            self.current_seconds -= 1
            if self.current_seconds == 0:
                self.play_sound("playoff_end")
            try:
                self.timer_label.config(text=self.seconds_to_time(self.current_seconds))
            except Exception:
                pass
            self.refresh_panels_for_content("countdown")
            self.countdown_after_id = self.root.after(1000, self.countdown_tick)
        except Exception:
            pass

    def start_blinking(self):
        try:
            self.timer_blink = True
            self.blink_state = False
            # kickoff blink loop
            self._blink_step()
        except Exception:
            pass

    def _blink_step(self):
        try:
            if not getattr(self, 'timer_blink', False):
                return
            self.blink_state = not getattr(self, 'blink_state', False)
            if self.blink_state:
                self.timer_label.config(bg='red', fg='white')
            else:
                self.timer_label.config(bg='white', fg='red')
            # schedule next
            self.blink_after_id = self.root.after(500, self._blink_step)
        except Exception:
            pass

    def stop_blinking(self):
        try:
            self.timer_blink = False
            if getattr(self, 'blink_after_id', None):
                try:
                    self.root.after_cancel(self.blink_after_id)
                except Exception:
                    pass
                self.blink_after_id = None
            self.timer_label.config(bg='black', fg='white')
        except Exception:
            pass


    def _auto_resolve_byes(self):
        """Automatic BYE teams"""
        rounds = self.bracket.rounds
        last_round_index = len(rounds) - 1  # poslední kolo je Vítěz

        for r_idx in range(len(rounds) - 1):
            if r_idx == last_round_index:
                continue

            matches = rounds[r_idx]

            for m_idx, match in enumerate(matches):

                a = match.a.text.strip()
                b = match.b.text.strip()

                if (a and not b) or (b and not a):
                    winner = a if a else b

                    next_index = m_idx // 2
                    next_match = rounds[r_idx + 1][next_index]
                    side = 'a' if (m_idx % 2 == 0) else 'b'

                    if side == 'a':
                        next_match.a.text = winner
                    else:
                        next_match.b.text = winner


    # --- editing title (wide dialog) ---                       
    def edit_title(self, r_idx):
        if self.lock_edit:
            return

        dlg = tk.Toplevel(self.root)
        self.set_playoff_icon(dlg)
        dlg.title(self.t('bracket.change_title'))
        dlg.transient(self.root)
        dlg.grab_set()

        tk.Label(dlg, text='Nadpis:').pack(padx=10, pady=(10, 4))

        ent = tk.Entry(dlg, width=40)
        current = self.bracket.titles[r_idx] if r_idx < len(self.bracket.titles) else ""
        ent.insert(0, current)
        ent.pack(padx=10, pady=4)
        ent.focus_set()

        def on_ok():
            new_title = ent.get().strip()
            if r_idx < len(self.bracket.titles):
                self.bracket.titles[r_idx] = new_title
            dlg.destroy()
            self.redraw()

        def on_cancel():
            dlg.destroy()

        btns = tk.Frame(dlg)
        btns.pack(pady=10)
        tk.Button(btns, text=self.t('common.ok'), width=10, command=on_ok).pack(side="left", padx=6)
        tk.Button(btns, text=self.t('common.cancel'), width=10, command=on_cancel).pack(side="left", padx=6)

        dlg.bind("<Return>", lambda e: on_ok())
        dlg.bind("<Escape>", lambda e: on_cancel())

        self.root.wait_window(dlg)

    def edit_team_table_title(self):
        if self.lock_edit:
            return

        dlg = tk.Toplevel(self.root)
        self.set_playoff_icon(dlg)
        dlg.title(self.t('bracket.edit_team_table_title'))
        dlg.transient(self.root)
        dlg.grab_set()

        tk.Label(dlg, text=self.t('bracket.title_label')).pack(padx=10, pady=(10, 4))
        ent = tk.Entry(dlg, width=40)
        ent.insert(0, getattr(self, "team_table_title", TEAM_TABLE_DEFAULT_TITLE))
        ent.pack(padx=10, pady=4)
        ent.focus_set()

        def on_ok():
            self.team_table_title = ent.get().strip() or TEAM_TABLE_DEFAULT_TITLE
            dlg.destroy()
            self.redraw()

        buttons = tk.Frame(dlg)
        buttons.pack(pady=10)
        tk.Button(buttons, text=self.t('common.ok'), width=10, command=on_ok).pack(side="left", padx=6)
        tk.Button(buttons, text=self.t('common.cancel'), width=10, command=dlg.destroy).pack(side="left", padx=6)
        dlg.bind("<Return>", lambda _event: on_ok())
        dlg.bind("<Escape>", lambda _event: dlg.destroy())
        self.root.wait_window(dlg)

    def get_team_table_headers(self):
        self.team_table_headers = normalize_team_table_headers(
            getattr(self, "team_table_headers", TEAM_TABLE_DEFAULT_HEADERS)
        )
        return self.team_table_headers

    def edit_team_table_header(self, index):
        if self.lock_edit:
            return

        headers = self.get_team_table_headers()
        dlg = tk.Toplevel(self.root)
        self.set_playoff_icon(dlg)
        dlg.title(self.t('teams.edit_header_title'))
        dlg.transient(self.root)
        dlg.grab_set()

        tk.Label(dlg, text=self.t('common.header')).pack(padx=10, pady=(10, 4))
        ent = tk.Entry(dlg, width=40)
        ent.insert(0, headers[index])
        ent.pack(padx=10, pady=4)
        ent.focus_set()

        def on_ok():
            headers[index] = ent.get().strip() or TEAM_TABLE_DEFAULT_HEADERS[index]
            self.team_table_headers = headers
            dlg.destroy()
            self.redraw()

        buttons = tk.Frame(dlg)
        buttons.pack(pady=10)
        tk.Button(buttons, text=self.t('common.ok'), width=10, command=on_ok).pack(side="left", padx=6)
        tk.Button(buttons, text=self.t('common.cancel'), width=10, command=dlg.destroy).pack(side="left", padx=6)
        dlg.bind("<Return>", lambda _event: on_ok())
        dlg.bind("<Escape>", lambda _event: dlg.destroy())
        self.root.wait_window(dlg)

    def edit_laps_header(self, lane, index):
        if self.lock_edit:
            return
        headers = normalize_laps_headers(getattr(self, "laps_headers", None))
        dlg = tk.Toplevel(self.root)
        self.set_playoff_icon(dlg)
        dlg.title(self.t('laps.edit_header_title', lane=lane.upper()))
        dlg.transient(self.root)
        dlg.grab_set()
        tk.Label(dlg, text=self.t('common.header')).pack(padx=10, pady=(10, 4))
        entry = tk.Entry(dlg, width=40)
        entry.insert(0, headers[lane][index])
        entry.pack(padx=10, pady=4)
        entry.focus_set()

        def on_ok():
            headers[lane][index] = entry.get().strip() or LAPS_DEFAULT_HEADERS[index]
            self.laps_headers = headers
            self.persist_user_settings(laps_headers=headers)
            dlg.destroy()
            self.redraw()

        buttons = tk.Frame(dlg)
        buttons.pack(pady=10)
        tk.Button(buttons, text=self.t('common.ok'), width=10, command=on_ok).pack(side="left", padx=6)
        tk.Button(buttons, text=self.t('common.cancel'), width=10, command=dlg.destroy).pack(side="left", padx=6)
        dlg.bind("<Return>", lambda _event: on_ok())
        dlg.bind("<Escape>", lambda _event: dlg.destroy())
        self.root.wait_window(dlg)


    # --- editing UI (wide dialog) ---
    def edit_slot_dialog(self, r_idx, m_idx, side):
        if self.lock_edit:
            return
        m = self.bracket.rounds[r_idx][m_idx]
        slot = m.a if side == 'a' else m.b
        # create custom dialog
        dlg = tk.Toplevel(self.root)
        self.set_playoff_icon(dlg)
        dlg.title(self.t('bracket.enter_team_title'))
        dlg.transient(self.root)
        dlg.grab_set()
        w = 480
        h = 120
        x = (dlg.winfo_screenwidth() - w)//2
        y = (dlg.winfo_screenheight() - h)//2
        dlg.geometry(f'{w}x{h}+{x}+{y}')
        tk.Label(dlg, text=self.t('bracket.enter_team_label')).pack(anchor='w', padx=10, pady=(10,0))
        ent = tk.Entry(dlg, width=60)
        ent.pack(padx=10, pady=8)
        ent.insert(0, slot.text)
        ent.focus_set()
        def on_ok():
            slot.text = ent.get()
            dlg.destroy()
            self.redraw()
        def on_cancel():
            dlg.destroy()
        btnf = tk.Frame(dlg)
        btnf.pack(pady=6)
        tk.Button(btnf, text=self.t('common.ok'), command=on_ok).pack(side='left', padx=8)
        tk.Button(btnf, text=self.t('common.cancel'), command=on_cancel).pack(side='left')
        dlg.bind('<Return>', lambda e: on_ok())
        dlg.bind('<Escape>', lambda e: on_cancel())
        self.root.wait_window(dlg)

    def edit_winner_dialog(self):
        if self.lock_edit:
            return
        dlg = tk.Toplevel(self.root)
        self.set_playoff_icon(dlg)
        dlg.title(self.t('bracket.enter_winner_title'))
        dlg.transient(self.root)
        dlg.grab_set()

        tk.Label(dlg, text=self.t('bracket.enter_winner_label')).pack(padx=10, pady=(10, 4))
        ent = tk.Entry(dlg, width=40)
        ent.pack(padx=10, pady=6)
        ent.insert(0, self.current_winner)
        ent.focus_set()

        def on_ok():
            new_val = ent.get().strip()

            last_round = len(self.bracket.rounds) - 1
            winner_match = self.bracket.rounds[last_round][0]

            winner_match.a.text = new_val
            winner_match.b.text = ""

            self.current_winner = new_val
            self.update_third_place_from_semifinal()
            dlg.destroy()
            self.redraw()

        def on_cancel():
            dlg.destroy()

        btn = tk.Frame(dlg)
        btn.pack(pady=10)
        tk.Button(btn, text=self.t('common.ok'), command=on_ok).pack(side="left", padx=6)
        tk.Button(btn, text=self.t('common.cancel'), command=on_cancel).pack(side="left", padx=6)

        dlg.bind("<Return>", lambda e: on_ok())
        dlg.bind("<Escape>", lambda e: on_cancel())

        self.root.wait_window(dlg)

    # --- promote (right-click) ---
    def promote(self, r_idx, m_idx, side):
        match = self.bracket.rounds[r_idx][m_idx]
        winner = match.a.text.strip() if side == 'a' else match.b.text.strip()

        if not winner:
            messagebox.showwarning(self.t('common.warning'), self.t('bracket.empty_slot_warning'))
            return

        if r_idx + 1 < len(self.bracket.rounds):
            next_index = m_idx // 2
            next_match = self.bracket.rounds[r_idx + 1][next_index]
            next_side = 'a' if (m_idx % 2 == 0) else 'b'
            target = next_match.a if next_side == 'a' else next_match.b

            if target.text:
                if not messagebox.askyesno(self.t('bracket.overwrite_title'), self.t('bracket.overwrite_target_message')):
                    return

            target.text = winner
            self.play_sound("click")
            self.update_third_place_from_semifinal()
            self.redraw()
            return

        winner_round_index = len(self.bracket.rounds) - 1   
        winner_match = self.bracket.rounds[winner_round_index][0]

        winner_match.a.text = winner
        winner_match.b.text = ""  
        self.play_sound("click")

        self.update_third_place_from_semifinal()
        self.redraw()
        return

    def promote_third_place(self, side):
        val = self.third_place[side].strip()
        if not val:
            return

        if self.third_place["winner"]:
            if not messagebox.askyesno(self.t('bracket.overwrite_title'), self.t('bracket.overwrite_third_place_message')):
                return

        self.third_place["winner"] = val
        self.play_sound("click")
        self.redraw()    

    def edit_third_place_title(self):
        if self.lock_edit:
            return

        dlg = tk.Toplevel(self.root)
        self.set_playoff_icon(dlg)
        dlg.title(self.t('bracket.third_place_title'))

        ent = tk.Entry(dlg, width=30)
        ent.pack(padx=10, pady=10)
        ent.insert(0, self.third_place_title)
        ent.focus()

        def ok():
            self.third_place_title = ent.get()
            dlg.destroy()
            self.redraw()

        tk.Button(dlg, text=self.t('common.ok'), command=ok).pack(pady=5)
        dlg.bind("<Return>", lambda e: ok())            

    # --- reset vs clear ---
    def reset_values(self):
        if not self.bracket:
            return
        if not messagebox.askyesno(
            self.t('bracket.clear_content_title'),
            self.t('bracket.clear_content_message'),
            parent=self.root,
        ):
            return
        # --- NORMAL ROUNDS ---
        for r in self.bracket.rounds:
            for m in r:
                m.a.text = ''
                m.b.text = ''
        # --- PRE ROUND ---
        if self.pre_round_enabled and self.bracket.pre_rounds:
            for r in self.bracket.pre_rounds:
                for m in r:
                    m.a.text = ''
                    m.b.text = ''
        # --- WINNER ---
        self.current_winner = ""
        # --- THIRD PLACE ---
        self.third_place = {"a": "", "b": "", "winner": ""}
        self.redraw()

    def clear_all(self):
        if not messagebox.askyesno(
            self.t('bracket.clear_all_title'),
            self.t('bracket.clear_all_message'),
            icon="warning",
            parent=self.root,
        ):
            return
        # Clear everything: remove bracket and background; user must generate again.
        self.clear_all_laps_history(confirm=False, redraw=False)
        self.bracket = None
        self.canvas.delete("all")
        self.bg_path = None
        self.bg_image = None
        self.bg_tk = None
        self.canvas_bg = CANVAS_BG_DEFAULT
        self.canvas.config(bg=self.canvas_bg)
        self.team_var.set('0')
        self.canvas.delete('all')

    # --- background functions ---
    def restore_background(self):
        self.bg_tk = None
        self.bg_image = self.read_background(self.bg_path)

    @staticmethod
    def read_background(path):
        if path and PIL_AVAILABLE:
            try:
                with Image.open(path) as image:
                    return image.convert('RGBA')
            except (OSError, ValueError):
                pass
        return None

    def load_bg_image(self):
        if not PIL_AVAILABLE:
            messagebox.showerror(self.t('background.pillow_error_title'), self.t('background.pillow_missing'))
            return
        path = filedialog.askopenfilename(title=self.t('background.choose_image'), filetypes=[(self.t('background.images_file_type'),'*.png;*.jpg;*.jpeg;*.bmp;*.gif')])
        if not path:
            return
        try:
            img = Image.open(path).convert('RGBA')
            self.bg_path = path
            self.bg_image = img
            self.bg_tk = None
            self.persist_user_settings(bg_path=self.bg_path)
            messagebox.showinfo(self.t('background.loaded_title'), self.t('background.loaded_message', path=os.path.basename(path)))
            self.redraw()
        except Exception as e:
            messagebox.showerror(self.t('common.error'), str(e))

    def remove_bg(self):
        self.bg_path = None
        self.bg_image = None
        self.bg_tk = None
        self.persist_user_settings(bg_path=None)
        self.redraw()
        messagebox.showinfo(self.t('setup.saved_title'), self.t('background.removed'))

    # --- help ---
    def show_help(self):
        dlg = tk.Toplevel(self.root)
        self.set_playoff_icon(dlg)
        dlg.title(self.t('help.title'))
        dlg.transient(self.root)
        dlg.grab_set()
        dlg.geometry("800x600")

        frame = tk.Frame(dlg)
        frame.pack(fill="both", expand=True, padx=10, pady=10)

        scrollbar = tk.Scrollbar(frame)
        scrollbar.pack(side="right", fill="y")

        text = tk.Text(
            frame,
            wrap="word",
            yscrollcommand=scrollbar.set,
            font=("Arial", 11)
        )
        text.pack(side="left", fill="both", expand=True)

        scrollbar.config(command=text.yview)

        help_text = (
            "NÁPOVĚDA – PLAYOFF GENERÁTOR\n"
            "Autor: Martin Pihrt © www.pihrt.com\n\n"
            "Zdrojový kód projektu: https://github.com/pihrt-com/playoff\n\n"

            "=== ZÁKLADNÍ OVLÁDÁNÍ ===\n"
            "- Počet týmů: Nastavení → Počet týmů max 24\n"
            "- Generovat prázdné týmy: Nastavení → Generovat týmy\n"
            "- Editace týmu: Levé tlačítko myši na buňku\n"
            "- Postup do dalšího kola: Pravé tlačítko myši na tým\n"
            "- Zamknout editaci: Nastavení → Zamknout editaci týmů\n"
            "- Smazat obsah: Vymaže pouze názvy týmů\n"
            "- Vymazat vše: Odstraní pavouka i pozadí\n\n"

            "=== IMPORT ONLINE Z ROBO ===\n"
            "Nastavení → Import online z ROBO\n"
            "- Nastavení importu ukládá HTTPS adresu, API klíč a klíč šestnácti slotů předkola i osmifinále\n"
            "- Náhled stáhne aktuální JSON ROBO, zobrazí místní datum a čas vytvoření dat a před potvrzením nic nezmění\n"
            "- Import je dostupný jen při zapnutém předkole a pavouku pro 16 týmů\n"
            "- Předkolo se vyplní celé; v osmifinále zůstávají místa vítězů předkola prázdná\n"
            "- Pravé tlačítko na vítězi předkola jej přenese podle modré spojnice do určeného slotu osmifinále\n\n"

            "=== KOLO A TITULKY ===\n"
            "- Kliknutím na nadpis kola lze změnit jeho název\n"
            "- Poslední sloupec je vždy VÍTĚZ\n\n"

            "=== POJMENOVÁNÍ TÝMŮ ===\n"
            "Nastavení → Pojmenování týmů\n"
            "- Sloupce: ID týmu / škola nebo adresa / jméno soutěžícího / nejlepší čas jízdy\n"
            "- Neomezený počet řádků\n"
            "- Ruční editace ID, školy a soutěžícího\n"
            "- Nejlepší čas jízdy se automaticky přebírá z nejrychlejšího platného zeleného kola LAPS\n"
            "- Import z Excelu přijme i nevyplněné nové sloupce\n"
            "- Export do Excelu obsahuje nejlepší čas pouze v milisekundách\n"
            "- Tlačítko Smazat vše\n"
            "- Data se ukládají do souboru spolu s pavoukem\n\n"

            "=== TABULKA VPRAVO OD PAVOUKA ===\n"
            "- Při zapnutém předkole se automaticky generuje z předkola i Kola 1 bez duplicitních ID\n"
            "- Zobrazuje pouze ID, které existují v pojmenování týmů\n"
            "- Zobrazuje ID, školu, soutěžícího a nejlepší čas jízdy\n"
            "- Nadpis Účastníci soutěže lze kliknutím změnit\n"
            "- Řazení je číselně vzestupně\n"
            "- Velikost písma odpovídá nastavení velikosti pavouka; nejlepší čas používá kompaktní velikost, aby zůstal v jednom řádku\n\n"

            "=== LICHÝ POČET TÝMŮ ===\n"
            "Nastavení → Chování při lichém počtu vítězů\n"
            "- Automatický BYE\n"
            "- Ruční postup\n"
            "- Čekající hráč\n\n"

            "=== VZHLED ===\n"
            "Nastavení → Velikost písma\n"
            "- Malé / Střední / Velké\n\n"
            "Nastavení → Tloušťka čar\n"
            "- Normální / Silné\n\n"
            "Nastavení → Barva pozadí\n"
            "Nastavení → Načíst pozadí\n"
            "Nastavení → Smazat pozadí\n\n"

            "=== USB SEMAFOR ===\n"
            "Nastavení → USB nastavení – brána a panely\n"
            "- Bránu i každý LED displej lze samostatně vypnout volbou Nepoužívat\n"
            "- Jeden COM port nelze současně přiřadit více zařízením\n"
            "- Pravá část dialogu ukazuje nalezenou bránu a LED displeje\n"
            "- Nastavení Baud rate (výchozí 115200)\n"
            "- Timeout odpovědi (výchozí 10 s)\n\n"
            "- TEST ID-x ověří právě zvolený port bez nutnosti uložit nastavení; RESET ID-x uzavře pouze tento panel a obnoví jeho aktuální obsah\n\n"
            "Tlačítko START:\n"
            "- Odešle text 'start' do zařízení\n"
            "- Očekává zpět text 'ok'\n"
            "- Stav je zobrazen v horní liště\n\n"

            "=== ODPOČET ===\n"
            "Nastavení → Povolit odpočet\n"
            "- Volba zobrazuje časovač MM:SS v režimech PLAYOFF i LAPS\n"
            "- Pravým tlačítkem myši lze změnit společný nastavený čas\n\n"
            "Režim PLAYOFF:\n"
            "- Pod vítězem se zobrazí jednorázový odpočet\n"
            "Režim spuštění odpočtu:\n"
            "- Spustit odpočet ihned (po START)\n"
            "- Spustit odpočet až po semaforu (OK)\n\n"

            "Režim LAPS:\n"
            "- Odpočet je dole uprostřed nad poli A a B\n"
            "- Levé tlačítko spustí odpočet od nastaveného maxima nebo jej kdykoliv resetuje\n"
            "- Po vypršení se odpočet automaticky obnoví a pokračuje v dalším cyklu\n"
            "- Posledních 10 sekund bliká pozadí černě a červeně, text zůstává bílý\n"
            "- Vypnutí odpočtu nebo změna režimu cyklus zastaví\n\n"

            "=== TÝMY A HISTORIE V LAPS ===\n"
            "- Modrá tlačítka Team, + a − přepínají dvojice týmů 1/2, 3/4 a dále; vedle tlačítek je aktuální dvojice vždy viditelná\n"
            "- Každý tým má vlastní historii a vlastní pokračující číslování ve sloupci Jízda\n"
            "- Kliknutím na modré záhlaví změníš název jednotlivého sloupce zvlášť pro A a B\n"
            "- Přepnutí na jinou dvojici původní výsledky nesmaže; po návratu se znovu zobrazí\n"
            "- Nad tabulkami se při přesné shodě ID zobrazí škola a soutěžící z Pojmenování týmů\n"
            "- Nastavení → LAPS → LAPS max počet týmů přijímá sudé číslo nejméně 2\n"
            "- Nastavení → LAPS umožňuje po potvrzení vymazat výsledky všech týmů\n"
            "- Tlačítka SMAZAT nad tabulkami mažou jen právě zobrazenou dvojici\n\n"

            "=== PLATNOST KOL V LAPS ===\n"
            "- U každého záznamu A i B tlačítko ZNEPLATNIT řádek přeškrtne, ale nesmaže jej ani nezmění tým či číslo jízdy\n"
            "- Neplatné záznamy se nezapočítávají do zeleně označeného nejrychlejšího kola\n"
            "- Tlačítko OBNOVIT vrátí záznam mezi platná kola\n\n"

            "=== ČAS KOLA NA LED DISPLEJI ===\n"
            "Nastavení → Měřit a zobrazit čas kola\n"
            "- Zobrazí měřený čas drah A a B v aplikaci\n"
            "Nastavení → Odesílat na LED průběžný čas\n"
            "- Je-li volba zapnutá, během jízdy pravidelně aktualizuje příslušný LED displej\n"
            "- Po dokončení dráhy zůstane na jejím displeji konečný čas\n"
            "Nastavení → Rychlost obnovování\n"
            "- Nabízí intervaly od 0,1 s do 1,0 s\n"
            "- Kratší interval znamená plynulejší aktualizaci displeje\n\n"

            "=== PROPAGAČNÍ TEXT NA LED DISPLEJÍCH ===\n"
            "Nastavení → Nastavit propagační text\n"
            "- Uloží text o délce nejvýše 79 základních znaků bez diakritiky\n"
            "- Plynulá rotace řízená aplikací funguje i se starším firmwarem panelu\n"
            "- Další volby jsou nativní rolování panelu SCR a statický text TXT\n"
            "- Posuvník nastavuje rychlost 1 až 20 znaků za sekundu\n"
            "- Text, režim i rychlost se ukládají do uživatelského nastavení a projektu\n"
            "- Tlačítko PROMO vedle režimu LAPS odešle text na všechny nastavené LED displeje\n"
            "- PROMO je dostupné pouze tehdy, když neběží odpočet, závod ani měření času\n"
            "- START nebo potvrzená změna režimu PLAYOFF/LAPS propagační text z displejů smaže\n\n"

            "=== PDF EXPORT ===\n"
            "Nastavení → Export do PDF PLAYOFF\n"
            "- První stránka: pavouk + vítěz + datum a čas exportu\n"
            "- Další stránka: tabulka pojmenování týmů\n"
            "Nastavení → Export do PDF LAPS\n"
            "- Vytvoří jednu stránku pro každý nastavený tým se všemi jeho jízdami\n"
            "- Pod nadpisem uvede školu, soutěžícího a nejlepší platný čas týmu\n"
            "- Zachová barevné rozlišení nejrychlejších, krátkých a neplatných jízd\n\n"

            "=== PROJEKTOROVÝ REŽIM ===\n"
            "Nastavení → Celá obrazovka ZAP/VYP\n"
            "- Přepne aplikaci na fullscreen\n"
            "- Klávesa ESC režim ukončí\n\n"

            "=== ZVUKY ===\n"
            "Nastavení → Zvuky\n"
            "- V knihovně jsou vestavěná pípnutí a lze přidat vlastní WAV nebo MP3.\n"
            "- Každá událost má výběr zvuku, přepínač, hlasitost 0–100 % a tlačítko Test.\n"
            "- V knihovně lze přidat více souborů WAV nebo MP3 najednou. Stop zvuku zastaví právě přehrávané zvuky.\n"
            "- Předstih v LAPS se zadává v sekundách a upozornění zazní jednou za cyklus.\n\n"

            "=== UKLÁDÁNÍ A NAČÍTÁNÍ ===\n"
            "Nastavení → Uložit do souboru (pouze nastavení)\n"
            "- Uloží stav soutěže a nastavení do .setup nebo JSON včetně odkazů na vlastní média.\n\n"
            "Nastavení → Uložit do složky (ZIP)\n"
            "- Přidá do ZIPu knihovnu vlastních zvuků a právě použité obrázkové pozadí.\n\n"
            "Nastavení → Načíst ze souboru\n"
            "- Načte .setup, JSON nebo ZIP včetně přibalených médií.\n\n"

            "=== AKTUALIZACE ===\n"
            "Nastavení → Kontrola aktualizace\n"
            "- Ověří novou verzi programu na internetu\n"
            "- Samostatné okno ukazuje stav stahování, velikost a průběh v procentech\n"
            "- Stažený instalátor se před spuštěním ověří podle velikosti a SHA-256\n"
            "- Při chybě lze stahování zopakovat nebo znovu spustit původní Playoff\n\n"

            "=== DEBUG ===\n"
            "Nastavení → Debug\n"
            "- Zobrazuje zjištěné COM porty, stav GATE a každého panelu ID-1 až ID-4, fronty odesílání i historii událostí programu a USB\n"
            "- Historii lze vymazat; okno ji při otevření průběžně aktualizuje\n\n"

            "=== ČAS A DATUM ===\n"
            "- V horní liště se zobrazuje aktuální datum a čas v reálném čase\n"
        )

        text.insert("1.0", self.t('help.content'))
        repository_url = "https://github.com/pihrt-com/playoff"
        link_start = text.search(repository_url, "1.0", tk.END)
        if link_start:
            link_end = f"{link_start}+{len(repository_url)}c"
            text.tag_add("repository_link", link_start, link_end)
            text.tag_config("repository_link", foreground="#1565c0", underline=True)
            text.tag_bind("repository_link", "<Button-1>", lambda _event: webbrowser.open_new_tab(repository_url))
            text.tag_bind("repository_link", "<Enter>", lambda _event: text.config(cursor="hand2"))
            text.tag_bind("repository_link", "<Leave>", lambda _event: text.config(cursor=""))
        text.config(state="disabled")

        btn = tk.Button(dlg, text=self.t('common.close'), command=dlg.destroy)
        btn.pack(pady=8)

        dlg.bind("<Escape>", lambda e: dlg.destroy())
        self.root.wait_window(dlg)

    # --- fullscreen ---
    def toggle_projector(self):
        self.projector_mode = self.fullscreen_var.get()
        # aktivace fullscreen
        self.root.attributes('-fullscreen', self.projector_mode)
        self.root.after(50, self.redraw)

    def exit_fullscreen(self):
        self.projector_mode = False
        self.fullscreen_var.set(False)
        self.root.attributes('-fullscreen', False)
        self.root.after(50, self.redraw)

    def build_team_lookup_from_round1(self):
        if not self.bracket or not self.bracket.rounds:
            return []

        ids = []
        source_rounds = []
        if self.pre_round_enabled and self.bracket.pre_rounds:
            source_rounds.append(self.bracket.pre_rounds[0])
        source_rounds.append(self.bracket.rounds[0])

        for source_round in source_rounds:
            for match in source_round:
                for slot in (match.a, match.b):
                    team_id = slot.text.strip()
                    if team_id and team_id not in ids:
                        ids.append(team_id)

        lookup = {
            record["id"].strip(): record
            for record in normalize_team_records(self.team_names)
        }

        result = []
        for tid in ids:
            if tid in lookup:
                result.append((tid, lookup[tid]))

        def sort_key(x):
            try:
                return int(x[0])
            except Exception:
                return 10**9

        result.sort(key=sort_key)
        return result

    def team_record_by_id(self, team_id):
        """Return team naming data only for an exact, non-empty ID match."""
        requested_id = str(team_id).strip()
        if not requested_id:
            return None
        for record in normalize_team_records(getattr(self, "team_names", [])):
            if record["id"].strip() == requested_id:
                return record
        return None

    def team_best_lap_ms(self, team_id):
        """Return the green LAPS time for a team without modifying saved names."""
        requested_id = str(team_id).strip()
        if not requested_id:
            return None
        try:
            numeric_id = int(requested_id)
        except (TypeError, ValueError):
            return None
        if str(numeric_id) != requested_id or numeric_id < 1:
            return None

        active_team_a = int(getattr(self, "laps_active_team_a", 1))
        if numeric_id == active_team_a:
            records = getattr(self, "laps_a", [])
        elif numeric_id == active_team_a + 1:
            records = getattr(self, "laps_b", [])
        else:
            state = getattr(self, "laps_teams", {}).get(requested_id, {})
            records = state.get("records", []) if isinstance(state, dict) else []
        return best_valid_lap_ms(records)

    def team_best_time_display(self, team_id):
        """Return the derived UI value while Excel keeps only milliseconds."""
        milliseconds = self.team_best_lap_ms(team_id)
        if milliseconds is None:
            return ""
        return f"{format_lap_ms(milliseconds)} ({milliseconds})"

    def team_export_row(self, record):
        """Return Excel values with the derived best time as raw milliseconds."""
        normalized = normalize_team_record(record)
        best_time = self.team_best_lap_ms(normalized["id"])
        return [
            normalized["id"],
            normalized["school"],
            normalized["participant"],
            best_time if best_time is not None else "",
        ]

    def laps_pdf_team_summary(self, team_id):
        """Return optional team naming data and the derived best LAPS time."""
        lines = []
        record = self.team_record_by_id(team_id)
        if record:
            if record["school"]:
                lines.append(f"Škola: {record['school']}")
            if record["participant"]:
                lines.append(f"Soutěžící: {record['participant']}")
        best_time = self.team_best_time_display(team_id)
        if best_time:
            lines.append(f"Nejlepší čas: {best_time}")
        return lines

    # --- playoff mode ---
    def redraw(self):
        self.canvas.delete("all")
        self.timer_window = None
        if self.view_mode == "laps":
            self.draw_laps()
            return

        self.rect_items.clear()
        self.text_items.clear()
        self.title_items.clear()
        self.line_items.clear()

        # --- BACKGROUND IMAGE ---
        if self.bg_image and PIL_AVAILABLE:
            try:
                cw = self.canvas.winfo_width()
                ch = self.canvas.winfo_height()

                if cw > 1 and ch > 1:
                    # scale image to canvas size
                    img = self.bg_image.resize((cw, ch), Image.LANCZOS)
                    self.bg_tk = ImageTk.PhotoImage(img)
                    self.canvas.create_image(0, 0, image=self.bg_tk, anchor="nw")
            except Exception as e:
                self._log("BACKGROUND ERROR:", e)

        if not self.bracket:
            return

        width = self.root.winfo_screenwidth() if self.projector_mode else max(800, self.canvas.winfo_width())
        height = self.root.winfo_screenheight() if self.projector_mode else max(600, self.canvas.winfo_height())
        self.canvas.config(width=width, height=height, bg=self.canvas_bg)

        rounds = self.bracket.rounds
        pre_rounds = self.bracket.pre_rounds if self.pre_round_enabled else []
        rounds_count = len(rounds)
        last_round = rounds_count - 1
        final_real_round = last_round - 1

        # --- font sizes ---
        if self.font_scale == 'large':
            cell_font_size = 28
        elif self.font_scale == 'small':
            cell_font_size = 12
        else:
            cell_font_size = 14

        cell_font = tkfont.Font(family="Arial", size=cell_font_size)

        if self.font_scale == 'large':
            title_font_size = 13
        elif self.font_scale == 'medium':
            title_font_size = 11
        else:
            title_font_size = 8

        title_font = ("Arial", title_font_size, "bold")

        # --- column widths ---
        col_widths = []
        padding = 20
        min_w = 60
        max_w = 220

        for r_idx, matches in enumerate(rounds):
            if r_idx == last_round:
                winner_match = rounds[last_round][0]
                winner_text = winner_match.a.text.strip() or winner_match.b.text.strip() or self.current_winner
                text_px = cell_font.measure(winner_text)
                col_widths.append(max(min_w, min(max_w, text_px + padding)))
                continue

            max_px = 0
            for m in matches:
                max_px = max(max_px, cell_font.measure(m.a.text.strip()))
                max_px = max(max_px, cell_font.measure(m.b.text.strip()))
            col_widths.append(max(min_w, min(max_w, max_px + padding)))

        margin_x = 40
        margin_y = 40
        h_gap = 70 
        v_gap = 10

        box_h = 40
        per_match_h = box_h * 2 + 8
        initial_matches = len(rounds[0])

        total_h = initial_matches * per_match_h + (initial_matches - 1) * v_gap + 2 * margin_y
        if total_h > height:
            scale = height / total_h
            scale = max(0.25, scale)
            box_h = int(box_h * scale)
            v_gap = max(3, int(v_gap * scale))
            per_match_h = box_h * 2 + 8

        col_x_positions = []
        x = margin_x

        # --- PRE ROUND COLUMN ---
        if self.pre_round_enabled and self.bracket.pre_rounds:
            pre_w = col_widths[0] 
            col_x_positions.append(x)
            x += pre_w + h_gap

        # --- NORMAL ROUNDS ---
        for w in col_widths:
            col_x_positions.append(x)
            x += w + h_gap

        final_centers = []
        semi_losers_centers = []

        if self.pre_round_enabled and self.bracket.pre_rounds:

            pre_matches = self.bracket.pre_rounds[0]
            col_x = col_x_positions[0]
            box_w = col_widths[0]

            title_id = self.canvas.create_text(
                col_x + box_w/2,
                margin_y - 10,
                text=self.bracket.pre_titles[0] if self.bracket.pre_titles else "Předkolo",
                font=title_font,
                fill=TITLE_COLOR,
                width=box_w + 60,
                justify="center",
                anchor="n"                
            )

            if not self.lock_edit:
                self.canvas.tag_bind(title_id, '<Button-1>',
                                     lambda e: self.edit_pre_title())

            matches_count = len(pre_matches)
            total_col_h = matches_count * (box_h * 2 + 8) + (matches_count - 1) * v_gap
            start_y = max(margin_y + title_font_size + 10,
                          (height - total_col_h) // 2)

            # Imported ROBO keys connect each pre-round match to its exact empty
            # slot in round one. Draw these links before boxes, so the line stays
            # visually behind both interactive columns.
            if self.bracket.rounds and self.robo_import_links:
                first_round = self.bracket.rounds[0]
                first_round_h = len(first_round) * (box_h * 2 + 8) + (len(first_round) - 1) * v_gap
                first_round_y = max(margin_y + title_font_size + 10, (height - first_round_h) // 2)
                first_round_x = col_x_positions[1]
                for source_index, target_info in self.robo_import_links.items():
                    if not (0 <= source_index < matches_count and 0 <= target_info['match'] < len(first_round)):
                        continue
                    source_y = start_y + source_index * ((box_h * 2 + 8) + v_gap) + box_h + 4
                    target_top = first_round_y + target_info['match'] * ((box_h * 2 + 8) + v_gap)
                    target_y = target_top + (box_h / 2 if target_info['side'] == 'a' else box_h + 8 + box_h / 2)
                    self.canvas.create_line(
                        col_x + box_w,
                        source_y,
                        first_round_x,
                        target_y,
                        width=self.line_width,
                        fill=LINE_COLOR,
                        smooth=True,
                        tags='robo_import_link',
                    )

            for m_idx, match in enumerate(pre_matches):

                top_y = start_y + m_idx * ((box_h * 2 + 8) + v_gap)

                x1 = col_x
                y1 = top_y
                x2 = x1 + box_w
                y2 = y1 + box_h * 2 + 8

                self.canvas.create_rectangle(
                    x1, y1, x2, y2,
                    fill=BOX_FILL,
                    outline=BOX_OUTLINE,
                    width=self.line_width
                )

                self.canvas.create_line(
                    x1, y1 + box_h + 4,
                    x2, y1 + box_h + 4,
                    fill=BOX_OUTLINE,
                    width=max(1, self.line_width - 1)
                )

                if not match.a.text.strip():
                    self.canvas.create_rectangle(x1, y1, x2, y1 + box_h,
                                                 fill=WINNER_FILL, outline="", width=0)

                if not match.b.text.strip():
                    self.canvas.create_rectangle(x1, y1 + box_h + 8, x2, y2,
                                                 fill=WINNER_FILL, outline="", width=0)

                self.canvas.create_text(
                    (x1 + x2)/2,
                    y1 + box_h/2,
                    text=match.a.text,
                    font=("Arial", cell_font_size)
                )

                self.canvas.create_text(
                    (x1 + x2)/2,
                    y1 + box_h + 8 + box_h/2,
                    text=match.b.text,
                    font=("Arial", cell_font_size)
                )

                # HITBOXES
                hit_a = self.canvas.create_rectangle(x1, y1, x2, y1 + box_h,
                                                     fill="", outline="")
                hit_b = self.canvas.create_rectangle(x1, y1 + box_h + 8, x2, y2,
                                                     fill="", outline="")

                if not self.lock_edit:
                    self.canvas.tag_bind(hit_a, '<Button-1>',
                                         lambda e, mm=m_idx: self.edit_pre_slot(mm, 'a'))
                    self.canvas.tag_bind(hit_b, '<Button-1>',
                                         lambda e, mm=m_idx: self.edit_pre_slot(mm, 'b'))
                    self.canvas.tag_bind(hit_a, '<Button-3>',
                                         lambda e, mm=m_idx: self.promote_pre_round(mm, 'a'))
                    self.canvas.tag_bind(hit_b, '<Button-3>',
                                         lambda e, mm=m_idx: self.promote_pre_round(mm, 'b'))

        offset = 1 if (self.pre_round_enabled and self.bracket.pre_rounds) else 0
        for r_idx, matches in enumerate(rounds):
            col_x = col_x_positions[r_idx + offset]
            box_w = col_widths[r_idx]

            title_id = self.canvas.create_text(
                col_x + box_w/2,
                margin_y - 10,
                text=self.bracket.titles[r_idx],
                font=title_font,
                fill=TITLE_COLOR,
                width=box_w + 60,
                justify="center",
                anchor="n"
            )
            self.canvas.tag_bind(title_id, '<Button-1>', lambda e, rr=r_idx: self.edit_title(rr))

            matches_count = len(matches)
            total_col_h = matches_count * (box_h * 2 + 8) + (matches_count - 1) * v_gap
            start_y = max(margin_y + title_font_size + 10,
                          (height - total_col_h) // 2)

            finalists = set()

            try:
                final_match = rounds[final_real_round + 1][0]
                fa = final_match.a.text.strip()
                fb = final_match.b.text.strip()

                if fa and fb:
                    finalists = {fa, fb}
            except:
                pass

            for m_idx, match in enumerate(matches):

                if r_idx == last_round and len(matches) == 1:
                    continue

                top_y = start_y + m_idx * ((box_h * 2 + 8) + v_gap)

                match_x1 = col_x
                match_y1 = top_y
                match_x2 = match_x1 + box_w
                match_y2 = match_y1 + box_h * 2 + 8

                a_x1, a_y1, a_x2, a_y2 = match_x1, match_y1, match_x2, match_y1 + box_h
                b_x1, b_y1, b_x2, b_y2 = match_x1, a_y2 + 8, match_x2, match_y2

                rect_match = self.canvas.create_rectangle(
                    match_x1, match_y1, match_x2, match_y2,
                    fill=BOX_FILL, outline=BOX_OUTLINE, width=self.line_width
                )

                self.canvas.create_line(
                    a_x1, a_y2 + 4,
                    a_x2, a_y2 + 4,
                    fill=BOX_OUTLINE,
                    width=max(1, self.line_width - 1)
                )

                is_winner_a = (match.a.text.strip() == self.current_winner.strip())
                is_winner_b = (match.b.text.strip() == self.current_winner.strip())

                if is_winner_a:
                    self.canvas.create_rectangle(a_x1, a_y1, a_x2, a_y2, fill=WINNER_FILL, outline="", width=0)
                if is_winner_b:
                    self.canvas.create_rectangle(b_x1, b_y1, b_x2, b_y2, fill=WINNER_FILL, outline="", width=0)

                txt_a = self.canvas.create_text((a_x1+a_x2)/2, (a_y1+a_y2)/2,
                                                text=match.a.text, font=("Arial", cell_font_size))
                txt_b = self.canvas.create_text((b_x1+b_x2)/2, (b_y1+b_y2)/2,
                                                text=match.b.text, font=("Arial", cell_font_size))

                # HITBOXES MUST LAST
                hit_a = self.canvas.create_rectangle(a_x1, a_y1, a_x2, a_y2, fill="", outline="")
                hit_b = self.canvas.create_rectangle(b_x1, b_y1, b_x2, b_y2, fill="", outline="")

                if not self.lock_edit:
                    self.canvas.tag_bind(hit_a, '<Button-1>', lambda e, rr=r_idx, mm=m_idx: self.edit_slot_dialog(rr, mm, 'a'))
                    self.canvas.tag_bind(hit_b, '<Button-1>', lambda e, rr=r_idx, mm=m_idx: self.edit_slot_dialog(rr, mm, 'b'))
                    self.canvas.tag_bind(hit_a, '<Button-3>', lambda e, rr=r_idx, mm=m_idx: self.promote(rr, mm, 'a'))
                    self.canvas.tag_bind(hit_b, '<Button-3>', lambda e, rr=r_idx, mm=m_idx: self.promote(rr, mm, 'b'))

                if r_idx + 1 < rounds_count:
                    cx = a_x2
                    cy = (a_y1 + b_y2) / 2

                    next_col_x = col_x_positions[r_idx + 1 + offset]
                    next_idx = m_idx // 2
                    nm = len(rounds[r_idx + 1])
                    total_h_next = nm * (box_h * 2 + 8) + (nm - 1) * v_gap
                    start_y_next = max(margin_y + title_font_size + 10,
                                       (height - total_h_next) // 2)
                    ny = start_y_next + next_idx * ((box_h * 2 + 8) + v_gap) + box_h

                    self.canvas.create_line(cx, cy, next_col_x, ny,
                                            width=self.line_width, fill=LINE_COLOR, smooth=True)

                if r_idx == final_real_round:
                    final_centers.append(((a_x2), (a_y1 + b_y2) / 2))

                if r_idx == last_round - 2:
                    final_match = rounds[last_round - 1][0]
                    if m_idx == 0:
                        finalist = final_match.a.text.strip()
                    else:
                        finalist = final_match.b.text.strip()
                    if match.a.text.strip() and match.a.text.strip() != finalist:
                        semi_losers_centers.append((a_x2, (a_y1 + a_y2) / 2))
                    if match.b.text.strip() and match.b.text.strip() != finalist:
                        semi_losers_centers.append((b_x2, (b_y1 + b_y2) / 2))

        # --- Winner box ---
        winner_match = rounds[last_round][0]
        winner_text = winner_match.a.text.strip() or winner_match.b.text.strip() or self.current_winner

        text_width = cell_font.measure(winner_text) if winner_text else 0
        win_w = max(text_width + 60, col_widths[last_round] + 40)
        win_h = box_h * 2

        col_x = col_x_positions[last_round + offset]
        win_x_center = col_x + col_widths[last_round] / 2

        win_x1 = win_x_center - win_w/2
        win_x2 = win_x_center + win_w/2
        win_y1 = (height // 2) - win_h//2
        win_y2 = win_y1 + win_h

        self.canvas.create_rectangle(
            win_x1, win_y1, win_x2, win_y2,
            fill=BOX_FILL, outline=BOX_OUTLINE, width=self.line_width+1
        )

        self.canvas.create_text(
            (win_x1+win_x2)/2, (win_y1+win_y2)/2,
            text=winner_text,
            font=("Arial", cell_font_size*2, "bold")
        )

        # --- HITBOX WINNER ---
        hit_winner = self.canvas.create_rectangle(
            win_x1, win_y1, win_x2, win_y2,
            fill="", outline=""
        )

        if not self.lock_edit:
            self.canvas.tag_bind(hit_winner, '<Button-1>',
                                 lambda e: self.edit_winner_dialog())

        # one line between the final and the winner = we will use the AVERAGE of both centers
        if final_centers:
            avg_x = sum(p[0] for p in final_centers) / len(final_centers)
            avg_y = sum(p[1] for p in final_centers) / len(final_centers)
            self.line_items.append((avg_x, avg_y, win_x1, (win_y1 + win_y2) / 2, self.line_width, LINE_COLOR))

        # === TABLE WITH TEAMS NAMES ===
        table_drawn = False
        table_bottom_y = 0
        table_right_x = 0
        try:
            table_data = self.build_team_lookup_from_round1()
            if table_data:
                table_x1 = win_x2 + 20
                table_x2 = width - 20

                if table_x2 - table_x1 > 200:
                    table_y = margin_y - 10
                    table_font_size = min(cell_font_size - 1, 18)
                    row_h = max(26, table_font_size + 10)

                    table_title = getattr(self, "team_table_title", TEAM_TABLE_DEFAULT_TITLE)
                    title_row_h = row_h
                    title_id = self.canvas.create_text(
                        (table_x1 + table_x2) / 2, table_y + title_row_h / 2,
                        text=table_title, font=("Arial", min(16, table_font_size), "bold"),
                    )
                    self.canvas.create_rectangle(
                        table_x1, table_y, table_x2, table_y + title_row_h,
                        fill="#dddddd", outline=BOX_OUTLINE, width=1,
                    )
                    self.canvas.tag_raise(title_id)
                    if not self.lock_edit:
                        self.canvas.tag_bind(title_id, "<Button-1>", lambda _event: self.edit_team_table_title())

                    usable_width = table_x2 - table_x1
                    column_widths = (50, usable_width * 0.46, usable_width * 0.31, usable_width * 0.23 - 50)
                    column_headers = self.get_team_table_headers()
                    header_y = table_y + title_row_h
                    self.canvas.create_rectangle(
                        table_x1, header_y, table_x2, header_y + row_h,
                        fill="#dddddd", outline=BOX_OUTLINE, width=1,
                    )
                    x = table_x1
                    for header_index, (column_width, header) in enumerate(zip(column_widths, column_headers)):
                        header_font_size = min(14, table_font_size)
                        if header_index == 3:
                            header_font_size = team_table_best_time_font_size(table_font_size, row_h)
                        header_id = self.canvas.create_text(
                            x + column_width / 2, header_y + row_h / 2,
                            text=header, font=("Arial", header_font_size, "bold"),
                            width=max(20, column_width - 8), justify="center",
                        )
                        if not self.lock_edit:
                            self.canvas.tag_bind(
                                header_id,
                                "<Button-1>",
                                lambda _event, index=header_index: self.edit_team_table_header(index),
                            )
                        x += column_width
                        if x < table_x2:
                            self.canvas.create_line(x, header_y, x, header_y + row_h, fill=BOX_OUTLINE, width=1)

                    y = header_y + row_h

                    for row_index, (tid, record) in enumerate(table_data):
                        if row_index % 2 == 0:
                            row_fill = "#ffffff"
                        else:
                            row_fill = "#f2f2f2"

                        self.canvas.create_rectangle(
                            table_x1, y,
                            table_x2, y + row_h,
                            fill=row_fill,
                            outline=BOX_OUTLINE,
                            width=1
                        )

                        x = table_x1
                        values = (str(tid), record["school"], record["participant"], self.team_best_time_display(tid))
                        for value_index, (column_width, value) in enumerate(zip(column_widths, values)):
                            value_font_size = table_font_size
                            if value_index in (1, 2):
                                value_font_size = max(10, table_font_size - 4)
                                while value_font_size > 9:
                                    value_font = tkfont.Font(family="Arial", size=value_font_size)
                                    if value_font.measure(value) <= column_width - 16:
                                        break
                                    value_font_size -= 1
                            elif value_index == 3:
                                value_font_size = team_table_best_time_font_size(table_font_size, row_h)
                            self.canvas.create_text(
                                x + (column_width / 2 if x == table_x1 else 8), y + row_h / 2,
                                text=value, font=("Arial", value_font_size),
                                anchor="center" if x == table_x1 else "w",
                                width=0 if value_index in (1, 2) else max(20, column_width - 16), justify="left",
                            )
                            x += column_width
                            if x < table_x2:
                                self.canvas.create_line(x, y, x, y + row_h, fill=BOX_OUTLINE, width=1)

                        y += row_h

                    table_drawn = True
                    table_bottom_y = y
                    table_right_x = table_x2

        except Exception as e:
            self._log("TEAM TABLE ERROR:", e)

        # === 3RD PLACE ===
        if self.third_place_enabled:
            semi_col_index = final_real_round + offset
            semi_col_x = col_x_positions[semi_col_index]
            base_x = semi_col_x

            third_offset_y = 100
            base_y = win_y2 + third_offset_y

            # small boxes A/B
            box_w = col_widths[final_real_round] if col_widths else 120
            box_h_small = box_h
            gap = 6

            # --- BIG WINNER BOX ---
            winner_text_tp = self.third_place["winner"]
            text_width_tp = cell_font.measure(winner_text_tp) if winner_text_tp else 0

            winner_w = max(text_width_tp + 60, col_widths[last_round] + 40)
            winner_h = box_h * 2

            win_x = win_x1

            # TITLE
            title_id = self.canvas.create_text(
                base_x + 60,
                base_y - 25,
                text=self.third_place_title,
                font=title_font
            )

            if not self.lock_edit:
                self.canvas.tag_bind(title_id, "<Button-1>", lambda e: self.edit_third_place_title())

            # --- LEFT MATCH ---
            a_y1 = base_y
            b_y1 = a_y1 + box_h_small + gap

            # box A
            self.canvas.create_rectangle(
                base_x, a_y1, base_x + box_w, a_y1 + box_h_small,
                fill=BOX_FILL, outline=BOX_OUTLINE, width=self.line_width
            )

            self.canvas.create_text(
                base_x + box_w/2,
                a_y1 + box_h_small/2,
                text=self.third_place["a"],
                font=("Arial", cell_font_size)
            )

            # box B
            self.canvas.create_rectangle(
                base_x, b_y1, base_x + box_w, b_y1 + box_h_small,
                fill=BOX_FILL, outline=BOX_OUTLINE, width=self.line_width
            )

            self.canvas.create_text(
                base_x + box_w/2,
                b_y1 + box_h_small/2,
                text=self.third_place["b"],
                font=("Arial", cell_font_size)
            )

            # --- WINNER BOX ---
            win_y1 = a_y1

            self.canvas.create_rectangle(
                win_x, win_y1,
                win_x + winner_w, win_y1 + winner_h,
                fill=BOX_FILL, outline=BOX_OUTLINE, width=self.line_width
            )

            self.canvas.create_text(
                win_x + winner_w/2,
                win_y1 + winner_h/2,
                text=self.third_place["winner"],
                font=("Arial", cell_font_size*2, "bold")
            )

            # highlight clear fields
            if not self.third_place["a"].strip():
                self.canvas.create_rectangle(
                    base_x, a_y1, base_x + box_w, a_y1 + box_h_small,
                    fill=WINNER_FILL, outline="", width=0
                )

            if not self.third_place["b"].strip():
                self.canvas.create_rectangle(
                    base_x, b_y1, base_x + box_w, b_y1 + box_h_small,
                    fill=WINNER_FILL, outline="", width=0
                )

            # --- LINE ---
            self.canvas.create_line(
                base_x + box_w,
                a_y1 + box_h_small,
                win_x,
                win_y1 + winner_h/2,
                fill=THIRD_PLACE_LINE_COLOR,
                width=self.line_width
            )

            # --- LINES from semifinal to 3. place ---
            if len(semi_losers_centers) >= 2:

                p1 = semi_losers_centers[0]
                p2 = semi_losers_centers[1]

                target_x = base_x

                self.canvas.create_line(
                    p1[0], p1[1],
                    target_x,
                    a_y1 + box_h_small / 2,
                    fill=THIRD_PLACE_LINE_COLOR,
                    width=self.line_width,
                    smooth=True
                )

                self.canvas.create_line(
                    p2[0], p2[1],
                    target_x,
                    b_y1 + box_h_small / 2,
                    fill=THIRD_PLACE_LINE_COLOR,
                    width=self.line_width,
                    smooth=True
                )

            # --- HITBOXES ---
            if not self.lock_edit:

                def edit_tp(field):
                    dlg = tk.Toplevel(self.root)
                    self.set_playoff_icon(dlg)
                    dlg.title(self.t('bracket.third_place'))

                    ent = tk.Entry(dlg, width=30)
                    ent.pack(padx=10, pady=10)
                    ent.insert(0, self.third_place[field])
                    ent.focus()

                    def ok():
                        self.third_place[field] = ent.get()
                        dlg.destroy()
                        self.redraw()

                    tk.Button(dlg, text=self.t('common.ok'), command=ok).pack(pady=5)
                    dlg.bind("<Return>", lambda e: ok())

                self.canvas.create_rectangle(
                    base_x, a_y1, base_x+box_w, a_y1+box_h_small,
                    fill="", outline="", tags="tp_a"
                )
                self.canvas.tag_bind("tp_a", "<Button-1>", lambda e: edit_tp("a"))

                self.canvas.create_rectangle(
                    base_x, b_y1, base_x+box_w, b_y1+box_h_small,
                    fill="", outline="", tags="tp_b"
                )
                self.canvas.tag_bind("tp_b", "<Button-1>", lambda e: edit_tp("b"))

                self.canvas.create_rectangle(
                    win_x, win_y1, win_x+winner_w, win_y1+winner_h,
                    fill="", outline="", tags="tp_w"
                )
                self.canvas.tag_bind("tp_w", "<Button-1>", lambda e: edit_tp("winner"))

                self.canvas.tag_bind("tp_a", "<Button-3>", lambda e: self.promote_third_place("a"))
                self.canvas.tag_bind("tp_b", "<Button-3>", lambda e: self.promote_third_place("b"))         

        # --- TIMER OVERLAY ---
        try:
            if self.enable_timer:

                self.timer_label.update_idletasks()
                timer_w = self.timer_label.winfo_width()
                timer_h = self.timer_label.winfo_height()

                if table_drawn:
                    left = win_x2 + 20
                    right = table_x1 - 20
                    tx = (left + right) / 2 - 240  # LEFT
                else:
                    tx = win_x2 + 120

                ty = margin_y + 120                # DOWN

                self.timer_window = self.canvas.create_window(
                    tx,
                    ty,
                    window=self.timer_label,
                    anchor='center'
                )

                self.canvas.itemconfigure(self.timer_window, state='normal')

            else:
                if self.timer_window:
                    self.canvas.itemconfigure(self.timer_window, state='hidden')

        except Exception as e:
            self._log("TIMER ERROR:", e)

    # --- laps mode ---
    def _ensure_laps_team_state(self, team_id):
        key = str(int(team_id))
        state = self.laps_teams.get(key)
        if not isinstance(state, dict):
            state = {"records": [], "next_ride": 1}
            self.laps_teams[key] = state
        state.setdefault("records", [])
        state.setdefault("next_ride", 1)
        return state

    def _store_active_laps_pair(self):
        if not hasattr(self, "laps_teams"):
            return
        team_a = int(getattr(self, "laps_active_team_a", 1))
        state_a = self._ensure_laps_team_state(team_a)
        state_b = self._ensure_laps_team_state(team_a + 1)
        state_a["records"] = self.laps_a
        state_a["next_ride"] = max(1, int(self.lap_id_a))
        state_b["records"] = self.laps_b
        state_b["next_ride"] = max(1, int(self.lap_id_b))

    def _load_laps_team_pair(self, team_a, store_current=True, redraw=True):
        if store_current and hasattr(self, "laps_a"):
            self._store_active_laps_pair()
        maximum = normalize_laps_max_teams(
            getattr(self, "laps_max_teams", DEFAULT_LAPS_MAX_TEAMS)
        )
        try:
            team_a = int(team_a)
        except (TypeError, ValueError):
            team_a = 1
        team_a = max(1, min(maximum - 1, team_a))
        if team_a % 2 == 0:
            team_a -= 1
        self.laps_active_team_a = team_a
        state_a = self._ensure_laps_team_state(team_a)
        state_b = self._ensure_laps_team_state(team_a + 1)
        self.laps_a = state_a["records"]
        self.laps_b = state_b["records"]
        self.lap_id_a = max(1, int(state_a.get("next_ride", 1)))
        self.lap_id_b = max(1, int(state_b.get("next_ride", 1)))
        for content in ("team_a", "team_b", "team_a_fixed", "team_b_fixed"):
            self.refresh_panels_for_content(content)
        if redraw:
            self.redraw()

    def _restore_laps_history(self, history, maximum, active_team_a):
        normalized = normalize_laps_team_history(history)
        highest_saved_team = max(
            (int(team_id) for team_id, state in normalized.items() if state["records"]),
            default=0,
        )
        maximum = normalize_laps_max_teams(maximum)
        if highest_saved_team > maximum:
            maximum = highest_saved_team + (highest_saved_team % 2)
        self.laps_max_teams = maximum
        self.laps_teams = normalized
        self._load_laps_team_pair(active_team_a, store_current=False, redraw=False)

    def change_laps_team_pair(self, step):
        self.play_sound("click")
        target = self.laps_active_team_a + (2 if step > 0 else -2)
        target = max(1, min(self.laps_max_teams - 1, target))
        if target == self.laps_active_team_a:
            return False
        self._load_laps_team_pair(target)
        return True

    def ask_laps_max_teams(self):
        dlg = tk.Toplevel(self.root)
        self.set_playoff_icon(dlg)
        dlg.title(self.t('laps.max_teams_title'))
        dlg.transient(self.root)
        dlg.grab_set()

        tk.Label(dlg, text=self.t('laps.max_teams_label')).pack(padx=12, pady=(12, 6))
        entry = tk.Entry(dlg, width=12)
        entry.insert(0, str(self.laps_max_teams))
        entry.pack(padx=12, pady=4)
        entry.focus_set()

        def save_maximum():
            raw_value = entry.get().strip()
            if not raw_value.isdigit() or int(raw_value) < 2 or int(raw_value) % 2:
                messagebox.showerror(
                    self.t('common.error'),
                    self.t('laps.max_teams_invalid'),
                    parent=dlg,
                )
                return
            maximum = int(raw_value)
            highest_team_with_results = max(
                (
                    int(team_id)
                    for team_id, state in self.laps_teams.items()
                    if state.get("records")
                ),
                default=0,
            )
            if maximum < highest_team_with_results:
                messagebox.showerror(
                    self.t('common.error'),
                    self.t('laps.max_teams_results_exist', team_id=highest_team_with_results),
                    parent=dlg,
                )
                return
            self.laps_max_teams = maximum
            target = min(self.laps_active_team_a, maximum - 1)
            self._load_laps_team_pair(target)
            self.persist_user_settings(laps_max_teams=maximum)
            dlg.destroy()

        tk.Button(dlg, text=self.t('common.save'), command=save_maximum).pack(pady=(6, 12))
        dlg.bind("<Return>", lambda _event: save_maximum())
        dlg.bind("<Escape>", lambda _event: dlg.destroy())

    def clear_all_laps_history(self, confirm=True, redraw=True):
        if confirm and not messagebox.askyesno(
            self.t('common.confirmation'),
            self.t('laps.clear_all_history_confirmation'),
        ):
            return False
        self.laps_teams = {}
        self.laps_active_team_a = 1
        self._load_laps_team_pair(1, store_current=False, redraw=False)
        if redraw:
            self.redraw()
        return True

    def draw_laps(self):
        self.canvas.delete("all")
        self.timer_window = None
        self.canvas.update_idletasks()

        w = max(900, self.canvas.winfo_width())
        h = max(600, self.canvas.winfo_height())
        mid = w // 2

        if self.font_scale == "small":
            title_font = ("Arial", 14, "bold")
            header_font = ("Arial", 9, "bold")
            row_font = ("Consolas", 8)
            row_height = 18

        elif self.font_scale == "large":
            title_font = ("Arial", 28, "bold")
            header_font = ("Arial", 20, "bold")
            row_font = ("Consolas", 19)
            row_height = 34

        else:
            title_font = ("Arial", 19, "bold")
            header_font = ("Arial", 13, "bold")
            row_font = ("Consolas", 12)
            row_height = 24

        # --------------------------------------------------
        # TABLE GEOMETRY
        # --------------------------------------------------

        left_x1 = 10
        left_x2 = mid - 10

        right_x1 = mid + 10
        right_x2 = w - 10

        info_font_size = {"small": 8, "medium": 11, "large": 14}.get(self.font_scale, 11)
        info_line_height = info_font_size + 5
        info_top_y = 56
        info_first_y = info_top_y + info_line_height / 2
        top_y = info_top_y + 2 * info_line_height + 6

        if self.projector_mode:
            bottom_y = h - 10
        else:
            bottom_y = h - 80

        header_h = 34
        validity_column_width = 120
        validity_margin = 8

        # outer borders
        self.canvas.create_rectangle(
            left_x1,
            top_y,
            left_x2,
            bottom_y,
            outline="#0b6bd6",
            width=self.line_width
        )

        self.canvas.create_rectangle(
            right_x1,
            top_y,
            right_x2,
            bottom_y,
            outline="#0b6bd6",
            width=self.line_width
        )

        # --------------------------------------------------
        # TITLES and buttons
        # --------------------------------------------------

        self.canvas.create_text(
            mid // 2,
            25,
            text="A",
            font=title_font
        )

        self.canvas.create_text(
            mid + mid // 2,
            25,
            text="B",
            font=title_font
        )

        for x1, x2, text, tag, button_font in (
            (10, 78, "Team", "laps_team_settings", ("Arial", 9, "bold")),
            (84, 118, "+", "laps_team_next", ("Arial", 15, "bold")),
            (124, 158, "−", "laps_team_previous", ("Arial", 15, "bold")),
        ):
            self.canvas.create_rectangle(
                x1, 10, x2, 40,
                fill="#0b6bd6",
                outline="black",
                tags=tag,
            )
            self.canvas.create_text(
                (x1 + x2) / 2, 25,
                text=text,
                fill="white",
                font=button_font,
                tags=tag,
            )
        self.canvas.create_text(
            168,
            25,
            anchor="w",
            text=f"{self.laps_active_team_a}-{self.laps_active_team_a + 1}",
            fill="#0b6bd6",
            font=("Arial", 12, "bold"),
            tags="laps_team_pair_label",
        )
        self.canvas.tag_bind("laps_team_settings", "<Button-1>", lambda _event: self.ask_laps_max_teams())
        self.canvas.tag_bind("laps_team_next", "<Button-1>", lambda _event: self.change_laps_team_pair(1))
        self.canvas.tag_bind("laps_team_previous", "<Button-1>", lambda _event: self.change_laps_team_pair(-1))

        for team_id, center_x, table_width in (
            (self.laps_active_team_a, (left_x1 + left_x2) / 2, left_x2 - left_x1),
            (self.laps_active_team_a + 1, (right_x1 + right_x2) / 2, right_x2 - right_x1),
        ):
            record = self.team_record_by_id(team_id)
            if not record:
                continue
            team_info = (
                (f"Škola: {record['school']}" if record["school"] else "", "normal"),
                (f"Soutěžící: {record['participant']}" if record["participant"] else "", "normal"),
            )
            for line_index, (text, weight) in enumerate(team_info):
                if text:
                    self.canvas.create_text(
                        center_x,
                        info_first_y + line_index * info_line_height,
                        text=text,
                        font=("Arial", info_font_size, weight),
                        width=max(20, table_width - 24),
                        justify="center",
                        tags=f"laps_team_info_{team_id}",
                    )

        # button DEL A
        self.canvas.create_rectangle(
            mid // 2 + 25, 10,
            mid // 2 + 95, 40,
            fill="#d62828",
            outline="black",
            tags="clear_a"
        )

        self.canvas.create_text(
            mid // 2 + 60,
            25,
            text="SMAZAT",
            fill="white",
            font=("Arial", 9, "bold"),
            tags="clear_a"
        )

        self.canvas.tag_bind(
            "clear_a",
            "<Button-1>",
            lambda e: self.clear_laps_a()
        )

        # button DEL A+B
        clear_all_x1 = mid - 55
        clear_all_x2 = mid + 55
        self.canvas.create_rectangle(
            clear_all_x1, 10,
            clear_all_x2, 40,
            fill="#d62828",
            outline="black",
            tags="clear_all_laps"
        )

        self.canvas.create_text(
            mid,
            25,
            text="SMAZAT A+B",
            fill="white",
            font=("Arial", 9, "bold"),
            tags="clear_all_laps"
        )

        self.canvas.tag_bind(
            "clear_all_laps",
            "<Button-1>",
            lambda e: self.clear_laps_all()
        )

        # button DEL B
        self.canvas.create_rectangle(
            mid + mid // 2 + 25, 10,
            mid + mid // 2 + 95, 40,
            fill="#d62828",
            outline="black",
            tags="clear_b"
        )

        self.canvas.create_text(
            mid + mid // 2 + 60,
            25,
            text="SMAZAT",
            fill="white",
            font=("Arial", 9, "bold"),
            tags="clear_b"
        )

        self.canvas.tag_bind(
            "clear_b",
            "<Button-1>",
            lambda e: self.clear_laps_b()
        )        

        # --------------------------------------------------
        # BLUE HEADERS
        # --------------------------------------------------

        self.canvas.create_rectangle(
            left_x1,
            top_y,
            left_x2,
            top_y + header_h + 5,
            fill="#0b6bd6",
            outline="#0b6bd6"
        )

        self.canvas.create_rectangle(
            right_x1,
            top_y,
            right_x2,
            top_y + header_h + 5,
            fill="#0b6bd6",
            outline="#0b6bd6"
        )

        headers = normalize_laps_headers(getattr(self, "laps_headers", None))
        header_metrics = tkfont.Font(root=self.root, font=header_font)
        row_metrics = tkfont.Font(root=self.root, font=row_font)

        def column_points(x1, x2):
            start = x1 + 8
            end = max(start + 4, x2 - validity_margin - validity_column_width)
            width = end - start
            return [start, start + width * .10, start + width * .26,
                    start + width * .63, end, x2 - validity_margin]

        def fit_cell(label, width, metrics):
            label = str(label)
            if metrics.measure(label) <= width - 4:
                return label
            while label and metrics.measure(label + "…") > width - 4:
                label = label[:-1]
            return label + "…" if label else ""

        # Keep default labels readable in narrow columns at every font scale.
        smallest = min(column_points(left_x1, left_x2)[1] - column_points(left_x1, left_x2)[0],
                       column_points(left_x1, left_x2)[2] - column_points(left_x1, left_x2)[1])
        while header_metrics.cget("size") > 7 and max(header_metrics.measure("ID"), header_metrics.measure("Jízda")) > smallest - 6:
            header_metrics.configure(size=header_metrics.cget("size") - 1)
        header_font = ("Arial", header_metrics.cget("size"), "bold")
        for lane, x1, x2 in (("a", left_x1, left_x2), ("b", right_x1, right_x2)):
            points = column_points(x1, x2)
            for index, label in enumerate(headers[lane]):
                left, right = points[index], points[index + 1]
                tag = f"laps_header_{lane}_{index}"
                self.canvas.create_rectangle(left, top_y, right, top_y + header_h + 5,
                                             fill="#0b6bd6", outline="", tags=tag)
                self.canvas.create_text((left + right) / 2, top_y + 5 + header_h / 2,
                                        text=fit_cell(label, right - left, header_metrics), fill="white", font=header_font, tags=tag)
                self.canvas.tag_bind(tag, "<Button-1>", lambda _event, side=lane, column=index:
                                     self.edit_laps_header(side, column))

        def draw_record(record, x1, x2, y):
            points = column_points(x1, x2)
            values = (record['id'], record.get('ride', 1), record['date'],
                      f"{record['time']} ({int(record.get('ms', 0))}ms)")
            for index, value in enumerate(values):
                left, right = points[index], points[index + 1]
                size = row_font[1]
                metrics = tkfont.Font(root=self.root, font=row_font)
                while size > 6 and metrics.measure(str(value)) > right - left - 4:
                    size -= 1
                    metrics.configure(size=size)
                self.canvas.create_text((left + right) / 2, y, text=fit_cell(value, right - left, metrics),
                                        font=(row_font[0], size), fill="black")

        # --------------------------------------------------
        # DYNAMIC ROW COUNT
        # --------------------------------------------------
        first_row_y = top_y + header_h + row_height // 2 + 4
        visible_rows = max(1, int((bottom_y - first_row_y) / row_height) - 1)

        # --------------------------------------------------
        # LEFT TABLE
        # --------------------------------------------------
        best_a = best_valid_lap_ms(self.laps_a)

        y = first_row_y
        for idx, rec in enumerate(self.laps_a[:visible_rows]):
            row_top = y - row_height // 2
            row_bottom = row_top + row_height
            ms = int(rec.get("ms", 0))
            invalid = bool(rec.get("invalid", False))
            too_short = ms < 10000
            best = (best_a is not None and ms == best_a)
            
            if invalid:
                bg = "#d9d9d9"
            elif too_short:
                bg = "#ffb3b3"      # red
            elif best:
                bg = "#b8ffb8"      # grn
            elif idx % 2:
                bg = "#f2f7ff"
            else:
                bg = None

            self.canvas.create_rectangle(
                left_x1 + 1,
                row_top,
                left_x2 - 1,
                row_bottom,
                fill=bg,
                outline=""
            )

            draw_record(rec, left_x1, left_x2, y)

            ride_id = rec.get("ride", 1)
            action_tag = f"lap_validity_a_{rec['id']}_{ride_id}"
            action_x1 = left_x2 - validity_margin - validity_column_width
            self.canvas.create_rectangle(
                action_x1, row_top + 3, left_x2 - validity_margin, row_bottom - 3,
                fill="#777777" if invalid else "#d62828",
                outline="black", tags=action_tag,
            )
            self.canvas.create_text(
                (action_x1 + left_x2 - validity_margin) / 2, y,
                text="OBNOVIT" if invalid else "ZNEPLATNIT",
                fill="white", font=("Arial", max(7, row_font[1] - 8), "bold"), tags=action_tag,
            )
            self.canvas.tag_bind(
                action_tag, "<Button-1>",
                lambda _event, selected_ride=ride_id: self.toggle_lap_validity("a", selected_ride),
            )
            if invalid:
                self.canvas.create_line(left_x1 + 3, y, action_x1 - 4, y, fill="#555555", width=2)

            # separator line
            self.canvas.create_line(
                left_x1,
                row_bottom,
                left_x2,
                row_bottom,
                fill="#d8d8d8"
            )

            y += row_height

        # --------------------------------------------------
        # RIGHT TABLE
        # --------------------------------------------------
        best_b = best_valid_lap_ms(self.laps_b)

        y = first_row_y
        for idx, rec in enumerate(self.laps_b[:visible_rows]):
            row_top = y - row_height // 2
            row_bottom = row_top + row_height
            ms = int(rec.get("ms", 0))
            invalid = bool(rec.get("invalid", False))
            too_short = ms < 10000
            best = (best_b is not None and ms == best_b)

            if invalid:
                bg = "#d9d9d9"
            elif too_short:
                bg = "#ffb3b3"      # red
            elif best:
                bg = "#b8ffb8"      # grn
            elif idx % 2:
                bg = "#f2f7ff"
            else:
                bg = None

            self.canvas.create_rectangle(
                right_x1 + 1,
                row_top,
                right_x2 - 1,
                row_bottom,
                fill=bg,
                outline=""
            )

            draw_record(rec, right_x1, right_x2, y)

            ride_id = rec.get("ride", 1)
            action_tag = f"lap_validity_b_{rec['id']}_{ride_id}"
            action_x1 = right_x2 - validity_margin - validity_column_width
            self.canvas.create_rectangle(
                action_x1, row_top + 3, right_x2 - validity_margin, row_bottom - 3,
                fill="#777777" if invalid else "#d62828",
                outline="black", tags=action_tag,
            )
            self.canvas.create_text(
                (action_x1 + right_x2 - validity_margin) / 2, y,
                text="OBNOVIT" if invalid else "ZNEPLATNIT",
                fill="white", font=("Arial", max(7, row_font[1] - 8), "bold"), tags=action_tag,
            )
            self.canvas.tag_bind(
                action_tag, "<Button-1>",
                lambda _event, selected_ride=ride_id: self.toggle_lap_validity("b", selected_ride),
            )
            if invalid:
                self.canvas.create_line(right_x1 + 3, y, action_x1 - 4, y, fill="#555555", width=2)

            # separator line
            self.canvas.create_line(
                right_x1,
                row_bottom,
                right_x2,
                row_bottom,
                fill="#d8d8d8"
            )

            y += row_height

        # Repeating LAPS countdown is drawn last so it stays above both fields.
        if self.enable_timer:
            self.timer_label.update_idletasks()
            timer_h = max(1, self.timer_label.winfo_reqheight())
            timer_x, timer_y = laps_countdown_position(w, h, timer_h)
            self.timer_window = self.canvas.create_window(
                timer_x,
                timer_y,
                window=self.timer_label,
                anchor='center'
            )
            self.canvas.itemconfigure(self.timer_window, state='normal')

    def toggle_lap_validity(self, lane, ride_id):
        records = self.laps_a if lane == "a" else self.laps_b
        for record in records:
            if record.get("ride", record.get("id")) == ride_id:
                record["invalid"] = not bool(record.get("invalid", False))
                self.redraw()
                return True
        return False

    def clear_laps_a(self):
        if messagebox.askyesno(self.t('common.confirmation'), self.t('laps.clear_a_confirmation')):
            self.laps_a.clear()
            self.lap_id_a = 1
            self.redraw()

    def clear_laps_b(self):
        if messagebox.askyesno(self.t('common.confirmation'), self.t('laps.clear_b_confirmation')):
            self.laps_b.clear()
            self.lap_id_b = 1
            self.redraw()

    def clear_laps_all(self):
        if messagebox.askyesno(self.t('common.confirmation'), self.t('laps.clear_both_confirmation')):
            self.laps_a.clear()
            self.laps_b.clear()
            self.lap_id_a = 1
            self.lap_id_b = 1
            self.redraw()

    # --- PDF export ---
    def export_pdf(self):
        if not self.bracket:
            messagebox.showerror(self.t('common.error'), self.t('pdf.bracket_required'))
            return

        # --- Font ---
        try:
            pdfmetrics.registerFont(TTFont("DejaVu", os.path.join(BASE_PATH, "DejaVuSans.ttf")))
        except Exception:
            messagebox.showerror(
                self.t('common.error'),
                self.t('pdf.font_missing_message')
            )
            return

        fname = filedialog.asksaveasfilename(defaultextension=".pdf",
                                             filetypes=[(self.t('pdf.file_type'), "*.pdf")])
        if not fname:
            return

        # --- Geometry as redraw() ---
        base_rounds = self.bracket.rounds
        base_titles = self.bracket.titles

        if self.pre_round_enabled and self.bracket.pre_rounds:
            rounds = self.bracket.pre_rounds + base_rounds
            titles_list = (
                self.bracket.pre_titles if self.bracket.pre_titles else ["Předkolo"]
            ) + base_titles
            offset = 1
        else:
            rounds = base_rounds
            titles_list = base_titles
            offset = 0

        rounds_count = len(rounds)
        last_round = rounds_count - 1
        final_real_round = last_round - 1

        # canvas size
        canvas_w = self.root.winfo_screenwidth() if self.projector_mode else max(800, self.canvas.winfo_width())
        canvas_h = self.root.winfo_screenheight() if self.projector_mode else max(600, self.canvas.winfo_height())

        # font size
        if self.font_scale == 'large':
            cell_font_size = 28
        elif self.font_scale == 'small':
            cell_font_size = 10
        else:
            cell_font_size = 14

        cell_font = tkfont.Font(family="Arial", size=cell_font_size)

        title_font_size = (
            33 if self.projector_mode or self.font_scale == 'large'
            else 20 if self.font_scale == 'medium'
            else 12
        )

        # --- column widths ---
        col_widths = []
        padding = 20
        min_w = 60
        max_w = 220

        for r_idx, matches in enumerate(rounds):
            if r_idx == last_round:
                winner_match = rounds[last_round][0]
                winner_text = winner_match.a.text.strip() or winner_match.b.text.strip() or self.current_winner
                text_px = cell_font.measure(winner_text)
                col_widths.append(max(min_w, min(max_w, text_px + padding)))
                continue

            max_px = 0
            for m in matches:
                max_px = max(max_px, cell_font.measure(m.a.text.strip()))
                max_px = max(max_px, cell_font.measure(m.b.text.strip()))
            col_widths.append(max(min_w, min(max_w, max_px + padding)))

        # --- indents and spaces ---
        margin_x = 40
        margin_y = 40
        h_gap = 130 # 180
        v_gap = 10

        # --- wheel height ---
        box_h = 40
        per_match_h = box_h * 2 + 8
        initial_matches = len(rounds[0])

        total_h = initial_matches * per_match_h + (initial_matches - 1) * v_gap + 2 * margin_y
        if total_h > canvas_h:
            scale_local = canvas_h / total_h
            scale_local = max(0.25, scale_local)
            box_h = int(box_h * scale_local)
            v_gap = max(3, int(v_gap * scale_local))
            per_match_h = box_h * 2 + 8

        # --- X column positions ---
        col_x_positions = []
        x = margin_x
        for w in col_widths:
            col_x_positions.append(x)
            x += w + h_gap

        # --- Geometry for PDF ---
        rects = []
        lines = []
        titles = []
        semi_losers_centers = []        

        # We will save the ONLY point of the final
        final_center_x = None
        final_center_y = None

        # --- Wheel scanning ---
        for r_idx, matches in enumerate(rounds):
            col_x = col_x_positions[r_idx]
            box_w = col_widths[r_idx]

            # titles
            titles.append((col_x + box_w / 2, margin_y - 10,
                           titles_list[r_idx], title_font_size))

            matches_count = len(matches)
            total_col_h = matches_count * (box_h * 2 + 8) + (matches_count - 1) * v_gap
            start_y = max(margin_y + title_font_size + 10,
                          (canvas_h - total_col_h) // 2)

            for m_idx, match in enumerate(matches):

                # skip the WINNERS round (to be drawn later)
                if r_idx == last_round and len(matches) == 1:
                    continue

                top_y = start_y + m_idx * ((box_h * 2 + 8) + v_gap)

                # A box
                a_x1 = col_x
                a_y1 = top_y
                a_x2 = a_x1 + box_w
                a_y2 = a_y1 + box_h

                # B box
                b_x1 = col_x
                b_y1 = a_y2 + 8
                b_x2 = b_x1 + box_w
                b_y2 = b_y1 + box_h

                # winner/highlight
                is_winner_a = (match.a.text.strip() == self.current_winner.strip())
                is_winner_b = (match.b.text.strip() == self.current_winner.strip())

                fill_a = WINNER_FILL if is_winner_a else BOX_FILL
                fill_b = WINNER_FILL if is_winner_b else BOX_FILL
                outline_a = WINNER_OUTLINE if is_winner_a else BOX_OUTLINE
                outline_b = WINNER_OUTLINE if is_winner_b else BOX_OUTLINE

                rects.append((a_x1, a_y1, a_x2, a_y2,
                              self.line_width, fill_a, outline_a,
                              match.a.text, cell_font_size, False))
                rects.append((b_x1, b_y1, b_x2, b_y2,
                              self.line_width, fill_b, outline_b,
                              match.b.text, cell_font_size, False))

                # ROBO imports have an explicit mapping from each pre-round
                # match to one empty slot in round one. It must stay visible in
                # the PDF just like it is on the interactive bracket canvas.
                if r_idx == 0 and offset == 1 and m_idx in self.robo_import_links:
                    target_info = self.robo_import_links[m_idx]
                    first_round = rounds[1]
                    target_match_index = target_info['match']
                    if 0 <= target_match_index < len(first_round):
                        first_matches = len(first_round)
                        first_total_h = first_matches * (box_h * 2 + 8) + (first_matches - 1) * v_gap
                        first_start_y = max(
                            margin_y + title_font_size + 10,
                            (canvas_h - first_total_h) // 2,
                        )
                        target_top_y = first_start_y + target_match_index * ((box_h * 2 + 8) + v_gap)
                        target_y = target_top_y + (
                            box_h / 2 if target_info['side'] == 'a'
                            else box_h + 8 + box_h / 2
                        )
                        lines.append((
                            a_x2,
                            (a_y1 + b_y2) / 2,
                            col_x_positions[1],
                            target_y,
                            self.line_width,
                            LINE_COLOR,
                        ))

                # connection to the next round
                if (r_idx + 1 < rounds_count) and (r_idx != final_real_round) and (r_idx >= offset):                   
                    cx = a_x2
                    cy = (a_y1 + b_y2) / 2

                    next_col_x = col_x_positions[r_idx + 1]
                    next_idx = m_idx // 2
                    nm = len(rounds[r_idx + 1])
                    total_h_next = nm * (box_h * 2 + 8) + (nm - 1) * v_gap
                    start_y_next = max(margin_y + title_font_size + 10,
                                       (canvas_h - total_h_next) // 2)
                    ny = start_y_next + next_idx * ((box_h * 2 + 8) + v_gap) + box_h

                    lines.append((cx, cy, next_col_x, ny,
                                  self.line_width, LINE_COLOR))

                # --- THE ONLY center of the finals ---
                if r_idx == final_real_round and final_center_x is None:
                    final_center_x = a_x2
                    final_center_y = (a_y1 + b_y2) / 2

                if r_idx == last_round - 2:
                    final_match = rounds[last_round - 1][0]

                    if m_idx == 0:
                        finalist = final_match.a.text.strip()
                    else:
                        finalist = final_match.b.text.strip()

                    # A slot
                    if match.a.text.strip() and match.a.text.strip() != finalist:
                        semi_losers_centers.append((
                            a_x2,
                            (a_y1 + a_y2) / 2
                        ))

                    # B slot
                    if match.b.text.strip() and match.b.text.strip() != finalist:
                        semi_losers_centers.append((
                            b_x2,
                            (b_y1 + b_y2) / 2
                        ))

        # --- Drawing of the winner ---
        winner_match = rounds[last_round][0]
        winner_text = (winner_match.a.text.strip()
                       or winner_match.b.text.strip()
                       or self.current_winner)

        text_width = cell_font.measure(winner_text)
        win_w = max(text_width + 60, col_widths[last_round] + 40)
        win_h = box_h * 2

        col_x = col_x_positions[last_round]
        win_x_center = col_x + col_widths[last_round] / 2

        win_x1 = win_x_center - win_w / 2
        win_x2 = win_x_center + win_w / 2
        win_y1 = (canvas_h // 2) - win_h // 2
        win_y2 = win_y1 + win_h

        rects.append((win_x1, win_y1, win_x2, win_y2,
                      self.line_width + 1, BOX_FILL, BOX_OUTLINE,
                      winner_text, cell_font_size * 2, True))

        # --- ONE line from the final → winner ---
        if final_center_x is not None:
            lines.append((final_center_x, final_center_y,
                          win_x1, (win_y1 + win_y2) / 2,
                          self.line_width, LINE_COLOR))

        # 3. place winner
        if self.third_place_enabled:

            semi_col_index = final_real_round
            base_x = col_x_positions[semi_col_index]

            third_offset_y = 100
            base_y = win_y2 + third_offset_y

            box_w = col_widths[final_real_round]
            box_h_small = box_h
            gap = 6

            a_y1 = base_y
            b_y1 = a_y1 + box_h_small + gap

            rects.append((base_x, a_y1, base_x + box_w, a_y1 + box_h_small,
                          self.line_width, BOX_FILL, BOX_OUTLINE,
                          self.third_place["a"], cell_font_size, False))

            rects.append((base_x, b_y1, base_x + box_w, b_y1 + box_h_small,
                          self.line_width, BOX_FILL, BOX_OUTLINE,
                          self.third_place["b"], cell_font_size, False))

            winner_tp = self.third_place["winner"]
            text_width_tp = cell_font.measure(winner_tp) if winner_tp else 0

            winner_w = max(text_width_tp + 60, col_widths[last_round] + 40)
            winner_h = box_h * 2

            win3_x = win_x1
            win3_y = a_y1

            rects.append((win3_x, win3_y, win3_x + winner_w, win3_y + winner_h,
                          self.line_width, BOX_FILL, BOX_OUTLINE,
                          winner_tp, cell_font_size * 2, True))

            lines.append((
                base_x + box_w,
                a_y1 + box_h_small,
                win3_x,
                win3_y + winner_h / 2,
                self.line_width,
                THIRD_PLACE_LINE_COLOR
            ))

            if len(semi_losers_centers) >= 2:
                p1 = semi_losers_centers[0]
                p2 = semi_losers_centers[1]

                lines.append((
                    p1[0], p1[1],
                    base_x,
                    a_y1 + box_h_small / 2,
                    self.line_width,
                    THIRD_PLACE_LINE_COLOR
                ))

                lines.append((
                    p2[0], p2[1],
                    base_x,
                    b_y1 + box_h_small / 2,
                    self.line_width,
                    THIRD_PLACE_LINE_COLOR
                ))            

        # --- Bounding box calculation ---
        minx, miny = float('inf'), float('inf')
        maxx, maxy = float('-inf'), float('-inf')

        for x1, y1, x2, y2, *_ in rects:
            minx = min(minx, x1)
            miny = min(miny, y1)
            maxx = max(maxx, x2)
            maxy = max(maxy, y2)

        for x1, y1, x2, y2, *_ in lines:
            minx = min(minx, x1, x2)
            miny = min(miny, y1, y2)
            maxx = max(maxx, x1, x2)
            maxy = max(maxy, y1, y2)

        for tx, ty, *_ in titles:
            minx = min(minx, tx)
            miny = min(miny, ty)
            maxx = max(maxx, tx)
            maxy = max(maxy, ty)

        # --- Reserve for printing ---
        maxy += 60

        content_w = maxx - minx
        content_h = maxy - miny

        # --- PDF page ---
        page_w, page_h = landscape(A4)
        margin_pdf = 20

        scale_x = (page_w - 2 * margin_pdf) / content_w
        scale_y = (page_h - 2 * margin_pdf) / content_h
        scale = min(scale_x, scale_y)

        draw_w = content_w * scale
        draw_h = content_h * scale

        off_x = (page_w - draw_w) / 2 - minx * scale
        off_y = (page_h - draw_h) / 2 - miny * scale

        def TX(x): return off_x + x * scale
        def TY(y): return off_y + (content_h * scale) - (y - miny) * scale

        # --- PDF ---
        pdf = rl_canvas.Canvas(fname, pagesize=(page_w, page_h))

        # --- RECTANGLES & TEXT ---
        for x1, y1, x2, y2, lw, fill, outline, text, fsize, bold in rects:
            rw = (x2 - x1) * scale
            rh = (y2 - y1) * scale
            rx = TX(x1)
            ry_top = TY(y1)
            ry = ry_top - rh

            pdf.setStrokeColor(HexColor(outline))
            pdf.setFillColor(HexColor(fill))
            pdf.setLineWidth(max(0.5, lw * scale))
            pdf.rect(rx, ry, rw, rh, stroke=1, fill=1)

            # text
            font_pt = max(6, int(fsize * scale))
            baseline_shift = font_pt * 0.35

            txt_cx = rx + rw / 2
            txt_cy = ry + rh / 2

            pdf.setFont("DejaVu", font_pt)
            pdf.setFillColor(black)

            pdf.drawCentredString(txt_cx, txt_cy - baseline_shift, text)

        # --- TITLES ---
        for tx, ty, ttext, tsize in titles:
            font_pt = max(7, int(tsize * scale))
            baseline_shift = font_pt * 0.35
            px = TX(tx)
            py_top = TY(ty)
            py = py_top - baseline_shift

            pdf.setFont("DejaVu", font_pt)
            pdf.setFillColor(black)
            pdf.drawCentredString(px, py, ttext)

        # --- LINES ---
        for x1, y1, x2, y2, lw, color in lines:
            pdf.setStrokeColor(HexColor(color))
            pdf.setLineWidth(max(0.5, lw * scale))
            pdf.line(TX(x1), TY(y1), TX(x2), TY(y2))

        # --- DATE AND TIME EXPORT ---
        import datetime
        dt = datetime.datetime.now().strftime("%d.%m.%Y %H:%M:%S")

        pdf.setFont("DejaVu", 10)
        pdf.setFillColor(black)
        pdf.drawRightString(
            page_w - 120,
            20,
            f"Export: {dt}. Generováno programem PLAYOFF od www.pihrt.com"
        )

        # === TABULKA POJMENOVÁNÍ TÝMŮ NA SAMOSTATNÉ STRÁNCE PDF ===
        try:
            table_data = self.build_team_lookup_from_round1()
            if table_data:
                pdf.showPage()   # next page

                page_w, page_h = landscape(A4)
                margin = 40

                table_w = page_w - 2 * margin
                col_widths = (60, table_w * 0.46, table_w * 0.31, table_w * 0.23 - 60)
                column_headers = self.get_team_table_headers()
                row_h = max(26, min(cell_font_size, 18) + 10)

                x1 = margin
                y = page_h - margin

                def draw_table_header(current_y):
                    pdf.setFillColor(HexColor("#dddddd"))
                    pdf.rect(x1, current_y - row_h, table_w, row_h, stroke=1, fill=1)
                    pdf.setFont("DejaVu", 12)
                    pdf.setFillColor(black)
                    pdf.drawCentredString(
                        x1 + table_w / 2,
                        current_y - row_h / 2 - 4,
                        getattr(self, "team_table_title", TEAM_TABLE_DEFAULT_TITLE),
                    )
                    current_y -= row_h
                    x = x1
                    for column_width, header in zip(col_widths, column_headers):
                        pdf.setFillColor(HexColor("#dddddd"))
                        pdf.rect(x, current_y - row_h, column_width, row_h, stroke=1, fill=1)
                        pdf.setFillColor(black)
                        pdf.setFont("DejaVu", 10)
                        pdf.drawCentredString(x + column_width / 2, current_y - row_h / 2 - 4, header)
                        x += column_width
                    return current_y - row_h

                y = draw_table_header(y)
                pdf.setFont("DejaVu", 11)

                for tid, record in table_data:
                    # --- PAGE ---
                    if y - row_h * 2 < margin:
                        pdf.showPage()
                        y = page_h - margin
                        y = draw_table_header(y)
                        pdf.setFont("DejaVu", 11)

                    pdf.setFillColor(HexColor("#ffffff"))
                    x = x1
                    for column_width in col_widths:
                        pdf.rect(x, y - row_h, column_width, row_h, stroke=1, fill=1)
                        x += column_width
                    pdf.setFillColor(black)
                    values = (str(tid), record["school"], record["participant"], self.team_best_time_display(tid))
                    x = x1
                    for index, (column_width, value) in enumerate(zip(col_widths, values)):
                        if index in (0, 3):
                            pdf.drawCentredString(x + column_width / 2, y - row_h / 2 - 4, value)
                        else:
                            pdf.drawString(x + 6, y - row_h / 2 - 4, value)
                        x += column_width

                    y -= row_h

                pdf.setFont("DejaVu", 10)
                pdf.setFillColor(black)
                pdf.drawRightString(
                    page_w - 120,
                    20,
                    f"Export: {dt}. Generováno programem PLAYOFF od www.pihrt.com"
                )

        except Exception as e:
            self._log("PDF TEAM TABLE ERROR:", e)

        # --- Save PDF ---
        try:
            pdf.save()
            messagebox.showinfo(self.t('setup.saved_title'), self.t('pdf.saved_message', path=fname))
        except Exception as e:
            messagebox.showerror(self.t('common.error'), str(e))

    def export_laps_pdf(self):
        try:
            pdfmetrics.registerFont(
                TTFont("DejaVu", os.path.join(BASE_PATH, "DejaVuSans.ttf"))
            )
        except Exception:
            messagebox.showerror(
                self.t('common.error'),
                self.t('pdf.font_missing_short_message'),
            )
            return False

        fname = filedialog.asksaveasfilename(
            defaultextension=".pdf",
            filetypes=[(self.t('pdf.file_type'), "*.pdf")],
            initialfile="LAPS_vysledky.pdf",
        )
        if not fname:
            return False

        self._store_active_laps_pair()
        page_w, page_h = landscape(A4)
        margin = 28
        title_y = page_h - 35
        table_top = page_h - 105
        footer_h = 28
        header_h = 30
        table_w = page_w - 2 * margin
        column_widths = (
            table_w * 0.08,
            table_w * 0.10,
            table_w * 0.30,
            table_w * 0.29,
            table_w * 0.23,
        )

        def fit_text(text, width, font_size):
            text = str(text or "")
            if pdfmetrics.stringWidth(text, "DejaVu", font_size) <= width - 8:
                return text
            suffix = "…"
            while text and pdfmetrics.stringWidth(text + suffix, "DejaVu", font_size) > width - 8:
                text = text[:-1]
            return text + suffix

        try:
            pdf = rl_canvas.Canvas(fname, pagesize=(page_w, page_h))
            for team_id in range(1, self.laps_max_teams + 1):
                state = self._ensure_laps_team_state(team_id)
                records = list(state.get("records", []))
                lane = "A" if team_id % 2 else "B"
                headers = normalize_laps_headers(getattr(self, "laps_headers", None))[lane.lower()]
                best_time = best_valid_lap_ms(records)

                pdf.setFillColor(black)
                pdf.setFont("DejaVu", 17)
                pdf.drawCentredString(page_w / 2, title_y, f"LAPS - tým {team_id} - dráha {lane}")

                pdf.setFont("DejaVu", 10)
                summary_y = title_y - 18
                for summary_line in self.laps_pdf_team_summary(team_id):
                    pdf.drawCentredString(
                        page_w / 2,
                        summary_y,
                        fit_text(summary_line, table_w, 10),
                    )
                    summary_y -= 14

                x = margin
                for width, header in zip(column_widths, headers):
                    pdf.setFillColor(HexColor(LINE_COLOR))
                    pdf.setStrokeColor(HexColor(LINE_COLOR))
                    pdf.rect(x, table_top - header_h, width, header_h, stroke=1, fill=1)
                    pdf.setFillColor(HexColor("#ffffff"))
                    pdf.setFont("DejaVu", 11)
                    pdf.drawCentredString(x + width / 2, table_top - header_h / 2 - 4, fit_text(header, width, 11))
                    x += width

                available_rows_h = table_top - header_h - footer_h - margin
                row_h = min(34, available_rows_h / max(1, len(records)))
                row_font_size = max(3, min(11, row_h * 0.42))
                y = table_top - header_h

                if not records:
                    pdf.setFillColor(HexColor("#ffffff"))
                    pdf.setStrokeColor(HexColor("#d8d8d8"))
                    pdf.rect(margin, y - 34, table_w, 34, stroke=1, fill=1)
                    pdf.setFillColor(black)
                    pdf.setFont("DejaVu", 11)
                    pdf.drawCentredString(page_w / 2, y - 21, self.t('laps.pdf_no_records'))
                else:
                    for index, record in enumerate(records):
                        milliseconds = int(record.get("ms", 0))
                        invalid = bool(record.get("invalid", False))
                        if invalid:
                            fill = "#d9d9d9"
                        elif milliseconds < 10000:
                            fill = "#ffb3b3"
                        elif best_time is not None and milliseconds == best_time:
                            fill = "#b8ffb8"
                        elif index % 2:
                            fill = "#f2f7ff"
                        else:
                            fill = "#ffffff"

                        row_bottom = y - row_h
                        values = (
                            str(team_id),
                            str(record.get("ride", index + 1)),
                            str(record.get("date", "")),
                            f"{record.get('time', '')} ({milliseconds} ms)",
                            self.t('laps.invalid') if invalid else self.t('laps.valid'),
                        )
                        x = margin
                        pdf.setFont("DejaVu", row_font_size)
                        for width, value in zip(column_widths, values):
                            pdf.setFillColor(HexColor(fill))
                            pdf.setStrokeColor(HexColor("#d8d8d8"))
                            pdf.rect(x, row_bottom, width, row_h, stroke=1, fill=1)
                            pdf.setFillColor(black)
                            pdf.drawCentredString(
                                x + width / 2,
                                row_bottom + row_h / 2 - row_font_size * 0.35,
                                fit_text(value, width, row_font_size),
                            )
                            x += width
                        if invalid:
                            pdf.setStrokeColor(HexColor("#555555"))
                            pdf.setLineWidth(max(0.5, row_font_size / 8))
                            pdf.line(
                                margin + 3,
                                row_bottom + row_h / 2,
                                margin + table_w - 3,
                                row_bottom + row_h / 2,
                            )
                        y = row_bottom

                pdf.setFillColor(black)
                pdf.setFont("DejaVu", 9)
                pdf.drawRightString(
                    page_w - margin,
                    18,
                    f"Tým {team_id} z {self.laps_max_teams} - Generováno programem PLAYOFF od www.pihrt.com",
                )
                pdf.showPage()

            pdf.save()
            messagebox.showinfo(self.t('setup.saved_title'), self.t('laps.pdf_saved_message', path=fname))
            return fname
        except Exception as error:
            self._log("PDF LAPS ERROR:", error)
            messagebox.showerror(self.t('common.error'), str(error))
            return False

# --- run ---
if __name__ == '__main__':
    root = tk.Tk()

    # --- FIX icon for PyInstaller ONEFILE ---
    try:
        if getattr(sys, 'frozen', False):
            base = sys._MEIPASS
        else:
            base = os.path.dirname(os.path.abspath(__file__))

        icon_path = os.path.join(base, "playoff.ico")
        root.iconbitmap(icon_path)

    except Exception as e:
        self._log("Icon load error:", e)

    app = PlayoffApp(root)

    # Keep the application completely visible on projectors and notebooks.
    scr_w = root.winfo_screenwidth()
    scr_h = root.winfo_screenheight()
    win_w = min(1920, max(600, scr_w - 40))
    win_h = min(1080, max(480, scr_h - 80))
    pos_x = max(0, (scr_w - win_w) // 2)
    pos_y = max(0, (scr_h - win_h) // 2)
    root.geometry(f"{win_w}x{win_h}+{pos_x}+{pos_y}")
    root.minsize(min(900, win_w), min(600, win_h))
    
    root.protocol("WM_DELETE_WINDOW", app.on_close)
    
    root.mainloop()
