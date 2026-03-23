#!/usr/bin/env node

const net = require("node:net");
const path = require("node:path");
const { createRequire } = require("node:module");

const workspaceRoot = path.resolve(__dirname, "..");
const defaultSdkRoot = path.join(workspaceRoot, "anything-llm", "server");
const sdkRoot = process.env.MCP_SDK_ROOT || defaultSdkRoot;
const sdkRequire = createRequire(path.join(sdkRoot, "package.json"));

const { McpServer } = sdkRequire("@modelcontextprotocol/sdk/server/mcp.js");
const { StdioServerTransport } = sdkRequire("@modelcontextprotocol/sdk/server/stdio.js");
const z = sdkRequire("zod/v4");

const HOUDINI_HOST = process.env.HOUDINI_MCP_HOST || "127.0.0.1";
const HOUDINI_PORT = Number.parseInt(process.env.HOUDINI_MCP_PORT || "9876", 10);
const REQUEST_TIMEOUT_MS = Number.parseInt(process.env.HOUDINI_MCP_TIMEOUT_MS || "10000", 10);

function textResult(text, isError = false) {
  return {
    content: [{ type: "text", text }],
    isError
  };
}

function safeJsonParse(value, fallback = null) {
  try {
    return JSON.parse(value);
  } catch {
    return fallback;
  }
}

function formatResponse(response) {
  return JSON.stringify(response, null, 2);
}

function sendCommand(commandType, params = {}) {
  return new Promise((resolve) => {
    const socket = net.createConnection({
      host: HOUDINI_HOST,
      port: HOUDINI_PORT
    });

    let buffer = "";
    let settled = false;

    const finish = (response) => {
      if (settled) {
        return;
      }

      settled = true;
      socket.destroy();
      resolve(response);
    };

    socket.setTimeout(REQUEST_TIMEOUT_MS);

    socket.on("connect", () => {
      socket.write(JSON.stringify({ type: commandType, params }));
    });

    socket.on("data", (chunk) => {
      buffer += chunk.toString("utf8");

      try {
        const parsed = JSON.parse(buffer);
        finish(parsed);
      } catch {
        // Wait for more data.
      }
    });

    socket.on("timeout", () => {
      finish({
        status: "error",
        origin: "codex_mcp_timeout",
        message: `Timed out waiting for Houdini on ${HOUDINI_HOST}:${HOUDINI_PORT}.`
      });
    });

    socket.on("error", (error) => {
      finish({
        status: "error",
        origin: "codex_mcp_connection",
        message: `Could not reach Houdini on ${HOUDINI_HOST}:${HOUDINI_PORT}: ${error.message}`
      });
    });

    socket.on("end", () => {
      if (!settled) {
        finish(
          safeJsonParse(buffer, {
            status: "error",
            origin: "codex_mcp_protocol",
            message: "Houdini closed the connection before sending valid JSON."
          })
        );
      }
    });
  });
}

async function invokeHoudini(commandType, params = {}) {
  const response = await sendCommand(commandType, params);

  if (!response || typeof response !== "object") {
    return textResult("Received an invalid response from the Houdini bridge.", true);
  }

  if (response.status === "error") {
    const origin = response.origin ? ` (${response.origin})` : "";
    return textResult(`Houdini error${origin}: ${response.message || "Unknown error"}`, true);
  }

  return textResult(formatResponse(response.result ?? response));
}

const server = new McpServer({
  name: "houdini-codex-bridge",
  version: "0.1.0"
});

server.registerTool(
  "houdini_status",
  {
    description: "Check whether the Houdini TCP plug-in is reachable on the configured host and port.",
    inputSchema: {}
  },
  async () => {
    const response = await sendCommand("get_scene_info");

    if (response.status === "error") {
      return textResult(
        JSON.stringify(
          {
            reachable: false,
            host: HOUDINI_HOST,
            port: HOUDINI_PORT,
            error: response.message,
            origin: response.origin || "codex_mcp"
          },
          null,
          2
        ),
        true
      );
    }

    return textResult(
      JSON.stringify(
        {
          reachable: true,
          host: HOUDINI_HOST,
          port: HOUDINI_PORT,
          scene: response.result || null
        },
        null,
        2
      )
    );
  }
);

