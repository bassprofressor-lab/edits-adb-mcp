"""Build the Windows release files into dist/:

  edits-adb-mcp-<version>-windows-x64.mcpb   Claude Desktop extension (double-click to install)
  edits-adb-mcp-<version>-windows-x64.exe    standalone server for Claude Code and other MCP clients
  SHA256SUMS.txt

Needs Windows, uv and Node.js (for npx). Run from anywhere: python scripts/build_release.py
"""
import hashlib
import json
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build"
DIST = ROOT / "dist"
MCPB_CLI = "@anthropic-ai/mcpb@2.1.2"


def run(*cmd) -> None:
    print("+", " ".join(map(str, cmd)), flush=True)
    subprocess.run([str(c) for c in cmd], check=True)


def main() -> None:
    if sys.platform != "win32":
        sys.exit("The Windows release has to be built on Windows.")
    npx = shutil.which("npx") or sys.exit("npx not found: install Node.js.")
    uv = shutil.which("uv") or sys.exit("uv not found: https://docs.astral.sh/uv/")
    version = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["project"]["version"]

    # 1. Standalone exe (Python 3.13 in an isolated build venv; no UPX, fewer antivirus false alarms)
    py = BUILD / ".venv" / "Scripts" / "python.exe"
    if not py.exists():
        run(uv, "venv", "--python", "3.13", BUILD / ".venv")
    run(uv, "pip", "install", "--python", py, "--reinstall-package", "edits-adb-mcp", ROOT, "pyinstaller")
    run(py, "-m", "PyInstaller", "--noconfirm", "--clean", "--onefile", "--console", "--noupx",
        "--name", "edits-adb-mcp", "--distpath", BUILD / "dist", "--workpath", BUILD / "work",
        "--specpath", BUILD, ROOT / "packaging" / "pyinstaller_entry.py")
    exe = BUILD / "dist" / "edits-adb-mcp.exe"

    # 2. Claude Desktop extension
    stage = BUILD / "mcpb"
    shutil.rmtree(stage, ignore_errors=True)
    (stage / "server").mkdir(parents=True)
    manifest = json.loads((ROOT / "packaging" / "manifest.json").read_text("utf-8"))
    manifest["version"] = version
    (stage / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", "utf-8")
    shutil.copy2(ROOT / "packaging" / "icon.png", stage / "icon.png")
    shutil.copy2(ROOT / "LICENSE", stage / "LICENSE")
    shutil.copy2(exe, stage / "server" / exe.name)

    DIST.mkdir(exist_ok=True)
    mcpb = DIST / f"edits-adb-mcp-{version}-windows-x64.mcpb"
    exe_out = DIST / f"edits-adb-mcp-{version}-windows-x64.exe"
    run(npx, "-y", MCPB_CLI, "validate", stage / "manifest.json")
    run(npx, "-y", MCPB_CLI, "pack", stage, mcpb)
    shutil.copy2(exe, exe_out)

    # 3. Checksums
    sums = "".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n" for p in (mcpb, exe_out))
    # LF line endings, so that `sha256sum -c SHA256SUMS.txt` works
    (DIST / "SHA256SUMS.txt").write_text(sums, "utf-8", newline="\n")
    print("\n" + sums)


if __name__ == "__main__":
    main()
