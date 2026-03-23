import io
import json
import os
import socket
import traceback
from contextlib import redirect_stderr, redirect_stdout

import hou


class HoudiniCodexServer:
    def __init__(self, host="127.0.0.1", port=None):
        self.host = host
        self.port = int(port or os.getenv("HOUDINI_MCP_PORT", "9876"))
        self.running = False
        self.socket = None
        self.client = None
        self.buffer = b""
        self._callback = self._process_server

    def start(self):
        if self.running:
            return

        self.running = True
        self.socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.socket.bind((self.host, self.port))
        self.socket.listen(1)
        self.socket.setblocking(False)
        hou.ui.addEventLoopCallback(self._callback)
        print(f"Houdini Codex MCP server started on {self.host}:{self.port}")

    def stop(self):
        if not self.running:
            return

        self.running = False

        try:
            hou.ui.removeEventLoopCallback(self._callback)
        except Exception:
            pass

        if self.client:
            try:
                self.client.close()
            except Exception:
                pass

        if self.socket:
            try:
                self.socket.close()
            except Exception:
                pass

        self.client = None
        self.socket = None
        self.buffer = b""
        print("Houdini Codex MCP server stopped")

    def _disconnect_client(self):
        if self.client:
            try:
                self.client.close()
            except Exception:
                pass

        self.client = None
        self.buffer = b""

    def _process_server(self):
        if not self.running:
            return

        try:
            if self.client is None and self.socket is not None:
                try:
                    self.client, _address = self.socket.accept()
                    self.client.setblocking(False)
                    self.buffer = b""
                except BlockingIOError:
                    pass

            if self.client is None:
                return

            try:
                data = self.client.recv(65536)
            except BlockingIOError:
                return

            if not data:
                self._disconnect_client()
                return

            self.buffer += data

            try:
                command = json.loads(self.buffer.decode("utf-8"))
            except json.JSONDecodeError:
                return

            self.buffer = b""
            response = self.execute_command(command)
            self.client.sendall(json.dumps(response).encode("utf-8"))
        except Exception as error:
            traceback.print_exc()

            try:
                if self.client:
                    self.client.sendall(
                        json.dumps({"status": "error", "message": str(error)}).encode("utf-8")
                    )
            except Exception:
                pass

            self._disconnect_client()

    def execute_command(self, command):
        try:
            return self._execute_command_internal(command)
        except Exception as error:
            traceback.print_exc()
            return {"status": "error", "message": str(error)}

    def _execute_command_internal(self, command):
        command_type = command.get("type")
        params = command.get("params", {})
        handlers = {
            "get_scene_info": self.get_scene_info,
            "get_node_info": self.get_node_info,
            "create_node": self.create_node,
            "modify_node": self.modify_node,
            "delete_node": self.delete_node,
            "execute_code": self.execute_code,
            "render_single_view": self.render_single_view,
        }

        handler = handlers.get(command_type)
        if handler is None:
            return {"status": "error", "message": f"Unknown command type: {command_type}"}

        result = handler(**params)
        return {"status": "success", "result": result}

    def get_scene_info(self):
        hip_path = hou.hipFile.name() or ""
        root = hou.node("/")
        top_nodes = []

        for context_name in ("obj", "mat", "out", "stage"):
            context = root.node(context_name)
            if context is None:
                continue

            for node in context.children():
                if len(top_nodes) >= 16:
                    break

                top_nodes.append(
                    {
                        "name": node.name(),
                        "path": node.path(),
                        "type": node.type().name(),
                        "category": context_name,
                    }
                )

        return {
            "name": os.path.basename(hip_path) if hip_path else "Untitled",
            "filepath": hip_path,
            "version": hou.applicationVersionString(),
            "fps": hou.fps(),
            "frame_range": list(hou.playbar.frameRange()),
            "node_count": len(root.allSubChildren()),
            "nodes": top_nodes,
        }

    def get_node_info(self, path):
        node = hou.node(path)
        if node is None:
            raise ValueError(f"Node not found: {path}")

        info = {
            "name": node.name(),
            "path": node.path(),
            "type": node.type().name(),
            "category": node.type().category().name(),
            "position": [float(node.position()[0]), float(node.position()[1])],
            "parameters": [],
            "inputs": [],
            "outputs": [],
        }

        for parm in node.parms()[:24]:
            try:
                raw_value = parm.rawValue()
            except Exception:
                raw_value = None

            try:
                value = parm.eval()
            except Exception:
                value = raw_value

            try:
                label = parm.parmTemplate().label()
            except Exception:
                label = parm.name()

            info["parameters"].append(
                {
                    "name": parm.name(),
                    "label": label,
                    "value": value,
                    "raw_value": raw_value,
                }
            )

        for index, input_node in enumerate(node.inputs()):
            if input_node is None:
                continue

            info["inputs"].append(
                {"index": index, "name": input_node.name(), "path": input_node.path(), "type": input_node.type().name()}
            )

        for output_index, connection in enumerate(node.outputConnections()):
            output_node = connection.outputNode()
            info["outputs"].append(
                {
                    "index": output_index,
                    "name": output_node.name(),
                    "path": output_node.path(),
                    "type": output_node.type().name(),
                    "input_index": connection.inputIndex(),
                }
            )

        return info

    def create_node(self, node_type, parent_path="/obj", name=None, position=None, parameters=None):
        parent = hou.node(parent_path)
        if parent is None:
            raise ValueError(f"Parent path not found: {parent_path}")

        node = parent.createNode(node_type, node_name=name)

        if position and len(position) >= 2:
          node.setPosition(hou.Vector2(float(position[0]), float(position[1])))

        if isinstance(parameters, dict):
            for parm_name, parm_value in parameters.items():
                parm = node.parm(parm_name)
                if parm is not None:
                    parm.set(parm_value)

        return {
            "name": node.name(),
            "path": node.path(),
            "type": node.type().name(),
            "position": [float(node.position()[0]), float(node.position()[1])],
        }

    def modify_node(self, path, parameters=None, position=None, name=None):
        node = hou.node(path)
        if node is None:
            raise ValueError(f"Node not found: {path}")

        changes = []
        if name and name != node.name():
            old_name = node.name()
            node.setName(name, unique_name=True)
            changes.append(f"renamed {old_name} -> {node.name()}")

        if position and len(position) >= 2:
            node.setPosition(hou.Vector2(float(position[0]), float(position[1])))
            changes.append(f"position -> {position}")

        if isinstance(parameters, dict):
            for parm_name, parm_value in parameters.items():
                parm = node.parm(parm_name)
                if parm is None:
                    continue

                parm.set(parm_value)
                changes.append(f"{parm_name} -> {parm_value}")

        return {"path": node.path(), "changes": changes}

    def delete_node(self, path):
        node = hou.node(path)
        if node is None:
            raise ValueError(f"Node not found: {path}")

        deleted = {"name": node.name(), "path": node.path()}
        node.destroy()
        return deleted

    def execute_code(self, code):
        stdout_capture = io.StringIO()
        stderr_capture = io.StringIO()
        namespace = {"hou": hou, "json": json, "os": os}

        with redirect_stdout(stdout_capture), redirect_stderr(stderr_capture):
            exec(code, namespace)

        return {
            "executed": True,
            "stdout": stdout_capture.getvalue(),
            "stderr": stderr_capture.getvalue(),
        }

    def render_single_view(
        self,
        render_path=None,
        render_engine="opengl",
        karma_engine="cpu",
        orthographic=False,
        rotation=None,
    ):
        return {
            "implemented": False,
            "message": "render_single_view is not implemented in the lean Codex plug-in yet.",
            "render_path": render_path,
            "render_engine": render_engine,
            "karma_engine": karma_engine,
            "orthographic": orthographic,
            "rotation": rotation,
        }
