# Houdini Codex MCP Bridge

Local MCP bridge for Codex that forwards tool calls to a Houdini-side TCP plug-in on `localhost:9876`.

## What this is

- Codex-facing server: `server.cjs`
- Houdini-facing protocol: plain JSON over TCP
- Expected Houdini plug-in commands:
  - `get_scene_info`
  - `get_node_info`
  - `create_node`
  - `modify_node`
  - `delete_node`
  - `execute_code`
  - `render_single_view`

## Runtime assumptions

- Node 20+ is available.
- The MCP SDK is resolved from:
  - `/Users/paulcooper/Documents/Codex Master Folder/anything-llm/server`
- Houdini must be running with a compatible plug-in listening on:
  - `127.0.0.1:9876`

You can override defaults with environment variables:

- `MCP_SDK_ROOT`
- `HOUDINI_MCP_HOST`
- `HOUDINI_MCP_PORT`
- `HOUDINI_MCP_TIMEOUT_MS`

## Manual run

```bash
node "/Users/paulcooper/Documents/Codex Master Folder/houdini-codex-mcp/server.cjs"
```

## Codex registration

Use Codex's native MCP registration:

```bash
codex mcp add houdini -- \
  node "/Users/paulcooper/Documents/Codex Master Folder/houdini-codex-mcp/server.cjs"
```

After registration, verify with:

```bash
codex mcp list
```

## Current blockers on this machine

- Houdini is not installed under `/Applications`.
- No Houdini user scripts directory was found under `~/Documents`.
- `uv` is not installed, so the third-party Python/Claude bridge is not the right path here.

That is why this bridge is implemented as a lean Node server for Codex instead.
