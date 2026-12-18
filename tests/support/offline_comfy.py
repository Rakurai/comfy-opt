"""An offline ComfyUI for rehearsing the live smoke tests.

`OfflineComfy` is the scripted facade the offline tests already use, extended with what the smoke
tests ask of a real server: an installed-model listing, and a refusal of a graph that names a model
the listing lacks. `OfflineConnector` hands it out for every URL, and the server fails its
reachability probe at the unreachable one as the facade does. It writes a diagnostic line to stderr
on each connection so a stream parser sees what a real run's logging leaves ahead of the final
structured error.
"""

from __future__ import annotations

import sys
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from typing import Any

from comfy_opt.comfy_client import ComfyUnreachableError
from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.models import InstalledModels
from tests.support.run_source import FakeRunSource

UNREACHABLE_URL = "http://127.0.0.1:9"
DIAGNOSTIC = "comfyui-mcp: connecting"


class OfflineComfy(FakeRunSource):
    def __init__(self, models: InstalledModels, **script: Any) -> None:
        super().__init__(**script)
        self.models = models
        self.url = ""

    def check_reachable(self) -> None:
        if self.url == UNREACHABLE_URL:
            self._enter("check_reachable")
            raise ComfyUnreachableError("connection refused")
        super().check_reachable()

    def installed_models(self) -> InstalledModels:
        return self.models

    def submit(self, graph: Mapping[str, Any]) -> str:
        installed = {name for names in self.models.by_type.values() for name in names}
        for node in graph.values():
            for key in ("ckpt_name", "lora_name", "vae_name", "unet_name"):
                name = node["inputs"].get(key)
                if isinstance(name, str) and name not in installed:
                    self._enter("submit")
                    raise ComfyOptError("comfy_rejected", f"ComfyUI rejected the workflow: {name}")
        return super().submit(graph)


class OfflineConnector:
    def __init__(self, comfy: OfflineComfy) -> None:
        self.comfy = comfy
        self.urls: list[str] = []

    @contextmanager
    def __call__(self, url: str) -> Iterator[OfflineComfy]:
        self.urls.append(url)
        print(f"{DIAGNOSTIC} {url}", file=sys.stderr)
        self.comfy.url = url
        yield self.comfy
