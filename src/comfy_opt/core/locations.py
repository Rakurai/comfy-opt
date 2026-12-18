"""Names for the workflow places a change, a setting or a seed refers to.

Optimus treats these names as opaque strings and compares them for equality, so two different
places must never share one. A node ID or input key may itself contain a dot, so each part escapes
`%` and `.` and the parts join with a dot: `3.cfg` stays `3.cfg`, while node `3` input `a.cfg` is
`3.a%2Ecfg` and node `3.a` input `cfg` is `3%2Ea.cfg`.
"""

from __future__ import annotations


def escape(part: str) -> str:
    return part.replace("%", "%25").replace(".", "%2E")


def control_location(node_id: str, key: str) -> str:
    """The name of input `key` of node `node_id`."""
    return f"{escape(node_id)}.{escape(key)}"


def node_location(node_id: str) -> str:
    """The name of node `node_id` itself: no input name follows, so it cannot equal a control's."""
    return escape(node_id)
