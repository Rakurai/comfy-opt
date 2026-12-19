"""R6: the run directory claims its id, and the status and manifest replace atomically."""

from __future__ import annotations

import pytest

from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.run_files import (
    validate_run_id,
)


@pytest.mark.parametrize("bad", ["a/b", ".hidden", ""])
def test_a_malformed_run_id_is_refused(bad: str) -> None:
    with pytest.raises(ComfyOptError) as raised:
        validate_run_id(bad)
    assert raised.value.code == "invalid_run_id"


# An iteration's run directory is the output directory optimus supplies and may already hold
# other files, so the claim is the exclusive creation of `status.json`, not of the directory.
