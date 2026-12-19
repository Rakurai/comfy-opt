"""What the adapter may release to the optimizer about a failed ComfyUI run.

Optimus forwards the failure description of a candidate to the conversation, and shows platform
failures and scaffold findings to the operator. ComfyUI's own words (server error prose, log
lines, exception text) and the address the operator configured (which may embed credentials) must
not travel with them. This module builds the released text from fixed sentences and values it can
bound: a phase, an error code, a node id and a host. The run's own records keep the detail.
"""

from __future__ import annotations

import re
from urllib.parse import urlsplit

from comfy_opt.core.errors import ERROR_CODES
from comfy_opt.core.run_record import Failure, Phase

_IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_.]{0,63}")
_NODE_ID = re.compile(r"[A-Za-z0-9_.:-]{1,32}")

_OPERATOR_INPUT_CODES = frozenset({"invalid_run_id", "run_id_reused"})
_MESSAGE_LIMIT = 200

_PHASE_SENTENCES: dict[Phase, str] = {
    "submit": "ComfyUI rejected the submitted workflow graph. Check the node inputs and the "
    "models the latest change touched.",
    "runtime": "A node failed while ComfyUI executed the workflow. Revisit the latest change "
    "to that node's inputs or to the nodes feeding it.",
    "unreachable": "ComfyUI could not be reached during the run. This is an environment "
    "fault, not a verdict on the candidate.",
    "decode": "ComfyUI finished but no output image could be decoded.",
    "mcp": "ComfyUI's tool interface gave an answer the run could not use. This is an "
    "environment fault, not a verdict on the candidate.",
}
_LOCAL_FAULT = "A local fault stopped the run before ComfyUI produced an output."
_NO_FAILURE = "No output image decoded and no failure was recorded."
_RETAINED = "The full diagnostics are retained locally with the run."


def describe_failure(failure: Failure | None) -> str:
    """The released description of a run that is not comparable: phase, code and failed node
    where each is a short identifier, then a fixed sentence for the phase. No recorded message,
    log capture or exception text is included."""
    if failure is None:
        return "\n".join((f"  {_NO_FAILURE}", f"  {_RETAINED}"))
    code = _identifier(failure.code)
    node = _node_id(failure.node_id)
    lines = [
        f"  phase: {failure.phase or '(none: a local fault)'}",
        f"  code: {code or '(none)'}",
        f"  failed node: {node or '(none)'}",
        f"  {_PHASE_SENTENCES[failure.phase] if failure.phase else _LOCAL_FAULT}",
        f"  {_RETAINED}",
    ]
    return "\n".join(lines)


def describe_runtime_gap(failure: Failure) -> str:
    """One line for the outputs a job's runtime error left missing: the code and failed node where
    each is a short identifier. The recorded message stays in the run's own records."""
    code, node = _identifier(failure.code), _node_id(failure.node_id)
    where = f" at node {node}" if node else ""
    named = f" ({code})" if code else ""
    return f"the job ended with a runtime error{where}{named}"


def safe_code(code: str) -> str:
    """`code` when it is one the commands emit, else `internal_error`."""
    return code if code in ERROR_CODES else "internal_error"


def released_run_failure(code: str, message: str) -> str:
    """The platform-failure text for a run-level `ComfyOptError`: its code alone, except for the
    run-id refusals. Those messages are written here, not by ComfyUI, from the one identifier the
    operator supplied, and the operator needs it to correct the call; they are bounded to one
    line. Every other message may hold server prose or a path and stays in the local log."""
    if code in _OPERATOR_INPUT_CODES:
        return " ".join(message.split())[:_MESSAGE_LIMIT]
    return f"the run failed ({safe_code(code)})"


def redact_address(url: str) -> str:
    """`url` reduced to its host and port, with no credential, path, query or fragment."""
    try:
        parts = urlsplit(url)
        host, port = parts.hostname, parts.port
    except ValueError:
        return "the configured address"
    if not host:
        return "the configured address"
    shown = f"[{host}]" if ":" in host else host
    return f"{shown}:{port}" if port is not None else shown


def _identifier(value: str | None) -> str | None:
    return value if value is not None and _IDENTIFIER.fullmatch(value) else None


def _node_id(value: str | None) -> str | None:
    return value if value is not None and _NODE_ID.fullmatch(value) else None
