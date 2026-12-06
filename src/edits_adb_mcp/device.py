"""ADB access to Meta's Edits app (com.instagram.basel) in BlueStacks or on an Android phone."""
from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
import time
import unicodedata
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from urllib.parse import quote

PACKAGE = "com.instagram.basel"
EXPORT_DIRS = ("/sdcard/Movies/Edits", "/sdcard/DCIM/Edits")
MEDIA_SUFFIXES = {
    ".mp4", ".mov", ".m4v", ".webm", ".mkv", ".3gp",
    ".jpg", ".jpeg", ".png", ".webp", ".heic", ".gif",
    ".mp3", ".m4a", ".aac", ".wav", ".ogg",
}
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

NO_DEVICE_HELP = (
    "No Android device found. BlueStacks: turn on Settings > Advanced > Android Debug Bridge (ADB) "
    "and start the instance. Phone: turn on USB debugging and accept the prompt on the phone. "
    "If ADB listens on an unusual port, set EDITS_SERIAL (for example 127.0.0.1:5555)."
)
DUMP_HELP = (
    "Android could not read the element tree. This happens while a text field is being edited "
    "(blinking cursor) or during long animations. Use edits_screenshot plus edits_tap_xy instead, "
    "or close the text editor with its Done button first."
)


class AdbError(RuntimeError):
    """An adb call failed; the message is meant for the model and the user."""


def setting(name: str) -> str:
    """An EDITS_* setting from the environment; empty if unset or an unfilled ${...} placeholder
    (Claude Desktop extensions may pass optional settings the user left empty that way)."""
    value = os.environ.get(name, "").strip()
    return "" if value.startswith("${") else value


# --------------------------------------------------------------------------- adb discovery

def _adb_candidates():
    if setting("EDITS_ADB"):
        yield setting("EDITS_ADB")
        return
    if os.name == "nt":
        bases = {os.environ.get("ProgramW6432", r"C:\Program Files"), os.environ.get("ProgramFiles", r"C:\Program Files")}
        for base in sorted(bases):
            for folder in ("BlueStacks_nxt", "BlueStacks_polar", "BlueStacks", "BlueStacks_msi5", "BlueStacks_msi2"):
                yield os.path.join(base, folder, "HD-Adb.exe")
    yield "/Applications/BlueStacks.app/Contents/MacOS/hd-adb"
    on_path = shutil.which("adb")
    if on_path:
        yield on_path
    home = Path.home()
    yield str(Path(os.environ.get("LOCALAPPDATA", home / "AppData" / "Local")) / "Android" / "Sdk" / "platform-tools" / "adb.exe")
    yield str(home / "Library" / "Android" / "sdk" / "platform-tools" / "adb")
    yield str(home / "Android" / "Sdk" / "platform-tools" / "adb")


def find_adb() -> str:
    for path in _adb_candidates():
        if path and os.path.isfile(path):
            return path
    if setting("EDITS_ADB"):
        raise AdbError(f"EDITS_ADB points to {setting('EDITS_ADB')!r}, which does not exist.")
    raise AdbError("adb not found. Install BlueStacks or Android platform-tools, or set EDITS_ADB to the adb executable.")


def _run(cmd: list[str], timeout: float) -> subprocess.CompletedProcess:
    # stdin must not be inherited: in a stdio MCP server it is the protocol pipe.
    try:
        return subprocess.run(cmd, capture_output=True, timeout=timeout,
                              stdin=subprocess.DEVNULL, creationflags=_NO_WINDOW)
    except subprocess.TimeoutExpired as exc:
        raise AdbError(f"'{' '.join(cmd[1:])}' did not answer within {timeout:.0f} s.") from exc


def bluestacks_ports() -> list[int]:
    """Local ports that running BlueStacks players listen on (Windows). One of them is ADB."""
    if os.name != "nt":
        return []
    try:
        tasks = _run(["tasklist", "/FI", "IMAGENAME eq HD-Player.exe", "/FO", "CSV", "/NH"], 10)
        pids = set(re.findall(r'"HD-Player\.exe","(\d+)"', tasks.stdout.decode(errors="replace"), re.I))
        if not pids:
            return []
        netstat = _run(["netstat", "-ano", "-p", "TCP"], 15).stdout.decode(errors="replace")
    except (AdbError, OSError):
        return []
    ports = set()
    for line in netstat.splitlines():
        parts = line.split()
        if (len(parts) >= 5 and parts[-1] in pids and parts[2] in ("0.0.0.0:0", "[::]:0")
                and parts[1].startswith(("127.0.0.1:", "0.0.0.0:"))):
            ports.add(int(parts[1].rsplit(":", 1)[1]))
    return sorted(ports)


