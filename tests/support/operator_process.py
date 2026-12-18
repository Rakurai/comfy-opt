"""Run `clo scaffold-check` in a real child process against an offline ComfyUI.

Usage: `python -m tests.support.operator_process <target> <sound|unreachable>`. It installs the
offline connector in place of the facade, writes a diagnostic line to stderr, and hands over to
the installed `clo` application, so the exit status and the stdout and stderr pipes are the
operating system's, not a test runner's capture.
"""

from __future__ import annotations

import sys

from clo.cli.app import app as clo_app

import comfy_opt.adapter
from tests.support.models import sd15_installed
from tests.support.offline_comfy import UNREACHABLE_URL, OfflineComfy, OfflineConnector


def main(target: str, mode: str) -> None:
    connector = OfflineConnector(OfflineComfy(sd15_installed()))
    comfy_opt.adapter.connect_comfy = connector
    if mode == "unreachable":
        import json
        from pathlib import Path

        path = Path(target) / "clo" / "manifest.json"
        manifest = json.loads(path.read_text())
        manifest["platform_config"] = {"comfyui_url": UNREACHABLE_URL}
        path.write_text(json.dumps(manifest))
    print("operator-process: starting", file=sys.stderr)
    clo_app(["scaffold-check", "-d", target, "-o", "json"])


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
