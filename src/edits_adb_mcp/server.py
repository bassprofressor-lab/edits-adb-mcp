"""MCP server that drives Meta's Edits video editor over ADB (unofficial)."""
from __future__ import annotations

import datetime as dt
import functools
import io
import os
import time
from pathlib import Path
from typing import Literal

import anyio
from mcp.server.fastmcp import FastMCP, Image
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import ToolAnnotations
from PIL import Image as PILImage

from .device import (PACKAGE, AdbError, Device, element_at, find, is_share_screen, norm,
                     publish_block_reason)

INSTRUCTIONS = """\
Controls Meta's Edits video editor (Android app com.instagram.basel) through ADB: in BlueStacks on a PC,
or on an Android phone with USB debugging. Unofficial; not affiliated with Meta.

Typical flow:
1. edits_status, then edits_start.
2. edits_screen lists the labelled elements on screen with their centre coordinates. Labels follow the
   app language (German UI: 'Neues Projekt', 'Weiter', 'Fertig', 'Herunterladen'; English UI: 'New project',
   'Next', 'Done', 'Download'). Prefer edits_tap(label) over coordinates.
3. edits_screenshot shows the screen. The image is scaled; its caption says how to turn image pixels into
   device pixels for edits_tap_xy, edits_swipe and edits_long_press_drag.
4. Own clips: edits_push_media copies them into the device gallery, then pick them in Edits' media picker.
5. Export: tap the editor's Next/Weiter button, edits_wait_for the share screen ('Download'/'Herunterladen'),
   tap Download/Herunterladen, then edits_pull_export copies the video to the computer.

Rules and pitfalls:
- This server never publishes, posts or sends. Taps on Instagram/Facebook/send/share targets, and on the
  share screen anything except Download/Close, are refused. Publishing is the user's job.
- After each action check the result (edits_screen or edits_screenshot): the UI animates and layouts shift.
- While a text field is being edited (blinking cursor) Android cannot read the element tree, so
  edits_screen fails: use edits_screenshot plus edits_tap_xy, or confirm the text with Done first.
- edits_type_text types plain ASCII only (no umlauts, emoji or line breaks): an adb limitation.
- Timeline: tap a layer to select it, then drag its end handle with edits_swipe (duration_ms 800-1500).
  To move a selected text or sticker in the preview, edits_swipe from its position to the target.
"""

mcp = FastMCP("edits-adb", instructions=INSTRUCTIONS, log_level="WARNING")

READ_ONLY = ToolAnnotations(readOnlyHint=True, openWorldHint=False)
ACTION = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False)

_device: Device | None = None


def device() -> Device:
    global _device
    if _device is None:
        _device = Device()
    return _device


def blocking(fn):
    """Run the adb work in a worker thread and turn AdbError into a readable tool error."""
    @functools.wraps(fn)
    async def wrapper(*args, **kwargs):
        try:
            return await anyio.to_thread.run_sync(functools.partial(fn, *args, **kwargs))
        except AdbError as exc:
            raise ToolError(str(exc)) from exc
    return wrapper


def _check_publish_guard(x: int, y: int) -> None:
    elements = device().elements_for_guard()
    if elements is None:
        return  # tree unreadable (text editing): the share screen is not showing
    reason = publish_block_reason(element_at(elements, x, y), elements)
    if reason:
        raise ToolError(reason)


def _check_screen_size(*points: int) -> None:
    w, h = device().screen_size()
    xs, ys = points[0::2], points[1::2]
    if not all(0 <= x < w for x in xs) or not all(0 <= y < h for y in ys):
        raise ToolError(f"Coordinates outside the screen ({w}x{h} device pixels).")


# --------------------------------------------------------------------------- status

