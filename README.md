# edits-adb-mcp

**Claude schneidet Videos in Metas Edits-App: per ADB, ohne Maus und ohne je etwas zu veröffentlichen.**

*English: an unofficial MCP server that lets Claude (or any MCP client) drive Meta's Edits video editor on
BlueStacks or an Android phone over ADB. It builds and exports reels but never publishes them.*

Edits gibt es nur für iPhone, Android und Apple-Silicon-Macs. Unter Windows läuft die Android-Version in
BlueStacks. Dieser MCP-Server macht sie für Claude bedienbar. Claude liest dabei die Bedienelemente der
App (z. B. „Neues Projekt“, „Weiter“, „Herunterladen“), tippt sie an, wischt über die Zeitleiste, tippt Text
und kopiert fertige Exporte auf den PC.

## Was geht

- Edits starten, Bildschirm als Elementliste oder Screenshot lesen
- Elemente per Beschriftung oder Koordinate antippen, wischen, gedrückt halten und ziehen, Text tippen
- eigene Videos, Bilder und Audio vom PC in die Galerie des Geräts legen
- auf Exporte warten, Exporte auflisten und auf den PC kopieren
- Vorlage (Prompt) „Build a reel in Edits“ für den kompletten Ablauf

## Sicherheit: nie veröffentlichen

Der Server **veröffentlicht, postet und verschickt nichts**. Das ist fest eingebaut und lässt sich nicht
abschalten:

- Auf dem Teilen-Bildschirm von Edits sind nur **Herunterladen** und **Schließen/Abbrechen** erlaubt.
  Instagram, Facebook, „Nachricht senden“ und „Mehr“ lehnt der Server ab, ob per Beschriftung, Koordinate,
  Wischen oder Enter-Taste.
- Auch außerhalb davon lehnt er Schaltflächen wie „Teilen“, „Posten“, „Veröffentlichen“ oder
  „Auf Instagram teilen“ ab.
- Es gibt kein freies `adb shell`-Werkzeug, mit dem man das umgehen könnte.

Veröffentlichen bleibt deine Entscheidung und dein Fingertipp.

## Voraussetzungen

