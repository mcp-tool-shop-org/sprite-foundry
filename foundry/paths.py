"""Validate identifiers at both registration and use, including old registries."""

import re
from pathlib import Path


class InvalidAssetPath(ValueError):
    pass


def identifier(value: str) -> str:
    """One portable filename component, also safe in generated Godot literals."""
    if (not isinstance(value, str)
            or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", value)
            or value.endswith(".")
            or re.fullmatch(r"(?i:con|prn|aux|nul|com\d|lpt\d)", value.split(".")[0])):
        raise InvalidAssetPath("Expected a single portable asset identifier")
    return value


def asset_path(root: Path, *components: str) -> Path:
    """Reject links and redirected ancestors even for a yet-to-be-created leaf."""
    path = root
    for component in components:
        path = path / identifier(component)
        if path.is_symlink() or path.resolve() != root.resolve() / path.relative_to(root):
            raise InvalidAssetPath("Asset path must stay in the selected directory")
        if path.is_file() and path.stat().st_nlink > 1:
            raise InvalidAssetPath("Asset path must not be shared by hard links")
    return path