server.registerTool(
  "houdini_get_scene_info",
  {
    description: "Fetch high-level scene metadata from the Houdini plug-in.",
    inputSchema: {}
  },
  async () => invokeHoudini("get_scene_info")
);

server.registerTool(
  "houdini_get_node_info",
  {
    description: "Fetch detailed node metadata for a Houdini node path.",
    inputSchema: {
      path: z.string().describe("Absolute Houdini node path, e.g. /obj/geo1")
    }
  },
  async ({ path: nodePath }) => invokeHoudini("get_node_info", { path: nodePath })
);

server.registerTool(
  "houdini_create_node",
  {
    description: "Create a Houdini node under a parent path.",
    inputSchema: {
      nodeType: z.string().describe("Houdini node type, e.g. geo, box, camera"),
      parentPath: z.string().optional().describe("Parent path, default /obj"),
      name: z.string().optional().describe("Optional node name")
    }
  },
  async ({ nodeType, parentPath, name }) =>
    invokeHoudini("create_node", {
      node_type: nodeType,
      parent_path: parentPath || "/obj",
      ...(name ? { name } : {})
    })
);

server.registerTool(
  "houdini_modify_node",
  {
    description: "Rename or update parameters for an existing Houdini node.",
    inputSchema: {
      path: z.string().describe("Absolute Houdini node path"),
      name: z.string().optional().describe("Optional new node name"),
      position: z.array(z.number()).length(2).optional().describe("Optional network editor position [x, y]"),
      parametersJson: z
        .string()
        .optional()
        .describe("Optional JSON object string of parameter names to values")
    }
  },
  async ({ path: nodePath, name, position, parametersJson }) =>
    invokeHoudini("modify_node", {
      path: nodePath,
      ...(name ? { name } : {}),
      ...(position ? { position } : {}),
      ...(parametersJson ? { parameters: safeJsonParse(parametersJson, {}) } : {})
    })
);

server.registerTool(
  "houdini_delete_node",
  {
    description: "Delete a Houdini node by absolute path.",
    inputSchema: {
      path: z.string().describe("Absolute Houdini node path")
    }
  },
  async ({ path: nodePath }) => invokeHoudini("delete_node", { path: nodePath })
);

server.registerTool(
  "houdini_execute_python",
  {
    description: "Execute arbitrary Python in Houdini's hou environment.",
    inputSchema: {
      code: z.string().describe("Python source to execute inside Houdini")
    }
  },
  async ({ code }) => invokeHoudini("execute_code", { code })
);

server.registerTool(
  "houdini_render_single_view",
  {
    description: "Render a single view through the Houdini plug-in render helper.",
    inputSchema: {
      renderPath: z.string().optional().describe("Output directory on the local machine"),
      renderEngine: z.string().optional().describe("Render engine, e.g. opengl or karma"),
      karmaEngine: z.string().optional().describe("Karma backend, e.g. cpu or xpu"),
      orthographic: z.boolean().optional().describe("Render in orthographic mode"),
      rotationJson: z
        .string()
        .optional()
        .describe("Optional JSON array string for [x, y, z] rotation")
    }
  },
  async ({ renderPath, renderEngine, karmaEngine, orthographic, rotationJson }) =>
    invokeHoudini("render_single_view", {
      ...(renderPath ? { render_path: renderPath } : {}),
      ...(renderEngine ? { render_engine: renderEngine } : {}),
      ...(karmaEngine ? { karma_engine: karmaEngine } : {}),
      ...(typeof orthographic === "boolean" ? { orthographic } : {}),
      ...(rotationJson ? { rotation: safeJsonParse(rotationJson, [0, 90, 0]) } : {})
    })
);

server.registerTool(
  "houdini_send_raw_command",
  {
    description: "Send a raw JSON command type and params payload to the Houdini TCP plug-in.",
    inputSchema: {
      commandType: z.string().describe("Exact Houdini plug-in command type"),
      paramsJson: z.string().optional().describe("Optional JSON object string for params")
    }
  },
  async ({ commandType, paramsJson }) => invokeHoudini(commandType, safeJsonParse(paramsJson || "{}", {}))
);

async function main() {
  const transport = new StdioServerTransport();
  await server.connect(transport);
}

main().catch((error) => {
  console.error("houdini-codex-bridge failed to start:", error);
  process.exit(1);
});
