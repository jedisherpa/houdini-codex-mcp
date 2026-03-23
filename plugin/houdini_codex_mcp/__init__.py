import hou

from .server import HoudiniCodexServer


def start_server():
    existing = getattr(hou.session, "houdini_codex_mcp_server", None)

    if existing is not None and getattr(existing, "running", False):
        print("Houdini Codex MCP server is already running.")
        return existing

    server = HoudiniCodexServer()
    server.start()
    hou.session.houdini_codex_mcp_server = server
    return server


def stop_server():
    existing = getattr(hou.session, "houdini_codex_mcp_server", None)

    if existing is None:
        print("Houdini Codex MCP server is not running.")
        return

    existing.stop()
    hou.session.houdini_codex_mcp_server = None

