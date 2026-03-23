import os
import sys
import traceback


PLUGIN_ROOT = os.path.expanduser(
    "/Users/paulcooper/Documents/Codex Master Folder/houdini-codex-mcp/plugin"
)

if PLUGIN_ROOT not in sys.path:
    sys.path.insert(0, PLUGIN_ROOT)

try:
    import houdini_codex_mcp

    houdini_codex_mcp.start_server()
    print("Houdini Codex MCP startup hook loaded.")
except Exception:
    print("Failed to start Houdini Codex MCP plugin:")
    traceback.print_exc()
