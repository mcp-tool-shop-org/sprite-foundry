"""Portable paths for standalone pack tools. Only the operator selects roots."""

import re
from pathlib import Path


def slug(value: str) -> str:
    if (not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]*", value)
            or value.endswith(".")
            or re.fullmatch(r"(?i:con|prn|aux|nul|com\d|lpt\d)", value.split(".")[0])):
        raise ValueError("Expected a portable asset name")
    return value


def child(root: Path, *parts: str) -> Path:
    current = root
    for part in parts:
        current = current / slug(part)
        if current.is_symlink() or current.resolve() != root.resolve() / current.relative_to(root):
            raise ValueError("Expected a path within the configured directory")
        if current.exists() and not current.is_dir():
            if not current.is_file() or current.stat().st_nlink != 1:
                raise ValueError("Expected an ordinary file")
    return current


def comfy_output(root: Path, image: dict) -> Path:
    folder = image.get("subfolder", "")
    name = slug(image["filename"])
    if not isinstance(folder, str) or not name.lower().endswith(".png"):
        raise ValueError("Expected PNG output with a relative subfolder")
    folders = re.split(r"[\\/]", folder) if folder else []
    return child(root, *folders, name)


def front_png(pack: Path, name: str) -> bytes | None:
    import io

    from PIL import Image

    path = child(pack, slug(name) + "_sprite", "sprite_0.png")
    if not path.exists():
        return None
    # Decode only PNGs and send a new image containing just the visible pixels.
    with Image.open(path, formats=["PNG"]) as image:
        pixels = image.convert("RGBA")
        pixels.info.clear()
        buf = io.BytesIO()
        pixels.save(buf, format="PNG")
        return buf.getvalue()
