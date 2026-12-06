"""Entry point for the standalone Windows executable built with PyInstaller."""
import os
import sys
import traceback

from edits_adb_mcp.server import main

if __name__ == "__main__":
    code = 0
    try:
        main()
    except KeyboardInterrupt:
        pass
    except BaseException:  # noqa: BLE001 - report anything, then exit non-zero
        traceback.print_exc(file=sys.stderr)
        code = 1
    # The stdio transport has already closed stdout; normal interpreter shutdown would try to flush
    # it again and print "I/O operation on closed file". Leave without that teardown.
    sys.stderr.flush()
    os._exit(code)