1. **Edits auf einem Android-Gerät:**
   - **BlueStacks** (Windows): Edits aus dem Play Store installieren und einmal anmelden. Dann unter
     *Einstellungen → Erweitert* die Option **Android Debug Bridge (ADB)** einschalten.
   - **Android-Handy**: *Entwickleroptionen → USB-Debugging* einschalten, per USB verbinden und die
     Rückfrage am Handy bestätigen. Dafür brauchst du die [Android Platform-Tools](https://developer.android.com/tools/releases/platform-tools).
2. Nur für die Installation mit uv: **[uv](https://docs.astral.sh/uv/)**. Für den Windows-Installer brauchst
   du weder uv noch Python.

`adb` findet der Server selbst: Er nimmt das `HD-Adb.exe` von BlueStacks, sonst `adb` aus dem PATH oder dem
Android SDK. Auch den ADB-Port von BlueStacks sucht er selbst.

## Installieren

### Windows: Installer für Claude Desktop (ohne Python)

1. Auf der [Release-Seite](https://github.com/bassprofressor-lab/edits-adb-mcp/releases/latest) die Datei
   `edits-adb-mcp-<version>-windows-x64.mcpb` herunterladen.
2. Doppelklicken: Claude Desktop öffnet den Installationsdialog, dort auf **Installieren** klicken.
   Alternativ in Claude Desktop unter *Einstellungen → Erweiterungen* die Datei hineinziehen.
3. Fertig. Optional lassen sich in den Einstellungen der Erweiterung der Exportordner, das ADB-Gerät und der
   Pfad zu `adb.exe` festlegen. Normalerweise findet der Server alles selbst.

### Windows: Claude Code und andere MCP-Clients (ohne Python)

`edits-adb-mcp-<version>-windows-x64.exe` von der Release-Seite an einen festen Ort legen, z. B. `C:\Tools\`:

```powershell
claude mcp add edits -- C:\Tools\edits-adb-mcp-0.1.0-windows-x64.exe
```

**Hinweis:** Die Dateien sind nicht signiert. Windows SmartScreen kann beim ersten Start der EXE warnen
(*Weitere Informationen → Trotzdem ausführen*). Die Prüfsummen stehen in `SHA256SUMS.txt` beim Release.

### Mit uv (Windows, macOS, Linux)

#### Claude Desktop

In `claude_desktop_config.json` eintragen. Unter Windows liegt die Datei in
`%APPDATA%\Claude\claude_desktop_config.json`, unter macOS in
`~/Library/Application Support/Claude/claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "edits": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/bassprofressor-lab/edits-adb-mcp", "edits-adb-mcp"]
    }
  }
}
```

Für einen lokalen Ordner statt GitHub schreibst du den Pfad hinter `--from`, z. B.
`"C:\\Users\\du\\edits-adb-mcp"`. Findet Claude Desktop `uvx` nicht, gib den vollen Pfad an, z. B.
`C:\\Users\\du\\.local\\bin\\uvx.exe`. Danach Claude Desktop neu starten.

#### Claude Code

```powershell
claude mcp add edits -- uvx --from git+https://github.com/bassprofressor-lab/edits-adb-mcp edits-adb-mcp
```

### Einstellungen (optional, als Umgebungsvariablen)

Beim Installer für Claude Desktop stellst du das in den Einstellungen der Erweiterung ein.

| Variable | Wofür | Standard |
|---|---|---|
| `EDITS_ADB` | Pfad zu `adb` | BlueStacks `HD-Adb.exe`, sonst `adb` aus dem PATH |
| `EDITS_SERIAL` | Gerät, z. B. `127.0.0.1:5555` | automatisch (bei mehreren Geräten das mit Edits) |
| `EDITS_EXPORT_DIR` | Zielordner für Exporte | `~/Videos/Edits-MCP` |

## Ausprobieren

Zum Beispiel so:

> Bau mir in Edits ein 15-Sekunden-Reel aus `C:\Videos\urlaub1.mp4` und `C:\Videos\urlaub2.mp4`, mit dem
> Text „Sommer 2026“ und lizenzfreier Musik. Nicht veröffentlichen, nur herunterladen und auf meinen PC
> kopieren.

Claude legt die Clips in die Galerie, baut das Projekt in Edits, exportiert es mit „Herunterladen“ und
kopiert das Video nach `~/Videos/Edits-MCP`.

## Werkzeuge

| Tool | Was es tut |
|---|---|
| `edits_status` | ADB-Verbindung, Gerät, Edits-Version |
| `edits_start` | Edits starten |
| `edits_screen` | Beschriftete Elemente mit Mittelpunkt auflisten |
| `edits_screenshot` | Screenshot (verkleinert, optional Ausschnitt) |
| `edits_wait_for` | Warten, bis ein Element erscheint oder verschwindet (z. B. Export fertig) |
| `edits_tap` | Element per Beschriftung antippen |
| `edits_tap_xy` | Punkt antippen (Gerätepixel) |
| `edits_swipe` | Wischen oder langsam ziehen (Zeitleiste, Text verschieben) |
| `edits_long_press_drag` | Gedrückt halten und ziehen |
| `edits_press_key` | Zurück, Home, Enter, Löschen, Tab, Escape |
| `edits_type_text` | Text ins aktive Feld tippen (nur ASCII) |
| `edits_push_media` | Dateien vom PC in die Galerie legen |
| `edits_list_exports` | Exporte von Edits auflisten |
| `edits_pull_export` | Export auf den PC kopieren |

## Grenzen und Tipps

- **Nur ASCII beim Tippen:** `adb input text` kann keine Umlaute, Emojis oder Zeilenumbrüche.
- **Textbearbeitung:** Solange in Edits ein Textfeld mit blinkendem Cursor offen ist, kann Android die
  Elementliste nicht lesen. Dann arbeitet Claude mit Screenshot und Koordinaten weiter oder bestätigt den Text
  zuerst mit „Fertig“.
- **Sprache:** Die Beschriftungen folgen der App-Sprache (deutsch: „Weiter“, englisch: „Next“). Claude liest sie
  über `edits_screen`, deshalb funktioniert beides.
- **App-Updates:** Wenn Meta die Oberfläche ändert, ändern sich Beschriftungen und Positionen. Der Server
  hat keine festen Koordinaten eingebaut; Claude liest jeweils den aktuellen Bildschirm.
- **Zeitleiste:** Ebene antippen, dann ihren Endgriff langsam ziehen (`edits_swipe` mit 800–1500 ms).

## Rechtliches

- Inoffizielles Projekt, **nicht mit Meta verbunden** und nicht von Meta unterstützt. „Edits“, „Instagram“ und
  „Facebook“ sind Marken von Meta Platforms, Inc.
- Der Server bedient die App so, wie es ein Mensch am Bildschirm täte. Meta untersagt in seinen
  Nutzungsbedingungen den automatisierten Zugriff auf seine Produkte ohne Erlaubnis. Nutzung auf eigenes
  Risiko. Zum Veröffentlichen und für Insights gibt es die offizielle
  [Instagram API](https://developers.facebook.com/docs/instagram-platform).
- Musik aus der Edits-Rubrik „Lizenzfrei“ ist für Meta-Plattformen freigegeben. Für andere Plattformen
  prüfe die Lizenz selbst.

## Entwicklung

```powershell
python tests/test_guard.py          # Offline-Tests für Sperre und Elementsuche
python tests/smoke_test.py          # Live-Test gegen ein verbundenes Gerät (nur lesende Tools)
```

Release bauen (Windows, braucht uv und Node.js): `python scripts/build_release.py` erzeugt in `dist/` die
`.mcpb`-Erweiterung, die eigenständige `.exe` und `SHA256SUMS.txt`.

## Lizenz

MIT, siehe [LICENSE](LICENSE).
