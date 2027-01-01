import io
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image, PngImagePlugin

from render_paths import child, comfy_output, front_png, slug

HERE = Path(__file__).resolve().parent


def test_pipeline_probe_generates_local_paths(tmp_path):
    cmd = [sys.executable, str(HERE / "cli.py"), "pipeline", "--probe",
           "--workdir", str(tmp_path), "--image", "test.png", "--name"]
    proc = subprocess.run([*cmd, "crew-1"], capture_output=True, text=True, check=True)
    assert str(tmp_path / "crew-1_mesh.glb") in proc.stdout
    assert str(tmp_path / "crew-1_retextured.glb") in proc.stdout
    bad = subprocess.run([*cmd, "crew one"], capture_output=True, text=True)
    assert bad.returncode == 2 and "invalid slug" in bad.stderr
    assert not list(tmp_path.iterdir())


def test_pack_jury_cli_checks_roster_before_work(tmp_path):
    roster = tmp_path / "roster.json"
    cmd = [sys.executable, str(HERE / "pack_jury.py"), str(tmp_path)]
    env = {**os.environ, "SF_ROSTER": str(roster)}
    roster.write_text(json.dumps([{"slug": "crew one"}]))
    result = subprocess.run(cmd, env=env, capture_output=True, text=True)
    assert result.returncode and "portable asset name" in result.stderr
    roster.write_text(json.dumps([{"slug": "crew-1"}]))
    missing = subprocess.run(cmd, env=env, capture_output=True, text=True, check=True)
    assert "INCONCLUSIVE" in missing.stdout


def test_front_png_keeps_pixels_and_drops_source_metadata(tmp_path):
    folder = tmp_path / "crew_sprite"
    folder.mkdir()
    path = folder / "sprite_0.png"
    assert front_png(tmp_path, "crew") is None
    image = Image.new("RGBA", (3, 3), (40, 20, 10, 70))
    info = PngImagePlugin.PngInfo()
    info.add_text("comment", "internal preview")
    image.save(path, pnginfo=info)
    with Image.open(io.BytesIO(front_png(tmp_path, "crew"))) as current:
        assert current.tobytes() == image.tobytes()
        assert "comment" not in current.info
    path.write_text("not ready")
    with pytest.raises(OSError):
        front_png(tmp_path, "crew")


def test_comfy_paths_validate_components_and_format(tmp_path):
    for name in ("", "bad name", "AUX", "folder/file", "end."):
        with pytest.raises(ValueError):
            slug(name)
    for subfolder in ("jobs/crew", "jobs\\crew"):
        assert comfy_output(tmp_path, {"subfolder": subfolder, "filename": "front.png"}) == (
            tmp_path / "jobs" / "crew" / "front.png")
    assert comfy_output(tmp_path, {"filename": "result.png"}) == tmp_path / "result.png"
    with pytest.raises(ValueError):
        comfy_output(tmp_path, {"filename": "result.txt"})
    (tmp_path / "alias").symlink_to(tmp_path / "jobs", target_is_directory=True)
    with pytest.raises(ValueError):
        child(tmp_path, "alias", "front.png")
    (tmp_path / "front.png").touch()
    (tmp_path / "back.png").hardlink_to(tmp_path / "front.png")
    with pytest.raises(ValueError):
        child(tmp_path, "back.png")