@mcp.tool(annotations=READ_ONLY)
@blocking
def edits_status() -> str:
    """Check the ADB connection, the device and whether Edits is installed. Call this first."""
    d = device()
    serial = d.ensure()
    info = d.info()
    lines = [
        f"adb: {d.adb}",
        f"device: {serial} ({info['model']}, Android {info['android']}, screen {info['size']})",
        f"Edits: {'version ' + info['edits_version'] if info['edits_version'] else 'NOT installed (install it from the Play Store on the device)'}",
        f"foreground: {info['foreground']}",
    ]
    return "\n".join(lines)


@mcp.tool(annotations=ACTION)
@blocking
def edits_start() -> str:
    """Launch Edits (or bring it to the front)."""
    d = device()
    if not d.edits_installed():
        raise ToolError("Edits is not installed on this device. Install it from the Play Store first.")
    d.shell(f"monkey -p {PACKAGE} -c android.intent.category.LAUNCHER 1", check=False)
    time.sleep(2.5)
    fg = d.foreground()
    return "Edits is in the foreground." if fg.startswith(PACKAGE) else f"Launch sent; foreground is {fg}."


# --------------------------------------------------------------------------- looking

@mcp.tool(annotations=READ_ONLY)
@blocking
def edits_screen(contains: str = "") -> str:
    """List the labelled elements on screen: label, whether it is tappable, centre in device pixels.

    contains: only list elements whose label contains this text (case-insensitive).
    """
    elements = device().elements()
    wanted = norm(contains)
    seen, lines = set(), []
    for e in elements:
        if wanted and wanted not in norm(e.label):
            continue
        key = (e.label, e.center)
        if key in seen:
            continue
        seen.add(key)
        lines.append(f"{'[tap]' if e.clickable else '     '} {e.label[:90]!r} @ {e.center}")
    w, h = device().screen_size()
    header = f"{len(lines)} elements, screen {w}x{h} device pixels."
    if is_share_screen(elements):
        header += "\nSHARE SCREEN: only Download/Herunterladen and Close can be tapped through this server."
    return "\n".join([header, *lines])


@mcp.tool(annotations=READ_ONLY, structured_output=False)
@blocking
def edits_screenshot(max_width: int = 1280, region: list[int] | None = None) -> list:
    """Screenshot of the device screen as JPEG.

    max_width: the image is scaled down to this width (320-1920); the caption gives the factor back to device pixels.
    region: optional [x1, y1, x2, y2] in device pixels to crop first, e.g. to zoom into the timeline.
    """
    if not 320 <= max_width <= 1920:
        raise ToolError("max_width must be between 320 and 1920.")
    img = PILImage.open(io.BytesIO(device().screencap_png())).convert("RGB")
    full_w, full_h = img.size
    ox = oy = 0
    if region:
        if len(region) != 4:
            raise ToolError("region needs four numbers: [x1, y1, x2, y2].")
        x1, y1, x2, y2 = (int(v) for v in region)
        if not (0 <= x1 < x2 <= full_w and 0 <= y1 < y2 <= full_h):
            raise ToolError(f"region must lie inside the screen ({full_w}x{full_h}).")
        img, ox, oy = img.crop((x1, y1, x2, y2)), x1, y1
    factor = 1.0
    if img.width > max_width:
        factor = img.width / max_width
        img = img.resize((max_width, max(1, round(img.height / factor))), PILImage.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=80)
    caption = (f"Screen {full_w}x{full_h} device pixels; image {img.width}x{img.height}. "
               f"Device x = {ox} + image_x * {factor:.4f}; device y = {oy} + image_y * {factor:.4f}.")
    return [Image(data=buf.getvalue(), format="jpeg"), caption]


