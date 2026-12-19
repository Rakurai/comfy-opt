"""R3 and R4: the facade's installed-model listing and reachability probe, over the pinned
server's answers.

The scripted answers follow the pinned release's `list_local_models` `list` action: `## <type>
(<count>)` headings with one `- <file>` line per model, extra detail on indented lines, and
prose in place of a listing when the server cannot tell. A failed or undecidable read never
becomes an empty listing.
"""

from __future__ import annotations

import pytest

from comfy_opt.core.errors import ComfyOptError
from tests.support.mcp_fakes import ScriptedSession, client_over, reply

LIST_MODELS = ("list_local_models", "list")

GROUPED = """\
## checkpoints (2)
- v1-5-pruned-emaonly.safetensors
- sdxl/base.safetensors (6775.4 MB) — modified 2026-01-01T00:00:00.000Z
    trigger words: oil painting  ·  base: SDXL
    civitai: https://civitai.com/models/1?modelVersionId=2

## loras (1)
- detail.safetensors
"""


def listing(text: str, *, is_error: bool = False) -> ScriptedSession:
    return ScriptedSession({LIST_MODELS: lambda _args: reply(text, is_error=is_error)})


def test_a_grouped_listing_yields_each_file_under_its_type() -> None:
    session = listing(GROUPED)

    with client_over(session) as client:
        models = client.installed_models()

    assert models.by_type == {
        "checkpoints": ("v1-5-pruned-emaonly.safetensors", "sdxl/base.safetensors"),
        "loras": ("detail.safetensors",),
    }
    assert models.has("sdxl/base.safetensors")
    assert not models.has("base.safetensors")


def test_a_verified_empty_install_is_an_empty_listing() -> None:
    with client_over(listing("No local models found.")) as client:
        models = client.installed_models()

    assert models.by_type == {}
    assert not models.has("anything.safetensors")


@pytest.mark.parametrize(
    "text",
    [
        pytest.param(
            GROUPED + "\n⚠ Partial listing — 1 category could not be read (vae: timeout). "
            "Models in those categories are NOT absent, they are unlisted — retry.",
            id="partial",
        ),
        pytest.param(
            "Could not determine which local models are installed — ComfyUI did not answer "
            "the model listing. This is NOT the same as having none.",
            id="undetermined",
        ),
        pytest.param("## checkpoints (3)\n- only-one.safetensors\n", id="count-mismatch"),
    ],
)
def test_an_answer_that_is_not_a_complete_listing_is_an_error_not_an_empty_one(text: str) -> None:
    with client_over(listing(text)) as client, pytest.raises(ComfyOptError) as raised:
        client.installed_models()

    assert raised.value.code == "comfy_response_unrecognized"
    assert raised.value.details["tool"] == "list_local_models"
