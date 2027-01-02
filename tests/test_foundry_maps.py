"""Wave G26 [08bb91fd] — unified normal+depth ComfyUI map workflow, pipelined queueing, adaptive polling, and in-memory hashing."""

from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
from urllib.error import URLError

import pytest
from PIL import Image

from foundry import db
from pipeline import foundry_maps


def _png_bytes(size: tuple[int, int] = (96, 128), color: tuple[int, int, int] = (128, 128, 255)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format="PNG")
    return buf.getvalue()


def test_make_maps_workflow_unifies_normal_and_depth_from_one_load():
    wf = foundry_maps.make_maps_workflow("hero_front.png", "hero_front")
    assert wf["1"]["class_type"] == "LoadImage"
    assert wf["1"]["inputs"]["image"] == "hero_front.png"
    assert wf["2"]["class_type"] == "MiDaS-NormalMapPreprocessor"
    assert wf["2"]["inputs"]["image"] == ["1", 0]
    assert wf["3"]["class_type"] == "SaveImage"
    assert wf["3"]["inputs"]["images"] == ["2", 0]
    assert wf["3"]["inputs"]["filename_prefix"] == "hero_front_normal"
    assert wf["4"]["class_type"] == "DepthAnythingPreprocessor"
    assert wf["4"]["inputs"]["image"] == ["1", 0]
    assert wf["5"]["class_type"] == "SaveImage"
    assert wf["5"]["inputs"]["images"] == ["4", 0]
    assert wf["5"]["inputs"]["filename_prefix"] == "hero_front_depth"

    # Legacy single-map helpers remain exported
    assert foundry_maps.make_normal_workflow("a.png", "p")["3"]["inputs"]["filename_prefix"] == "p_normal"
    assert foundry_maps.make_depth_workflow("a.png", "p")["3"]["inputs"]["filename_prefix"] == "p_depth"


def test_wait_for_completion_uses_adaptive_backoff_and_detects_errors(monkeypatch):
    sleeps: list[float] = []
    polls = {"n": 0}

    class _Resp:
        def __init__(self, payload: dict):
            self._data = json.dumps(payload).encode()

        def read(self):
            return self._data

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def fake_urlopen(url, timeout=30):
        polls["n"] += 1
        if polls["n"] < 4:
            return _Resp({})
        return _Resp({"pid-1": {"status": {"status_str": "success", "completed": True}, "outputs": {}}})

    monkeypatch.setattr(foundry_maps, "urlopen", fake_urlopen)
    monkeypatch.setattr(foundry_maps.time, "sleep", lambda s: sleeps.append(s))

    entry = foundry_maps.wait_for_completion("pid-1", timeout=10)
    assert entry["status"]["completed"] is True
    assert sleeps == [pytest.approx(0.1), pytest.approx(0.15), pytest.approx(0.225)]
    assert all(s <= 0.5 for s in sleeps)

    # Error status raises RuntimeError immediately
    def fake_err(url, timeout=30):
        return _Resp({"pid-err": {"status": {"status_str": "error", "messages": ["oom"]}}})

    monkeypatch.setattr(foundry_maps, "urlopen", fake_err)
    with pytest.raises(RuntimeError, match="ComfyUI execution error"):
        foundry_maps.wait_for_completion("pid-err", timeout=10)

    # Three consecutive connection failures abort fast
    def fake_down(url, timeout=30):
        raise URLError("refused")

    monkeypatch.setattr(foundry_maps, "urlopen", fake_down)
    with pytest.raises(RuntimeError, match="became unreachable"):
        foundry_maps.wait_for_completion("pid-down", timeout=10)


