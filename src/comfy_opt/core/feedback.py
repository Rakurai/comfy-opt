"""The judge's notes as text for the builder: one block per distinct image.

An image's block gives its blend, each axis scored below `LOW` with its rationale, each failed
required or forbidden element with its note, and the judge's improvement pressure. Notes are cut
to `NOTE_LIMIT` characters, at most `MAX_IMAGES` images are shown and the text to `TOTAL_LIMIT`.
"""

from __future__ import annotations

from collections.abc import Sequence

from comfy_opt.core.analysis import Critique
from comfy_opt.core.goal import Goal

LOW = 0.8
MAX_IMAGES = 4
NOTE_LIMIT = 200
TOTAL_LIMIT = 3000


def _note(text: str) -> str:
    one_line = " ".join(text.split())
    return one_line if len(one_line) <= NOTE_LIMIT else one_line[:NOTE_LIMIT] + "..."


def _line(label: str, text: str) -> str:
    return f"{label}: {_note(text)}" if text.strip() else label


def feedback_text(critiques: Sequence[Critique], goal: Goal) -> str:
    """The notes of `critiques` (one per distinct image, in order) under `goal`; empty for none."""
    weight = sum(a.weight for a in goal.axes)
    blocks: list[str] = []
    for number, critique in enumerate(critiques[:MAX_IMAGES], start=1):
        blend = sum(a.weight / weight * critique.axes[a.name].score for a in goal.axes)
        lines = [f"Image {number} (blend {blend:.2f}):"]
        lines += [
            _line(f"{name} {found.score:.1f}", found.rationale)
            for name, found in critique.axes.items()
            if found.score < LOW
        ]
        for kind, wanted, elements in (
            ("required", "present", goal.required_elements),
            ("forbidden", "absent", goal.forbidden_elements),
        ):
            for element in elements:
                found = critique.elements[element.name]
                if found.detection not in (wanted, "not_judged"):
                    label = f"{kind} {element.name} is {found.detection}"
                    lines.append(_line(label, found.note))
        lines.append(_line("improvement", critique.improvement_pressure))
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)[:TOTAL_LIMIT]
