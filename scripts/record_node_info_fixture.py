"""Re-record `tests/fixtures/node_info_pinned.json` from a live ComfyUI through the facade.

Run by the engineer, never by an agent: it starts the pinned `comfyui-mcp` against a running
ComfyUI. The committed fixture is hand-built from the server's source until this runs once.

    uv run python scripts/record_node_info_fixture.py --confirm-live --comfyui-url http://localhost:8188

The script keeps every filter in `QUERIES` and writes the server's answer to each as raw text,
so the offline tests replay exactly what the server said. It refuses to write when the live
answers lack the two shapes the facade depends on: an over-cap name list and the no-match prose.
"""

from __future__ import annotations

import argparse
import datetime
import json
import sys
from pathlib import Path

from comfy_opt.comfy_client import PINNED_MCP_PACKAGE, ComfyClient

FIXTURE = Path(__file__).parent.parent / "tests" / "fixtures" / "node_info_pinned.json"
OVER_CAP_FILTER = "Image"
NO_MATCH_FILTER = "NoSuchNodeXyz"
QUERIES = (
    "KSampler",
    "KSamplerAdvanced",
    "CheckpointLoaderSimple",
    "CLIPTextEncode",
    "EmptyLatentImage",
    "VAEDecode",
    "SaveImage",
    NO_MATCH_FILTER,
    OVER_CAP_FILTER,
)
CAP = 20


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--confirm-live", action="store_true", required=True)
    parser.add_argument("--comfyui-url", default="http://localhost:8188")
    parser.add_argument("--comfyui-version", default="unrecorded")
    args = parser.parse_args()

    calls = []
    with ComfyClient.connect(args.comfyui_url) as client:
        for node_type in QUERIES:
            text = client.raw_node_info(node_type)
            arguments = {"action": "node_info", "node_type": node_type, "verbose": True}
            calls.append({"arguments": arguments, "text": text})

    by_filter = {call["arguments"]["node_type"]: call["text"] for call in calls}
    if not by_filter[NO_MATCH_FILTER].startswith("No nodes found matching"):
        return _refuse(f"unexpected no-match answer: {by_filter[NO_MATCH_FILTER][:200]!r}")
    try:
        listing = json.loads(by_filter[OVER_CAP_FILTER])
        over_cap = listing["count"] > CAP and isinstance(listing["nodes"], list)
    except (ValueError, KeyError, TypeError):
        over_cap = False
    if not over_cap:
        return _refuse(
            f"filter {OVER_CAP_FILTER!r} did not return an over-cap listing; choose a broader "
            "filter in QUERIES"
        )

    document = {
        "provenance": {
            "status": "recorded",
            "server": PINNED_MCP_PACKAGE,
            "comfyui": args.comfyui_version,
            "recorded_on": datetime.date.today().isoformat(),
        },
        "calls": calls,
    }
    FIXTURE.write_text(json.dumps(document, indent=2) + "\n")
    print(f"wrote {FIXTURE} with {len(calls)} recorded calls")
    return 0


def _refuse(reason: str) -> int:
    print(f"not writing the fixture: {reason}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