@mcp.tool(annotations=READ_ONLY)
@blocking
def edits_wait_for(label: str, gone: bool = False, timeout_seconds: float = 60) -> str:
    """Wait until an element whose label matches appears (or, with gone=true, disappears).

    Useful for exports: wait for 'Herunterladen'/'Download' after tapping Next. Reports progress labels like '45 %'.
    """
    d = device()
    deadline = time.monotonic() + max(1.0, min(timeout_seconds, 600))
    progress = ""
    while True:
        try:
            elements = d.elements()
            hits = find(elements, label)
            progress = next((e.label for e in elements if "%" in e.label), progress)
            if bool(hits) != gone:
                return (f"{label!r} is gone." if gone
                        else f"{label!r} is visible: {hits[0].label!r} @ {hits[0].center}.")
        except AdbError:
            pass
        if time.monotonic() >= deadline:
            state = "disappear" if gone else "appear"
            raise ToolError(f"{label!r} did not {state} within {timeout_seconds:.0f} s."
                            + (f" Last progress: {progress}" if progress else ""))
        time.sleep(1.0)


# --------------------------------------------------------------------------- acting

@mcp.tool(annotations=ACTION)
@blocking
def edits_tap(label: str, index: int = 0, wait_seconds: float = 0) -> str:
    """Tap an element by its label (exact match first, then prefix, then substring; tappable ones first).

    index: which match to tap when several match (see the reply).
    wait_seconds: keep looking for up to this long if it is not on screen yet (max 120).
    """
    d = device()
    deadline = time.monotonic() + max(0.0, min(wait_seconds, 120))
    while True:
        elements = d.elements()
        hits = find(elements, label)
        if hits or time.monotonic() >= deadline:
            break
        time.sleep(0.7)
    if not hits:
        visible = ", ".join(sorted({e.label[:40] for e in elements})[:40])
        raise ToolError(f"No element matches {label!r}. Visible labels: {visible}")
    if not 0 <= index < len(hits):
        raise ToolError(f"{len(hits)} matches for {label!r}; index {index} does not exist.")
    target = hits[index]
    reason = publish_block_reason(target, elements)
    if reason:
        raise ToolError(reason)
    x, y = target.center
    d.tap(x, y)
    reply = f"Tapped {target.label!r} at ({x}, {y})."
    if len(hits) > 1:
        reply += " Matches: " + "; ".join(f"[{i}] {h.label[:50]!r} @ {h.center}" for i, h in enumerate(hits[:8]))
    return reply


@mcp.tool(annotations=ACTION)
@blocking
def edits_tap_xy(x: int, y: int) -> str:
    """Tap a point in device pixels (convert screenshot pixels with the factor from edits_screenshot)."""
    _check_screen_size(x, y)
    _check_publish_guard(x, y)
    device().tap(x, y)
    return f"Tapped ({x}, {y})."


@mcp.tool(annotations=ACTION)
@blocking
def edits_swipe(x1: int, y1: int, x2: int, y2: int, duration_ms: int = 300) -> str:
    """Swipe or drag from (x1, y1) to (x2, y2) in device pixels.

    Slow swipes (800-1500 ms) drag timeline handles, layers and selected text; fast ones scroll.
    """
    _check_screen_size(x1, y1, x2, y2)
    _check_publish_guard(x1, y1)
    duration_ms = max(50, min(duration_ms, 10_000))
    device().swipe(x1, y1, x2, y2, duration_ms)
    return f"Swiped ({x1}, {y1}) -> ({x2}, {y2}) in {duration_ms} ms."


@mcp.tool(annotations=ACTION)
@blocking
def edits_long_press_drag(x1: int, y1: int, x2: int, y2: int, hold_ms: int = 800, move_ms: int = 600) -> str:
    """Press and hold at (x1, y1), then drag to (x2, y2) and release. For elements that say 'hold to move'."""
    _check_screen_size(x1, y1, x2, y2)
    _check_publish_guard(x1, y1)
    hold_ms, move_ms = max(100, min(hold_ms, 5000)), max(100, min(move_ms, 5000))
    device().long_press_drag(x1, y1, x2, y2, hold_ms, move_ms)
    return f"Held {hold_ms} ms at ({x1}, {y1}) and dragged to ({x2}, {y2})."


_KEYS = {"back": "KEYCODE_BACK", "home": "KEYCODE_HOME", "enter": "KEYCODE_ENTER",
         "delete": "KEYCODE_DEL", "tab": "KEYCODE_TAB", "escape": "KEYCODE_ESCAPE"}


