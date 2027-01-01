"""Repeated lookups share one restricted upstream session that ends with the server."""

import asyncio
import json
import os
import sys
from pathlib import Path

import pytest
from mcp import Client, StdioServerParameters
from mcp.server import MCPServer
from mcp.types import CallToolResult, TextContent

from comfy_opt import lookups

# Synthetic stand-in for the pinned package. Like it, node definitions are memoized until
# refresh is requested, and it records how it started.
UPSTREAM = """
import json, os, sys
from pathlib import Path
from mcp.server import MCPServer

state = Path(sys.argv[1])
log = state / "log.jsonl"
allowed = [k for k in os.environ if k.startswith("COMFYUI_MCP_TOOL_")]
with log.open("a") as out:
    out.write(json.dumps({"start": os.getpid(), **{k: os.environ[k] for k in allowed}}) + "\\n")

server = MCPServer("upstream", log_level="WARNING")
memo = {}


@server.tool()
def create_workflow(action: str, node_type: str, verbose: bool = False, refresh: bool = False):
    if refresh or not memo:
        memo.update(json.loads((state / "nodes.json").read_text()))
    return json.dumps({k: v for k, v in memo.items() if node_type.lower() in k.lower()})


@server.tool()
def list_local_models(action: str, model_type: str = "checkpoints"):
    return (state / "models.txt").read_text()


server.run()
"""


def _text(result: CallToolResult) -> str:
    block = result.content[0]
    assert isinstance(block, TextContent)
    return block.text


@pytest.fixture
def upstream(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    state = tmp_path / "upstream"
    state.mkdir()
    script = tmp_path / "upstream.py"
    script.write_text(UPSTREAM)
    monkeypatch.setenv("COMFYUI_URL", "http://127.0.0.1:1")
    pinned = lookups._upstream()
    fake = StdioServerParameters(
        command=sys.executable, args=[str(script), str(state)], env=pinned.env
    )
    monkeypatch.setattr(lookups, "_upstream", lambda: fake)
    return state


def _definition(choice: str) -> str:
    return json.dumps({"KSampler": {"input": {"required": {"scheduler": [[choice]]}}}})


def _log(state: Path) -> list[dict[str, object]]:
    return [json.loads(line) for line in (state / "log.jsonl").read_text().splitlines()]


def test_repeated_reads_share_one_restricted_upstream_and_see_updated_definitions(
    upstream: Path,
) -> None:
    nodes = upstream / "nodes.json"
    nodes.write_text(_definition("normal"))
    (upstream / "models.txt").write_text("## checkpoints (1)\n- a.safetensors\n")

    async def scenario() -> None:
        async with Client(lookups.server) as client:
            sampler = {"node_type": "KSampler", "verbose": True}
            assert (await client.list_tools()).tools
            assert not (upstream / "log.jsonl").exists()
            first = _text(await client.call_tool("node_info", sampler))
            nodes.write_text(_definition("karras"))
            second = _text(await client.call_tool("node_info", sampler))
            assert "a.safetensors" in _text(await client.call_tool("list_local_models", {}))
            (upstream / "models.txt").write_text("## checkpoints (1)\n- b.safetensors\n")
            models = _text(await client.call_tool("list_local_models", {}))
            assert "normal" in first and "karras" in second
            assert "b.safetensors" in models

    asyncio.run(scenario())
    log = _log(upstream)
    starts = [row for row in log if "start" in row]
    assert len(starts) == 1
    assert set(str(starts[0]["COMFYUI_MCP_TOOL_ALLOW"]).split(",")) == {
        "create_workflow",
        "list_local_models",
        "list_packs",
    }
    assert set(str(starts[0]["COMFYUI_MCP_TOOL_ACTION_ALLOW"]).split(",")) == {
        "create_workflow:node_info",
        "list_local_models:list",
        "list_packs:list",
        "list_packs:skill_list",
        "list_packs:skill_read",
        "list_packs:read_manifest",
    }

    pid = starts[0]["start"]
    assert isinstance(pid, int)
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)


def test_empty_listing_does_not_suggest_unavailable_discovery(upstream: Path) -> None:
    (upstream / "models.txt").write_text(
        'No models in "loras" — ComfyUI answered for that category and it is empty.\n\n'
        "That is a fact about ONE folder, not about this install. This server also "
        "registers: clip_vision, loras.\n\n"
        "Run list_local_models with NO model_type to list every registered category."
    )

    async def scenario() -> str:
        async with Client(lookups.server) as client:
            return _text(await client.call_tool("list_local_models", {"folder": "loras"}))

    text = asyncio.run(scenario())

    assert "loras" in text and "No models" in text
    assert "clip_vision" not in text and "NO model_type" not in text
    assert "node_info" in text


