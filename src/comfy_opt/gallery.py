"""Local gallery snapshots for the pinned Comfy MCP and CLI."""

import json
import os
import re
from pathlib import Path
from urllib.parse import urlsplit

from mcp import StdioServerParameters
from mcp.server.mcpserver.exceptions import ToolError


def resource_env(url: str) -> dict[str, str]:
    env = {"COMFYUI_URL": url}
    tools = ["node_info", "list_local_models", "read_guide"]
    exe = Path(os.getenv("COMFY_OPT_COMFY_MCP", ""))
    source = Path(os.getenv("COMFY_OPT_TEMPLATES", ""))
    if (
        exe.is_absolute()
        and exe.is_file()
        and os.access(exe, os.X_OK)
        and os.access(exe.with_name("comfy"), os.X_OK)
        and re.fullmatch(r"http://(?:localhost|127\.0\.0\.1|\[::1\]):[0-9]+/?", url)
    ):
        env["COMFY_OPT_COMFY_MCP"] = str(exe)
        if source.is_absolute() and (source / "index.json").is_file():
            env["COMFY_OPT_TEMPLATES"] = str(source)
            tools.extend(["search_templates", "inspect_template"])
    env["COMFY_OPT_RESOURCE_TOOLS"] = ",".join(tools)
    return env


def official(home: Path) -> StdioServerParameters:
    exe = os.environ.get("COMFY_OPT_COMFY_MCP")
    url = os.environ["COMFYUI_URL"]
    if not exe or "COMFY_OPT_COMFY_MCP" not in resource_env(url):
        raise ToolError("Local schema detail unavailable.")
    return StdioServerParameters(
        command=exe,
        cwd=str(home),
        env={
            "COMFY_LOCAL_URL": url,
            "COMFY_BIN": str(Path(exe).with_name("comfy")),
            "HOME": str(home),
            "COMFY_CACHE_DIR": str(home),
            "COMFY_NO_TELEMETRY": "1",
            "DO_NOT_TRACK": "1",
            "COMFY_KNOWLEDGE_DISABLE": "1",
            "HTTP_PROXY": "http://127.0.0.1:1",
            "HTTPS_PROXY": "http://127.0.0.1:1",
            "NO_PROXY": str(urlsplit(url).hostname),
        },
    )


def seed(home: Path, name: str | None = None) -> Path:
    """The CLI can fetch on a cache miss or expiry. Refresh only from installed files."""
    if name is not None and (
        not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,160}", name)
        or name.startswith("api_")
        or name == "index"
    ):
        raise ToolError("Use a local template name returned by search_templates.")
    source = Path(os.getenv("COMFY_OPT_TEMPLATES", ""))
    filename = f"{name}.json" if name else "index.json"
    path = source / filename
    target = home / "gallery"
    if name:
        target /= "templates"
    try:
        if not source.is_absolute() or path.is_symlink():
            raise ValueError
        raw = path.read_bytes()
        data = json.loads(raw)
        if not data or not isinstance(data, dict if name else list):
            raise ValueError
        target.mkdir(parents=True, exist_ok=True)
        staged = target / "pending"
        staged.write_bytes(raw)
        staged.replace(target / filename)
    except (OSError, ValueError) as exc:
        raise ToolError("Installed gallery data unavailable. No online fallback.") from exc
    return target / filename