@mcp.tool(annotations=ACTION)
@blocking
def edits_press_key(key: Literal["back", "home", "enter", "delete", "tab", "escape"]) -> str:
    """Press an Android key. 'back' closes panels and dialogs; 'delete' removes the character before the cursor."""
    if key not in ("back", "home", "escape"):
        elements = device().elements_for_guard()
        if elements and is_share_screen(elements):
            raise ToolError("Refused: on the share screen only 'back' (or tapping Download/Close) is allowed.")
    device().key(_KEYS[key])
    return f"Pressed {key}."


@mcp.tool(annotations=ACTION)
@blocking
def edits_type_text(text: str) -> str:
    """Type text into the focused field (tap the field first). Plain ASCII only: no umlauts, emoji or line breaks."""
    device().type_text(text)
    return f"Typed {text!r}."


# --------------------------------------------------------------------------- files

@mcp.tool(annotations=ACTION)
@blocking
def edits_push_media(paths: list[str], device_dir: str = "/sdcard/Movies/EditsMCP") -> str:
    """Copy local videos, images or audio files into the device gallery so Edits can import them.

    paths: absolute paths on this computer.
    """
    if not paths:
        raise ToolError("Give at least one file.")
    targets = device().push_media(paths, device_dir)
    return "In the gallery now:\n" + "\n".join(targets)


def _export_dir(destination_dir: str) -> Path:
    if destination_dir:
        return Path(destination_dir).expanduser()
    if os.environ.get("EDITS_EXPORT_DIR"):
        return Path(os.environ["EDITS_EXPORT_DIR"]).expanduser()
    return Path.home() / "Videos" / "Edits-MCP"


@mcp.tool(annotations=READ_ONLY)
@blocking
def edits_list_exports() -> str:
    """List videos Edits exported with Download (newest first)."""
    exports = device().exports()
    if not exports:
        return "No exports yet. In Edits: Next -> wait for the share screen -> Download."
    return "\n".join(f"{dt.datetime.fromtimestamp(m):%Y-%m-%d %H:%M:%S}  {s / 1e6:6.1f} MB  {p}"
                     for m, s, p in exports[:30])


@mcp.tool(annotations=ACTION)
@blocking
def edits_pull_export(file_name: str = "", destination_dir: str = "") -> str:
    """Copy an exported video to this computer.

    file_name: name from edits_list_exports; empty = the newest export.
    destination_dir: folder on this computer; default EDITS_EXPORT_DIR or ~/Videos/Edits-MCP.
    """
    exports = device().exports()
    if not exports:
        raise ToolError("No exports found. Export in Edits first (Next -> Download).")
    if file_name:
        matches = [p for _, _, p in exports if p.endswith("/" + file_name) or p == file_name]
        if not matches:
            raise ToolError(f"No export named {file_name!r}. Use edits_list_exports.")
        remote = matches[0]
    else:
        remote = exports[0][2]
    dest = device().pull(remote, _export_dir(destination_dir))
    return f"Saved {dest} ({dest.stat().st_size / 1e6:.1f} MB)."


# --------------------------------------------------------------------------- prompt

@mcp.prompt(title="Build a reel in Edits")
def build_reel(topic: str, clips: str = "") -> str:
    """Step-by-step brief for building a reel in Edits without publishing it."""
    source = (f"Use these clips from my computer (push them with edits_push_media first): {clips}"
              if clips else "Use clips that are already on the device, or ask me which ones to use.")
    return (
        f"Build a short reel in the Edits app about: {topic}\n{source}\n"
        "Steps: edits_status, edits_start, new project, pick the clips in the media picker, add a text overlay, "
        "add licence-free music, then export: Next, wait for the share screen, tap Download only, "
        "and copy the result with edits_pull_export. Check the screen after every step. "
        "Never publish, post or send anything; tell me where the file is when you are done."
    )


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
