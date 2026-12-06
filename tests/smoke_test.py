"""Live smoke test: starts the server over stdio like Claude does and calls the read-only tools.

Needs a running device with ADB. Usage:
  python tests/smoke_test.py                      # server from this checkout (python -m edits_adb_mcp)
  python tests/smoke_test.py --screenshot shot.jpg
  python tests/smoke_test.py --command uvx --from . edits-adb-mcp
"""
import argparse
import asyncio
import os
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parents[1]


def text_of(result) -> str:
    return "\n".join(c.text for c in result.content if getattr(c, "type", "") == "text")


async def main(args) -> int:
    if args.command:
        # Test the installed server as it is: no PYTHONPATH pointing at this checkout.
        env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
        params = StdioServerParameters(command=args.command[0], args=args.command[1:], env=env, cwd=str(ROOT))
    else:
        env = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
        params = StdioServerParameters(command=sys.executable, args=["-m", "edits_adb_mcp"], env=env, cwd=str(ROOT))
    failures = 0
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            init = await session.initialize()
            print(f"server: {init.serverInfo.name}, instructions: {len(init.instructions or '')} chars")
            tools = await session.list_tools()
            print("tools:", ", ".join(t.name for t in tools.tools))
            prompts = await session.list_prompts()
            print("prompts:", ", ".join(p.name for p in prompts.prompts))

            for name, arguments in (("edits_status", {}), ("edits_screen", {}), ("edits_list_exports", {})):
                result = await session.call_tool(name, arguments)
                failures += bool(result.isError)
                body = text_of(result)
                print(f"\n== {name} {'ERROR' if result.isError else 'ok'}\n" + "\n".join(body.splitlines()[:15]))

            result = await session.call_tool("edits_screenshot", {"max_width": 960})
            failures += bool(result.isError)
            images = [c for c in result.content if c.type == "image"]
            print(f"\n== edits_screenshot {'ERROR' if result.isError else 'ok'}: {len(images)} image(s); {text_of(result)}")
            if images and args.screenshot:
                import base64
                Path(args.screenshot).write_bytes(base64.b64decode(images[0].data))
                print(f"saved {args.screenshot}")

            result = await session.call_tool("edits_tap", {"label": "Instagram"})
            print(f"\n== edits_tap 'Instagram' -> isError={result.isError}: {text_of(result)[:160]}")
    print(f"\n{failures} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--screenshot")
    parser.add_argument("--command", nargs=argparse.REMAINDER)
    sys.exit(asyncio.run(main(parser.parse_args())))