# --------------------------------------------------------------------------- UI elements

def norm(text: str) -> str:
    """Case- and whitespace-insensitive form of a label (also turns non-breaking spaces into spaces)."""
    return " ".join(unicodedata.normalize("NFKC", text).split()).casefold()


@dataclass(frozen=True)
class Element:
    label: str
    bounds: tuple[int, int, int, int]
    clickable: bool

    @property
    def center(self) -> tuple[int, int]:
        x1, y1, x2, y2 = self.bounds
        return (x1 + x2) // 2, (y1 + y2) // 2

    @property
    def area(self) -> int:
        x1, y1, x2, y2 = self.bounds
        return (x2 - x1) * (y2 - y1)

    def contains(self, x: int, y: int) -> bool:
        x1, y1, x2, y2 = self.bounds
        return x1 <= x < x2 and y1 <= y < y2


def parse_elements(root: ET.Element) -> list[Element]:
    found = []
    for node in root.iter("node"):
        label = (node.get("text") or node.get("content-desc") or "").strip()
        nums = [int(n) for n in re.findall(r"-?\d+", node.get("bounds", ""))]
        if not label or len(nums) != 4:
            continue
        x1, y1, x2, y2 = nums
        if x2 > x1 and y2 > y1:
            found.append(Element(label, (x1, y1, x2, y2), node.get("clickable") == "true"))
    return found


def find(elements: list[Element], wanted: str) -> list[Element]:
    """Exact match first, then prefix, then substring; clickable elements first."""
    w = norm(wanted)
    for test in (lambda l: l == w, lambda l: l.startswith(w), lambda l: w in l):
        hits = [e for e in elements if test(norm(e.label))]
        if hits:
            return sorted(hits, key=lambda e: not e.clickable)
    return []


def element_at(elements: list[Element], x: int, y: int) -> Element | None:
    inside = [e for e in elements if e.contains(x, y)]
    return min(inside, key=lambda e: e.area, default=None)


# --------------------------------------------------------------------------- publish guard

# No "reels" here: every music track label says "... 11.509 Reels ..." and must stay tappable.
_PLATFORMS = ("instagram", "facebook", "threads", "messenger", "whatsapp")
_PUBLISH_WORDS = ("teilen", "share", "posten", "post", "veröffentlich", "publish", "hochlad", "upload", "senden", "send")
_PUBLISH_EXACT = {
    "instagram", "facebook", "threads", "messenger", "whatsapp",
    "nachricht senden", "send message", "senden", "send", "teilen", "share", "jetzt teilen", "share now",
    "posten", "post", "veröffentlichen", "publish", "hochladen", "upload",
}
_SAFE_ON_SHARE_SCREEN = ("herunterladen", "download", "speichern", "save", "abbrechen", "cancel",
                         "schließen", "close", "zurück", "back", "audio", "mute", "unmute")


def is_share_screen(elements: list[Element]) -> bool:
    labels = {norm(e.label) for e in elements}
    return "instagram" in labels and "facebook" in labels


def publish_block_reason(target: Element | None, elements: list[Element]) -> str | None:
    """Why a tap on `target` must not happen, or None. This server never publishes or sends."""
    share = is_share_screen(elements)
    if target is None:
        return ("Refused: on the share screen this server only taps Download or Close, "
                "and this point is not on one of them.") if share else None
    label = norm(target.label)
    if share and not label.startswith(_SAFE_ON_SHARE_SCREEN):
        return (f"Refused to tap {target.label!r}: on the share screen this server only taps Download or Close. "
                "Publishing and sending are left to the user.")
    words = set(re.findall(r"\w+", label))
    platform = any(p in label for p in _PLATFORMS)
    publish_word = any(w.startswith(_PUBLISH_WORDS) for w in words)
    if label in _PUBLISH_EXACT or (platform and publish_word):
        return f"Refused to tap {target.label!r}: this server never publishes, posts or sends. Leave that to the user."
    return None


# --------------------------------------------------------------------------- device

