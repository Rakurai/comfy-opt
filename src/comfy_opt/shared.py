"""ComfyUI's loader syntax at the project filesystem boundary."""

import asyncio
from dataclasses import asdict
from pathlib import Path
from typing import Literal

from jsonpointer import JsonPointer
from loam.adapter import Bindings, MediaIssue, MediaSaver, MediaSlot, Object
from pydantic import TypeAdapter

from comfy_opt.sources import covered

LOADER_KINDS: dict[str, Literal["image", "video"]] = {
    "LoadImage": "image",
    "LoadImageMask": "image",
    "LoadImageOutput": "image",
    "LoadVideo": "video",
}
_WIDGETS = {"image": "image", "video": "file"}
LOADER_WIDGETS = {node: _WIDGETS[kind] for node, kind in LOADER_KINDS.items()}
SAVER_KINDS: dict[str, Literal["image", "video"]] = {"SaveImage": "image", "SaveVideo": "video"}
VIDEO_FORMAT = {"format": "mp4", "format.codec": "h264", "format.codec.encoding": "auto"}
_SLOTS = TypeAdapter(list[MediaSlot])
_SAVERS = TypeAdapter(list[MediaSaver])


def unsupported_writer(kind: str, output_node: bool, has_prefix: bool) -> bool:
    """The managed output restriction shared by validation and class inspection."""
    return kind not in SAVER_KINDS and kind != "PreviewImage" and (output_node or has_prefix)


def binding_map(controls: Object) -> dict[str, str]:
    if "slots" not in controls and "savers" not in controls:
        images = controls.get("images", {})
        if not isinstance(images, dict) or any(
            not isinstance(v, str) or not v for v in images.values()
        ):
            raise ValueError("Invalid image bindings.")
        return dict(images)
    if "images" in controls:
        raise ValueError("Use slots and savers without an images map.")
    slots = _SLOTS.validate_python(controls.get("slots"))
    savers = _SAVERS.validate_python(controls.get("savers"))
    if (
        controls["slots"] != [asdict(x) for x in slots]
        or controls["savers"] != [asdict(x) for x in savers]
        or any(type(x["minimum"]) is not int or x["minimum"] != 1 for x in controls["savers"])
    ):
        raise ValueError("Expected exact native slot and saver declarations.")
    nodes = [x.node for x in slots] + [s.node for s in savers]
    if not all(nodes) or len(set(nodes)) != len(nodes):
        raise ValueError("Each loader and saver needs a distinct node ID.")
    kinds: dict[str, str] = {}
    for slot in slots:
        if not slot.binding or slot.widget != _WIDGETS[slot.kind]:
            raise ValueError(f"Check the binding and widget for node {slot.node}.")
        if kinds.setdefault(slot.binding, slot.kind) != slot.kind:
            raise ValueError(f"Binding {slot.binding!r} cannot supply two different media kinds.")
    return {slot.node: slot.binding for slot in slots}


def requires_slots(graph: Object) -> bool:
    return any(
        LOADER_KINDS.get(n["class_type"]) == "video" or SAVER_KINDS.get(n["class_type"]) == "video"
        for n in graph.values()
    )


def media_controls(graph: Object, bindings: dict[str, str]) -> Object:
    if not requires_slots(graph):
        return {"images": bindings}
    slots: list[MediaSlot] = []
    savers: list[MediaSaver] = []
    for node in sorted(graph):
        kind = graph[node]["class_type"]
        if kind in LOADER_WIDGETS:
            if node not in bindings:
                raise ValueError(f"Bind {kind} node {node}.")
            slots.append(
                MediaSlot(
                    node,
                    LOADER_WIDGETS[kind],
                    LOADER_KINDS[kind],
                    bindings[node],
                )
            )
        if kind in SAVER_KINDS:
            savers.append(MediaSaver(node, SAVER_KINDS[kind]))
    result = {"slots": [asdict(x) for x in slots], "savers": [asdict(y) for y in savers]}
    if binding_map(result) != bindings:
        raise ValueError("Remove obsolete media bindings.")
    return result


def check_declarations(graph: Object, controls: Object) -> None:
    bindings = binding_map(controls)
    expected = media_controls(graph, bindings)
    for section in ("slots", "savers"):
        rows = controls.get(section, [])
        if (section in controls) != (section in expected) or sorted(
            rows, key=lambda x: x["node"]
        ) != expected.get(section, []):
            raise ValueError(
                f"Reviewed {section} do not match the workflow. Review the graph again."
            )


def loads_media(graph: Object, node: str) -> bool:
    found = graph.get(node)
    return found is not None and LOADER_WIDGETS.get(found["class_type"]) in found["inputs"]


class BindingProblem(ValueError):
    """A known failure to verify the supplied original or a required decoder."""

    def __init__(self, issue: MediaIssue, message: str):
        self.issue = issue
        super().__init__(message)

    @property
    def category(self) -> str:
        return media_category(self.issue, invalid="candidate")


def media_category(issue: MediaIssue, *, invalid: Literal["candidate", "other"]) -> str:
    if issue == "cancelled":
        return "stop"
    if issue in ("decoder", "unavailable"):
        return "dependency"
    if issue == "busy":
        return "infrastructure"
    if issue == "limit":
        return "limit"
    return invalid


