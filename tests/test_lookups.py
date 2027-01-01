"""Repeated lookups share one restricted upstream session that ends with the server."""

import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any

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


def test_compact_output_status_matches_validation(monkeypatch: pytest.MonkeyPatch) -> None:
    from comfy_opt.validate import writer_problem

    definitions = {
        name: {"output_node": True}
        for name in ("VideoTrim", "VideoCrop", "PreviewAny", "PreviewImage")
    }
    definitions["SaveSettings"] = {"output_node": False}
    reads: list[str] = []

    async def lookup(tool: str, action: str, **options: object) -> CallToolResult:
        name = str(options["node_type"])
        if options["verbose"]:
            assert options["refresh"] is False
            reads.append(name)
            payload: dict[str, object] = {name: definitions[name]}
        else:
            payload = {"nodes": [{"name": name}]}
        return CallToolResult(content=[TextContent(type="text", text=json.dumps(payload))])

    monkeypatch.setattr(lookups, "_lookup", lookup)

    async def scenario() -> None:
        async with Client(lookups.server) as client:
            for name, definition in definitions.items():
                problem = writer_problem({"class_type": name, "inputs": {}}, definition)
                for _ in range(2):
                    result = await client.call_tool("node_info", {"node_type": name})
                    assert ("Managed validation rejects this node" in _text(result)) == bool(
                        problem
                    )

    asyncio.run(scenario())
    assert reads == list(definitions)


def test_dynamic_choices_report_partial_results_and_expand_verbose() -> None:
    from comfy_opt.node_details import active_inputs

    values = [str(i) for i in range(40)]
    child = {
        "name": "mode.color",
        "type": "COMBO",
        "choices": values[:20],
        "choices_total": 40,
        "choices_truncated": True,
    }
    mode = {
        "name": "mode",
        "type": "COMFY_DYNAMICCOMBO_V3",
        "selection_keys": values,
        "dynamic_options": [{"key": "39", "inputs": [child]}],
    }
    node = {"id": "Custom", "inputs": [mode, {"name": "other", "type": "COMBO", "choices": values}]}
    selection = {"mode": "39"}
    compact = active_inputs(node, selection)["inputs"]
    for key in ("mode", "mode.color", "other"):
        assert compact[key]["total"] == 40 and compact[key]["truncated"]
        assert "verbose" in compact[key]["hint"]
    options = [{"key": "39", "inputs": {"optional": {"color": [values]}}}]
    raw = {"required": {"mode": ["COMFY_DYNAMICCOMBO_V3", {"options": options}]}}
    expanded = active_inputs(node, selection, verbose=True, schema=raw)["inputs"]
    for field in expanded.values():
        assert field["choices"] == values and "truncated" not in field
    partial = active_inputs(node, selection, verbose=True)["inputs"]["mode.color"]
    assert partial["truncated"] and "unavailable" in partial["hint"]


def test_template_search_preserves_provider_explanations(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("COMFY_OPT_TEMPLATES", str(tmp_path))
    (tmp_path / "index.json").write_text("[{}]")
    cases: dict[str, dict[str, object]] = {
        "miss": {"unmatched_query_words": ["miss"], "hint": "Reword miss."},
        "filtered": {"excluded_api_matches": 2, "hint": "Only API matches."},
    }
    kept = ("unmatched_query_words", "excluded_api_matches")

    async def search(session: lookups.Session, tool: str, **options: object) -> dict[str, object]:
        return {"rows": [], **cases[str(options["query"])]}

    monkeypatch.setattr(lookups, "_official", search)
    server = MCPServer("gallery", lifespan=lookups._lifespan)
    server.tool()(lookups.search_templates)

    async def scenario() -> None:
        async with Client(server) as client:
            for query, expected in cases.items():
                answer = json.loads(
                    _text(await client.call_tool("search_templates", {"query": query}))
                )
                assert answer["gallery_examples"] == []
                assert all(answer[k] == v for k, v in expected.items() if k in kept)
                # The provider's generic retry advice is replaced by what the search covered.
                assert "hint" not in answer and "Reword" not in json.dumps(answer)
                assert "does not show the operation is unsupported" in answer["scope"]
                assert ("unmatched words removed" in answer["scope"]) == (query == "miss")

    asyncio.run(scenario())


async def _call(tool: str, arguments: dict[str, Any]) -> CallToolResult:
    async with Client(lookups.server) as client:
        return await client.call_tool(tool, arguments)


def test_compact_answers_add_bounds_choices_and_match_types(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    full = {
        "output_node": False,
        "output_matchtypes": ["input_type"],
        "input": {
            "required": {
                "image": [
                    "COMFY_MATCHTYPE_V3",
                    {"template": {"template_id": "input_type", "allowed_types": "IMAGE,MASK"}},
                ],
                "sigma": ["FLOAT", {"default": 1.0, "min": 0.1, "max": 10.0, "step": 0.1}],
                "mode": [["a", "b"]],
                "text": ["STRING", {"multiline": True}],
            }
        },
    }

    async def lookup(tool: str, action: str, **options: object) -> CallToolResult:
        payload = {"ImageBlur": full} if options["verbose"] else {"nodes": [{"name": "ImageBlur"}]}
        return CallToolResult(content=[TextContent(type="text", text=json.dumps(payload))])

    monkeypatch.setattr(lookups, "_lookup", lookup)
    answer = json.loads(_text(asyncio.run(_call("node_info", {"node_type": "ImageBlur"}))))
    assert answer["limits"] == {
        "sigma": {"min": 0.1, "max": 10.0, "default": 1.0},
        "mode": {"choices": ["a", "b"]},
    }
    assert answer["match_types"] == [
        {"allowed": "IMAGE,MASK", "inputs": ["image"], "outputs": [0]}
    ]


def test_misses_name_their_scope_and_keep_useful_terms(monkeypatch: pytest.MonkeyPatch) -> None:
    async def lookup(tool: str, action: str, **options: object) -> CallToolResult:
        if tool == "create_workflow":
            text = 'No nodes found matching "Krea starter"'
        elif action == "skill_list":
            text = json.dumps(
                {
                    "skills": [
                        {"name": "krea2-txt2img", "description": "Krea 2 Turbo text to image"},
                        {"name": "flux-txt2img", "description": "Flux text to image"},
                    ]
                }
            )
        else:
            text = json.dumps({"packs": []})
        return CallToolResult(content=[TextContent(type="text", text=text)])

    monkeypatch.setattr(lookups, "_lookup", lookup)
    miss = _text(asyncio.run(_call("node_info", {"node_type": "Krea starter"})))
    assert "Try another" not in miss and "read_guide" in miss and "exact class" in miss
    # One stray word no longer hides a useful guide, and it is reported as unmatched.
    topic = {"topic": "how to use krea 2 starter"}
    found = json.loads(_text(asyncio.run(_call("read_guide", topic))))
    assert list(found["directory_matches"]) == ["skill:krea2-txt2img"]
    assert found["unmatched_terms"] == ["starter"]
    nothing = json.loads(_text(asyncio.run(_call("read_guide", {"topic": "starter loaders"}))))
    assert nothing["directory_matches"] == {} and "does not list starters" in nothing["scope"]