def test_derive_maps_pipelines_8_unified_workflows_and_hashes_in_memory(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(foundry_maps, "FOUNDRY_ROOT", tmp_path)
    db_path = tmp_path / "foundry.db"
    conn = db.init_db(db_path)

    raw_dir = tmp_path / "raws"
    raw_dir.mkdir()
    with conn:
        conn.execute(
            "INSERT INTO subjects (id, display_name, role, consumer, created_at) VALUES (?, ?, ?, ?, ?)",
            ("hero_1", "Hero One", "hero", "game", "2027-01-01T00:00:00Z"),
        )
        conn.execute(
            """INSERT INTO runs (id, subject_id, stack, seed, gen_width, gen_height, sprite_target, created_at)
               VALUES (?, ?, 'qwen', 42, 96, 128, 48, '2027-01-01T00:00:00Z')""",
            ("run_001", "hero_1"),
        )
        for idx, direction in enumerate(foundry_maps.DIRECTIONS):
            cur = conn.execute(
                "INSERT INTO attempts (run_id, direction, seed, state, created_at) VALUES (?, ?, ?, 'accepted', '2027-01-01T00:00:00Z')",
                ("run_001", direction, 100 + idx),
            )
            aid = cur.lastrowid
            raw_file = raw_dir / f"{direction}.png"
            raw_file.write_bytes(_png_bytes((96, 128), (10 + idx, 20, 30)))
            conn.execute(
                "INSERT INTO artifacts (attempt_id, kind, path, created_at) VALUES (?, 'raw', ?, '2027-01-01T00:00:00Z')",
                (aid, str(raw_file.relative_to(tmp_path))),
            )
    conn.close()

    events: list[str] = []
    normal_png = _png_bytes((96, 128), (128, 128, 255))
    depth_png = _png_bytes((96, 128), (64, 64, 64))

    monkeypatch.setattr(db, "init_db", lambda path=None: sqlite_connect(db_path))
    monkeypatch.setattr(foundry_maps, "check_comfy_reachable", lambda: None)

    def fake_upload(filepath: Path) -> str:
        events.append(f"upload:{filepath.stem}")
        return f"up_{filepath.name}"

    def fake_queue(wf: dict) -> dict:
        assert "3" in wf and "5" in wf
        prefix = wf["3"]["inputs"]["filename_prefix"]
        events.append(f"queue:{prefix}")
        return {"prompt_id": f"prompt_{prefix}"}

    def fake_wait(prompt_id: str, timeout: int = 180) -> dict:
        events.append(f"wait:{prompt_id}")
        return {
            "outputs": {
                "3": {"images": [{"filename": f"{prompt_id}_n.png", "subfolder": ""}]},
                "5": {"images": [{"filename": f"{prompt_id}_d.png", "subfolder": ""}]},
            }
        }

    def fake_get(filename: str, subfolder: str = "") -> bytes:
        return normal_png if filename.endswith("_n.png") else depth_png

    monkeypatch.setattr(foundry_maps, "upload_image", fake_upload)
    monkeypatch.setattr(foundry_maps, "queue_prompt", fake_queue)
    monkeypatch.setattr(foundry_maps, "wait_for_completion", fake_wait)
    monkeypatch.setattr(foundry_maps, "get_image", fake_get)

    foundry_maps.derive_maps("run_001")

    queue_indices = [i for i, e in enumerate(events) if e.startswith("queue:")]
    wait_indices = [i for i, e in enumerate(events) if e.startswith("wait:")]
    assert len(queue_indices) == 8
    assert len(wait_indices) == 8
    # All 8 unified workflows must be queued before the first wait runs (pipelined GPU work)
    assert max(queue_indices) < min(wait_indices)

    verify_conn = sqlite_connect(db_path)
    rows = verify_conn.execute(
        "SELECT kind, path, width, height, hash FROM artifacts WHERE kind IN ('normal_raw', 'normal', 'depth_raw', 'depth')"
    ).fetchall()
    verify_conn.close()

    assert len(rows) == 32
    for row in rows:
        artifact_file = tmp_path / row["path"]
        assert artifact_file.exists()
        expected_hash = hashlib.sha256(artifact_file.read_bytes()).hexdigest()
        assert row["hash"] == expected_hash
        if row["kind"].endswith("_raw"):
            assert (row["width"], row["height"]) == (96, 128)
        else:
            assert (row["width"], row["height"]) == (48, 48)


def sqlite_connect(db_path: Path):
    import sqlite3

    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    return conn