def loader_file(value: Path | list[Path] | None) -> Path | None:
    """A legacy image binding consumes the first file in an ordered list."""
    if isinstance(value, list):
        return value[0] if value else None
    return value


async def verify_bindings(
    graph: Object, controls: Object, inputs: Bindings, stop: asyncio.Event, *, full: bool = True
) -> None:
    from .movies import DecodeBudget, decoder, inspect_media, validate_movie

    try:
        check_declarations(graph, controls)
    except ValueError as exc:
        raise BindingProblem("unsupported", str(exc)) from exc
    if any(s["kind"] == "video" for s in controls.get("savers", [])):
        try:
            await asyncio.to_thread(decoder)
        except ImportError as exc:
            raise BindingProblem("decoder", str(exc)) from exc
    checked: set[str] = set()
    budget = DecodeBudget()
    for node, binding in binding_map(controls).items():
        if binding in checked:
            continue
        checked.add(binding)
        path = inputs.get(binding)
        if "slots" not in controls:
            path = loader_file(path)
        if not isinstance(path, Path):
            raise BindingProblem("unsupported", f"inputs.{binding}: assign one shared original.")
        expected = LOADER_KINDS.get(graph[node]["class_type"])
        if not expected:
            raise BindingProblem("unsupported", f"Expected a media loader at node {node}.")
        facts = (
            await validate_movie(path, stop, budget)
            if expected == "video" and full
            else await inspect_media(path)
        )
        if facts.issue or facts.kind != expected or facts.has_audio:
            hint = "Expected a silent H.264 MP4." if expected == "video" else "Expected an image."
            raise BindingProblem(
                facts.issue or "unsupported", f"inputs.{binding}: {facts.reason or hint}"
            )


def frozen_loader_conflict(graph: Object, controls: Object, node: str, filename: str) -> str | None:
    """Return the frozen widget path if binding this original would change it."""
    widget = JsonPointer.from_parts([node, "inputs", LOADER_WIDGETS[graph[node]["class_type"]]])
    if covered(widget.path, controls.get("frozen", [])) and widget.resolve(graph) != filename:
        return widget.path
    return None


class SharedMedia:
    def __init__(self, project_root: Path, settings: Object) -> None:
        self.root = project_root.resolve()
        self.input_dir = self._directory(settings, "input_dir")
        self.output_dir = self._directory(settings, "output_dir")
        if self.input_dir.is_relative_to(self.output_dir) or self.output_dir.is_relative_to(
            self.input_dir
        ):
            raise ValueError("Shared project input and output directories must be separate.")

    def _directory(self, settings: Object, key: str) -> Path:
        value = settings.get(key)
        if not isinstance(value, str) or not value:
            raise ValueError(f"Configure the shared project {key}.")
        path = self.root / value
        if not path.is_relative_to(self.root) or path.resolve() != path or not path.is_dir():
            raise ValueError(f"Shared {key} must be a directory inside the current project.")
        return path

    def resolve(self, name: str) -> Path:
        """Parse annotations before joining paths. Temporary files have no stable identity."""
        directory = self.input_dir
        if name.endswith(" [output]"):
            directory = self.output_dir
            name = name.removesuffix(" [output]")
        elif name.endswith(" [input]"):
            name = name.removesuffix(" [input]")
        elif name.endswith(("[temp]", "[input]", "[output]")):
            raise ValueError("Temporary or malformed loader annotation.")
        if (
            "\\" in name
            or ":" in name
            or "\0" in name
            or any(part in ("", ".", "..") for part in name.split("/"))
        ):
            raise ValueError("Expected a relative ComfyUI filename.")
        path = directory / name
        try:
            if path.resolve() != path or not path.is_file():
                raise ValueError("Missing or unsafe shared file.")
        except (RuntimeError, OSError) as exc:
            raise ValueError("Cannot resolve shared file.") from exc
        return path

    def loader(self, path: Path) -> str:
        if path.is_relative_to(self.input_dir):
            name = path.relative_to(self.input_dir).as_posix()
            if name.endswith(("[temp]", "[input]", "[output]")):
                name += " [input]"
        elif path.is_relative_to(self.output_dir):
            name = path.relative_to(self.output_dir).as_posix() + " [output]"
        else:
            raise ValueError("Import the file into project inputs before binding it.")
        if self.resolve(name) != path:
            raise ValueError("Ambiguous loader filename.")
        return name

    def bindings(self, graph: Object, images: dict[str, str], inputs: Bindings) -> dict[str, str]:
        values: dict[str, str] = {}
        for node, binding in images.items():
            row = graph.get(node, {})
            key = LOADER_WIDGETS.get(row.get("class_type", ""), "")
            original = row.get("inputs", {}).get(key)
            if not key or not isinstance(original, str):
                raise ValueError(f"Expected a native file loader with a filename at node {node}.")
            path = loader_file(inputs.get(binding))
            if path is None:
                raise ValueError(f"Assign a file to image binding {binding!r} for node {node}.")
            try:
                value = self.loader(path)
                if original == value + " [input]" and path.is_relative_to(self.input_dir):
                    value = original
                values[node] = value
            except ValueError as exc:
                raise ValueError(
                    f"Binding {binding!r} for node {node} ({path.name}): {exc}"
                ) from exc
        return values
