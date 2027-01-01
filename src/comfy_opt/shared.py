"""ComfyUI's loader syntax at the project filesystem boundary."""

from pathlib import Path

from jsonpointer import JsonPointer
from loam.adapter import Bindings, Object

IMAGE_LOADERS = frozenset({"LoadImage", "LoadImageMask", "LoadImageOutput"})


def frozen_loader_conflict(graph: Object, controls: Object, node: str, filename: str) -> str | None:
    """Return the frozen widget path if binding this original would change it."""
    widget = JsonPointer.from_parts([node, "inputs", "image"])
    if widget.path in controls.get("frozen", []) and widget.resolve(graph) != filename:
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
            original = row.get("inputs", {}).get("image")
            if row.get("class_type") not in IMAGE_LOADERS or not isinstance(original, str):
                raise ValueError(f"Expected a native image loader with a filename at node {node}.")
            bound = inputs.get(binding)
            path = bound[0] if isinstance(bound, list) and bound else bound
            if not isinstance(path, Path):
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
