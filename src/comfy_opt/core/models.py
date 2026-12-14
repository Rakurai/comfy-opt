from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class InstalledModels(BaseModel):
    """The model files ComfyUI reports installed, by model type.

    File names carry any subfolder, as ComfyUI's loaders list them. A type missing from
    `by_type` has no installed files.
    """

    model_config = ConfigDict(frozen=True)

    by_type: dict[str, tuple[str, ...]]

    def has(self, filename: str) -> bool:
        """Whether `filename` is installed under any model type, matched exactly."""
        return any(filename in files for files in self.by_type.values())
