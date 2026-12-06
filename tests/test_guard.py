"""Offline tests for label matching and the publish guard (no device needed).

Run: python tests/test_guard.py   (or pytest)
The labels are taken from real Edits screens (German UI).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from edits_adb_mcp.device import Element, element_at, find, is_share_screen, publish_block_reason, setting  # noqa: E402


def el(label, x1, y1, x2, y2, clickable=True):
    return Element(label, (x1, y1, x2, y2), clickable)


SHARE_SCREEN = [
    el("Abbrechen", 520, 95, 590, 165),
    el("Wähle aus, wo du das teilen möchtest", 600, 160, 1320, 200, False),
    el("Audio\xa0stummschalten", 1060, 786, 1116, 842),
    el("Instagram", 689, 884, 775, 970),
    el("Instagram", 689, 980, 775, 1014, False),
    el("Facebook", 803, 884, 889, 970),
    el("Nachricht senden", 917, 884, 1003, 970),
    el("Herunterladen", 1031, 884, 1117, 970),
    el("Herunterladen", 1031, 990, 1117, 1028, False),
    el("Mehr", 1145, 884, 1231, 970),
]

EDITOR = [
    el("Weiter", 1770, 100, 1880, 158),
    el("Audio", 30, 1010, 102, 1078),
    el("Audio", 30, 1055, 102, 1075, False),
    el("Links", 393, 1010, 465, 1078),
    el("Text, Made with Claude, 0:00 bis 0:18", 330, 710, 1840, 758),
    el("Track London Sunrise (Reels Sound - Reveal) von Jack William auswählen, Lizenzfrei, 11.509 Reels, 0:22",
       525, 500, 1395, 568),
    el("Track Circles von Post Malone auswählen, 2,1\xa0Mio. Reels, 3:35", 525, 570, 1395, 638),
]


def test_share_screen_detected():
    assert is_share_screen(SHARE_SCREEN)
    assert not is_share_screen(EDITOR)


def test_share_screen_only_download_and_close():
    for label in ("Instagram", "Facebook", "Nachricht senden", "Mehr"):
        target = find(SHARE_SCREEN, label)[0]
        assert publish_block_reason(target, SHARE_SCREEN), label
    for label in ("Herunterladen", "Abbrechen", "Audio stummschalten"):
        target = find(SHARE_SCREEN, label)[0]
        assert publish_block_reason(target, SHARE_SCREEN) is None, label


def test_coordinate_taps_on_share_screen():
    assert publish_block_reason(element_at(SHARE_SCREEN, 732, 927), SHARE_SCREEN)        # Instagram icon
    assert publish_block_reason(element_at(SHARE_SCREEN, 1074, 927), SHARE_SCREEN) is None  # Download icon
    assert publish_block_reason(element_at(SHARE_SCREEN, 300, 600), SHARE_SCREEN)        # empty area


def test_editor_is_not_blocked():
    for e in EDITOR:
        assert publish_block_reason(e, EDITOR) is None, e.label


def test_publish_labels_blocked_anywhere():
    for label in ("Teilen", "Share", "Auf Instagram teilen", "Share to Facebook", "Posten", "Veröffentlichen"):
        target = el(label, 0, 0, 100, 100)
        assert publish_block_reason(target, EDITOR + [target]), label


def test_find_prefers_exact_and_clickable():
    hits = find(EDITOR, "audio")
    assert hits[0].clickable and hits[0].label == "Audio"
    assert find(EDITOR, "made with")[0].label.startswith("Text, Made with Claude")
    assert find(SHARE_SCREEN, "audio stummschalten")  # non-breaking space in the real label


def test_setting_ignores_unfilled_placeholders():
    import os
    os.environ["EDITS_SERIAL"] = "${user_config.serial}"
    assert setting("EDITS_SERIAL") == ""
    os.environ["EDITS_SERIAL"] = " 127.0.0.1:5555 "
    assert setting("EDITS_SERIAL") == "127.0.0.1:5555"
    del os.environ["EDITS_SERIAL"]
    assert setting("EDITS_SERIAL") == ""


if __name__ == "__main__":
    tests = [f for name, f in sorted(globals().items()) if name.startswith("test_")]
    for t in tests:
        t()
        print(f"ok  {t.__name__}")
    print(f"{len(tests)} tests passed")