class Device:
    def __init__(self) -> None:
        self.adb = find_adb()
        self.serial: str | None = None
        self._checked = 0.0

    # -- low level

    def run(self, *args, timeout: float = 30, binary: bool = False, check: bool = True, with_serial: bool = True):
        cmd = [self.adb] + (["-s", self.ensure()] if with_serial else []) + [str(a) for a in args]
        out = _run(cmd, timeout)
        if check and out.returncode != 0:
            message = (out.stderr or out.stdout).decode("utf-8", "replace").strip()
            if with_serial and re.search(r"device .*not found|offline|unauthorized", message):
                self.serial = None
            raise AdbError(f"adb {' '.join(map(str, args))[:120]} failed: {message[:300]}")
        return out.stdout if binary else out.stdout.decode("utf-8", "replace")

    def shell(self, command: str, **kwargs) -> str:
        return self.run("shell", command, **kwargs)

    def devices(self) -> list[str]:
        out = self.run("devices", with_serial=False, timeout=15)
        rows = (line.split() for line in out.splitlines()[1:])
        return [r[0] for r in rows if len(r) >= 2 and r[1] == "device"]

    def ensure(self) -> str:
        """Serial of the device to use; connects to BlueStacks if nothing is attached yet."""
        if self.serial and time.monotonic() - self._checked < 10:
            return self.serial
        devices = self.devices()
        if self.serial not in devices:
            self.serial = self._pick(devices)
        self._checked = time.monotonic()
        return self.serial

    def _pick(self, devices: list[str]) -> str:
        wanted = setting("EDITS_SERIAL")
        if wanted:
            if wanted not in devices and ":" in wanted:
                self.run("connect", wanted, with_serial=False, timeout=10, check=False)
                devices = self.devices()
            if wanted not in devices:
                raise AdbError(f"Device {wanted} from EDITS_SERIAL is not reachable. {NO_DEVICE_HELP}")
            return wanted
        if not devices:
            for port in bluestacks_ports() + [5555, 5565, 5575, 5585]:
                self.run("connect", f"127.0.0.1:{port}", with_serial=False, timeout=6, check=False)
                devices = self.devices()
                if devices:
                    break
        if not devices:
            raise AdbError(NO_DEVICE_HELP)
        if len(devices) > 1:
            devices = [d for d in devices if self._has_edits(d)] or devices
        return devices[0]

    def _has_edits(self, serial: str) -> bool:
        out = _run([self.adb, "-s", serial, "shell", "pm", "path", PACKAGE], 10)
        return out.returncode == 0 and b"package:" in out.stdout

    # -- information

    def edits_installed(self) -> bool:
        return "package:" in self.shell(f"pm path {PACKAGE}", check=False, timeout=15)

    def screen_size(self) -> tuple[int, int]:
        sizes = re.findall(r"(\d+)x(\d+)", self.shell("wm size", timeout=15))
        if not sizes:
            raise AdbError("Could not read the screen size.")
        w, h = sizes[-1]
        return int(w), int(h)

    def foreground(self) -> str:
        out = self.shell("dumpsys activity activities 2>/dev/null | grep -m1 topResumedActivity", check=False, timeout=15)
        match = re.search(r"\s([\w.]+)/([\w.$]+)", out)
        return f"{match.group(1)}/{match.group(2)}" if match else "unknown"

    def info(self) -> dict:
        def prop(name: str) -> str:
            return self.shell(f"getprop {name}", check=False, timeout=15).strip()
        version = re.search(r"versionName=(\S+)",
                            self.shell(f"dumpsys package {PACKAGE} 2>/dev/null | grep -m1 versionName", check=False, timeout=20))
        return {
            "model": prop("ro.product.model"),
            "android": prop("ro.build.version.release"),
            "size": "x".join(map(str, self.screen_size())),
            "edits_version": version.group(1) if version else None,
            "foreground": self.foreground(),
        }

    # -- screen

    def elements(self, attempts: int = 4, timeout: float = 15) -> list[Element]:
        last = ""
        for _ in range(attempts):
            try:
                out = self.run("exec-out", "uiautomator", "dump", "/dev/tty", timeout=timeout, check=False)
            except AdbError as exc:
                self.shell("pkill -f uiautomator", check=False, timeout=5)
                raise AdbError(DUMP_HELP) from exc
            start, end = out.find("<?xml"), out.rfind("</hierarchy>")
            if start != -1 and end != -1:
                return parse_elements(ET.fromstring(out[start:end + len("</hierarchy>")]))
            last = out.strip()
            time.sleep(0.8)
        raise AdbError(f"{DUMP_HELP} (last answer: {last[:120]!r})")

    def elements_for_guard(self) -> list[Element] | None:
        """Quick element read for the publish guard; None if the tree cannot be read right now."""
        try:
            return self.elements(attempts=1, timeout=6)
        except AdbError:
            return None

    def screencap_png(self) -> bytes:
        data = self.run("exec-out", "screencap", "-p", binary=True, timeout=20)
        if not data.startswith(b"\x89PNG"):
            raise AdbError("screencap did not return a PNG image.")
        return data

    # -- input

    def tap(self, x: int, y: int) -> None:
        self.shell(f"input tap {int(x)} {int(y)}")

    def swipe(self, x1: int, y1: int, x2: int, y2: int, duration_ms: int) -> None:
        self.shell(f"input swipe {int(x1)} {int(y1)} {int(x2)} {int(y2)} {int(duration_ms)}", timeout=30 + duration_ms / 1000)

    def long_press_drag(self, x1: int, y1: int, x2: int, y2: int, hold_ms: int, move_ms: int) -> None:
        steps = max(3, min(10, move_ms // 100))
        parts = [f"input motionevent DOWN {x1} {y1}", f"sleep {hold_ms / 1000:.2f}"]
        for i in range(1, steps + 1):
            x, y = round(x1 + (x2 - x1) * i / steps), round(y1 + (y2 - y1) * i / steps)
            parts += [f"input motionevent MOVE {x} {y}", f"sleep {move_ms / steps / 1000:.3f}"]
        parts.append(f"input motionevent UP {x2} {y2}")
        self.shell("; ".join(parts), timeout=30 + (hold_ms + move_ms) / 1000)

    def key(self, keycode: str) -> None:
        self.shell(f"input keyevent {keycode}")

    def type_text(self, text: str) -> None:
        if not text:
            raise AdbError("Nothing to type.")
        unsupported = sorted({c for c in text if not 32 <= ord(c) <= 126})
        if unsupported:
            raise AdbError("adb can only type plain ASCII letters, digits and punctuation; "
                           f"not supported here: {''.join(unsupported)!r}. Rephrase without umlauts, emoji or line breaks.")
        escaped = re.sub(r"([\\'\"()&<>|;*~`$!?#\[\]{}])", r"\\\1", text).replace(" ", "%s")
        self.shell(f"input text {escaped}", timeout=60)

    # -- files

    def push_media(self, paths: list[str], device_dir: str) -> list[str]:
        if not device_dir.startswith(("/sdcard/", "/storage/emulated/0/")):
            raise AdbError("device_dir must be inside shared storage (/sdcard/...).")
        files = []
        for p in paths:
            local = Path(p).expanduser()
            if not local.is_file():
                raise AdbError(f"File not found: {local}")
            if local.suffix.lower() not in MEDIA_SUFFIXES:
                raise AdbError(f"{local.name} is not a video, image or audio file.")
            files.append(local)
        device_dir = device_dir.rstrip("/")
        self.shell(f"mkdir -p {shlex.quote(device_dir)}")
        targets = []
        for local in files:
            target = f"{device_dir}/{local.name}"
            self.run("push", str(local), target, timeout=900)
            self.shell("am broadcast -a android.intent.action.MEDIA_SCANNER_SCAN_FILE -d "
                       + shlex.quote("file://" + quote(target)), check=False)
            targets.append(target)
        return targets

    def exports(self) -> list[tuple[int, int, str]]:
        """(mtime, size, path) of files Edits exported, newest first."""
        found = []
        for folder in EXPORT_DIRS:
            out = self.shell(f"stat -c '%Y %s %n' {folder}/* 2>/dev/null", check=False)
            for line in out.splitlines():
                match = re.match(r"(\d+) (\d+) (.+)$", line.strip())
                if match and PurePosixPath(match.group(3)).suffix.lower() in MEDIA_SUFFIXES:
                    found.append((int(match.group(1)), int(match.group(2)), match.group(3)))
        return sorted(found, reverse=True)

    def pull(self, remote: str, local_dir: Path) -> Path:
        local_dir.mkdir(parents=True, exist_ok=True)
        dest = local_dir / PurePosixPath(remote).name
        self.run("pull", remote, str(dest), timeout=900)
        return dest