def test_failed_start_and_cancelled_read_leave_tools_available(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = MCPServer("upstream")
    started = asyncio.Event()
    cancelled = asyncio.Event()

    @fake.tool()
    async def list_local_models(action: str, model_type: str) -> str:
        if model_type == "loras":
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.set()
        return model_type

    async def scenario() -> None:
        missing = StdioServerParameters(command=str(tmp_path / "missing"))
        monkeypatch.setattr(lookups, "_upstream", lambda: missing)
        async with asyncio.timeout(10), Client(lookups.server) as client:
            assert (await client.call_tool("list_local_models")).is_error
            monkeypatch.setattr(lookups, "_upstream", lambda: fake)
            task = asyncio.create_task(client.call_tool("list_local_models", {"folder": "loras"}))
            await started.wait()
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            await cancelled.wait()
            assert _text(await client.call_tool("list_local_models")) == "checkpoints"

    asyncio.run(scenario())


def test_dynamic_resolution_is_session_local_and_refreshable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = []

    async def lookup(tool: str, action: str, **options: object) -> CallToolResult:
        node = {"name": "Choice", "input_required": {"mode": "COMFY_DYNAMICCOMBO_V3"}}
        return CallToolResult(
            content=[TextContent(type="text", text=json.dumps({"nodes": [node]}))]
        )

    async def detail(session: lookups.Session, tool: str, **options: str) -> dict[str, object]:
        calls.append(options)
        return {
            "id": "Choice",
            "inputs": [
                {
                    "name": "mode",
                    "type": "COMFY_DYNAMICCOMBO_V3",
                    "selection_keys": ["fast"],
                    "dynamic_options": [
                        {
                            "key": "fast",
                            "inputs": [{"name": "mode.rate", "type": "INT", "required": True}],
                        }
                    ],
                }
            ],
        }

    monkeypatch.setattr(lookups, "_lookup", lookup)
    monkeypatch.setattr(lookups, "_official", detail)

    async def scenario() -> None:
        args = {"node_type": "choice"}
        async with Client(lookups.server) as client:
            first = json.loads(_text(await client.call_tool("node_info", args)))
            assert first["unresolved"] == ["mode"] and "mode.rate" not in first["inputs"]
            selected = args | {"selection": {"mode": "fast"}}
            second = json.loads(_text(await client.call_tool("node_info", selected)))
            assert second["inputs"]["mode.rate"] == {"type": "INT", "required": True}
            assert len(calls) == 1
            await client.call_tool("node_info", args | {"refresh": True})
        async with Client(lookups.server) as client:
            await client.call_tool("node_info", args)

    asyncio.run(scenario())
    assert len(calls) == 3


def test_unsupported_writer_names_managed_route(monkeypatch: pytest.MonkeyPatch) -> None:
    async def lookup(tool: str, action: str, **options: object) -> CallToolResult:
        node = {
            "name": "OtherWriter",
            "input_required": {"filename_prefix": "STRING"},
            "description": "<div>description</div>" * 1000,
        }
        return CallToolResult(
            content=[TextContent(type="text", text=json.dumps({"nodes": [node]}))]
        )

    monkeypatch.setattr(lookups, "_lookup", lookup)

    async def scenario() -> str:
        async with Client(lookups.server) as client:
            return _text(await client.call_tool("node_info", {"node_type": "otherwriter"}))

    answer = asyncio.run(scenario())
    assert len(answer) < 900
    node = json.loads(answer)
    assert node["name"] == "OtherWriter"
    assert "Unsupported" in node["managed"]["output"]
    assert node["managed"]["SaveVideo"]["format.codec"] == "h264"


def test_gallery_requires_installed_data_even_after_success(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from mcp.server.mcpserver.exceptions import ToolError

    from comfy_opt.gallery import seed

    monkeypatch.setenv("COMFY_OPT_TEMPLATES", str(tmp_path))
    home = tmp_path / "cache"
    index = tmp_path / "index.json"
    index.write_text("[{}]")
    os.utime(index, (1, 1))
    assert seed(home).stat().st_mtime > 1
    index.write_text('{"error":"missing"}')
    with pytest.raises(ToolError):
        seed(home)
    for name in ("../index", "api_remote", "missing", "-h", "nested/file"):
        with pytest.raises(ToolError):
            seed(home, name)


def test_guides_read_only_listed_references_and_reuse_directory(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    actions = []

    async def lookup(tool: str, action: str, **options: object) -> CallToolResult:
        assert tool == "list_packs"
        actions.append(action)
        replies = {
            "skill_list": json.dumps(
                {
                    "skills": [
                        {"name": "color-correction", "description": "tone"},
                        {"name": "installer-packs", "description": "tone"},
                    ]
                }
            ),
            "list": json.dumps(
                {"packs": [{"name": "demo", "description": "tone", "has_manifest": True}]}
            ),
            "skill_read": "text" * 1000,
            "read_manifest": "demo requirements",
        }
        return CallToolResult(content=[TextContent(type="text", text=replies[action])])

    monkeypatch.setattr(lookups, "_lookup", lookup)

    async def scenario() -> None:
        async with Client(lookups.server) as client:
            matches = _text(await client.call_tool("read_guide", {"topic": "tone"}))
            assert "skill:color-correction" in matches and "pack:demo" in matches
            assert "installer" not in matches
            await client.call_tool("read_guide", {"topic": "skill:installer-packs"})
            guide = _text(await client.call_tool("read_guide", {"topic": "skill:color-correction"}))
            assert json.loads(guide)["next_offset"] == 3500
            assert "demo requirements" in _text(
                await client.call_tool("read_guide", {"topic": "pack:demo"})
            )

    asyncio.run(scenario())
    assert actions == ["skill_list", "list", "skill_read", "read_manifest"]
