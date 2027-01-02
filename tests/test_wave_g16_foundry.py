"""Wave G16 regression tests for sprite-foundry mechanical gates, finish batching, and site a11y."""

from pathlib import Path
from unittest.mock import MagicMock

from PIL import Image
import pytest

from foundry import db, mechanical
from pipeline import foundry_finish


REPO_ROOT = Path(__file__).resolve().parent.parent


def test_run_all_gates_decodes_each_artifact_once_with_identical_evidence(
    registry, make_png, db_conn, monkeypatch
):
    """run_all_gates opens pixel and raw PNGs once each and matches standalone gate output."""
    registry.subject()
    registry.run(target=48)
    aid = registry.attempt()
    pixel = make_png(size=(48, 48), mode="RGBA", subject="center", corners_opaque=1)
    raw = make_png(size=(48, 48), mode="RGBA", subject="center")
    registry.artifact(aid, "pixel", pixel)
    registry.artifact(aid, "raw", raw)

    expected = [
        mechanical.gate_dimension(db_conn, aid, target=48),
        mechanical.gate_alpha(db_conn, aid),
        mechanical.gate_corner_transparency(db_conn, aid, target=48),
        mechanical.gate_foreground_content(db_conn, aid),
        mechanical.gate_single_subject(db_conn, aid),
    ]

    opened: list[Path] = []
    real_open = Image.open

    def counting_open(fp, *args, **kwargs):
        opened.append(Path(fp))
        return real_open(fp, *args, **kwargs)

    monkeypatch.setattr(mechanical.Image, "open", counting_open)
    got = mechanical.run_all_gates(db_conn, aid, target=48)

    assert got == expected
    assert len(opened) == 2
    assert opened.count(pixel) == 1
    assert opened.count(raw) == 1


def test_run_all_gates_handles_missing_and_rgb_artifacts(registry, make_png, db_conn):
    """Missing artifacts and non-RGBA pixels still return all five failure dicts cleanly."""
    registry.subject()
    registry.run(target=48)
    aid_empty = registry.attempt(direction="left")
    res_empty = mechanical.run_all_gates(db_conn, aid_empty, target=48)
    assert [r["result"] for r in res_empty] == ["fail"] * 5

    aid_missing = registry.attempt(direction="right")
    registry.artifact(aid_missing, "pixel", "nonexistent/pixel.png")
    registry.artifact(aid_missing, "raw", "nonexistent/raw.png")
    res_missing = mechanical.run_all_gates(db_conn, aid_missing, target=48)
    assert [r["result"] for r in res_missing] == ["fail"] * 5
    assert all("file missing:" in r["measured"] for r in res_missing)

    aid_rgb = registry.attempt(direction="back")
    rgb = make_png(size=(48, 48), mode="RGB", fill=(20, 20, 20), subject="none")
    registry.artifact(aid_rgb, "pixel", rgb)
    registry.artifact(aid_rgb, "raw", rgb)
    res_rgb = {r["gate_name"]: r for r in mechanical.run_all_gates(db_conn, aid_rgb, target=48)}
    assert res_rgb["dimension"]["result"] == "pass"
    assert res_rgb["alpha"]["result"] == "fail"
    assert res_rgb["corner_transparency"]["result"] == "fail"
    assert res_rgb["foreground_content"]["result"] == "fail"
    assert res_rgb["single_subject"]["result"] == "fail"


def test_foundry_finish_defaults_to_single_godot_capture_for_all_directions(
    tmp_path, db_conn, registry, monkeypatch
):
    """Default BATCH_SIZE captures all 8 directions in one Godot invocation instead of 4."""
    assert foundry_finish.BATCH_SIZE == len(foundry_finish.DIRECTIONS) == 8

    registry.subject(sid="kael", display_name="Kael")
    registry.run(run_id="run_g16", subject_id="kael", target=48)
    db_conn.commit()

    godot_proj = tmp_path / "render-lab"
    (godot_proj / "scripts").mkdir(parents=True)
    monkeypatch.setattr(foundry_finish, "GODOT_PROJECT", godot_proj)
    monkeypatch.setattr(foundry_finish, "validate_godot_exe", lambda _exe: None)
    monkeypatch.setattr(foundry_finish, "run_godot_import", lambda: None)
    monkeypatch.setattr(foundry_finish, "register_captures", lambda *_a, **_kw: None)
    monkeypatch.setattr(db, "init_db", lambda *_a, **_kw: db_conn)

    capture_batches: list[list[str]] = []
    real_write = foundry_finish.write_auto_lab

    def spy_write(subject_id, directions, prefix):
        capture_batches.append(list(directions))
        return real_write(subject_id, directions, prefix)

    monkeypatch.setattr(foundry_finish, "write_auto_lab", spy_write)
    capture_mock = MagicMock(return_value=32)
    monkeypatch.setattr(foundry_finish, "run_godot_capture", capture_mock)

    foundry_finish.run_finish_pipeline("run_g16")
    assert len(capture_batches) == 1
    assert capture_batches[0] == foundry_finish.DIRECTIONS
    assert capture_mock.call_count == 1

    with pytest.raises(ValueError, match="batch_size must be >= 1"):
        foundry_finish.run_finish_pipeline("run_g16", batch_size=0)


def test_site_wcag_overrides_for_border_contrast_search_and_tables():
    """Verify WCAG 2.2 AA overrides in site CSS, Search.astro, and astro.config.mjs."""
    global_css = (REPO_ROOT / "site" / "src" / "styles" / "global.css").read_text(encoding="utf-8")
    assert "--color-edge: #71717a" in global_css
    assert "min-width: 0" in global_css

    search_astro = (REPO_ROOT / "site" / "src" / "components" / "Search.astro").read_text(
        encoding="utf-8"
    )
    assert "button[data-open-modal] kbd" in search_astro
    assert "aria-hidden" in search_astro
    assert ".sl-markdown-content table" in search_astro
    assert "tabindex" in search_astro

    astro_cfg = (REPO_ROOT / "site" / "astro.config.mjs").read_text(encoding="utf-8")
    assert "Search: './src/components/Search.astro'" in astro_cfg
