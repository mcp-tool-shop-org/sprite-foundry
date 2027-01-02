"""
Phase 2C — Mechanical gate functions.

Each gate is a standalone function that inspects one aspect of an attempt's artifacts
and returns structured evidence. Gates never mutate state — the caller decides what
to do with the results.

Evidence structure:
    gate_name:     str  — unique gate identifier
    result:        str  — "pass" or "fail"
    measured:      str  — what was actually found
    expected:      str  — what the gate requires
    artifact_kind: str  — which artifact kind was checked
    artifact_path: str  — relative path to the artifact checked
"""

from pathlib import Path
from PIL import Image

from . import db

FOUNDRY_ROOT = db.FOUNDRY_ROOT


def _resolve_artifact(conn, attempt_id: int, kind: str) -> tuple[Path | None, str | None]:
    """Look up a registered artifact and resolve its path. Returns (abs_path, rel_path) or (None, None)."""
    row = conn.execute(
        "SELECT path FROM artifacts WHERE attempt_id = ? AND kind = ?",
        (attempt_id, kind),
    ).fetchone()
    if not row:
        return None, None
    rel = row["path"]
    return FOUNDRY_ROOT / rel, rel


def _load_pixel_info(conn, attempt_id: int) -> dict:
    """Resolve and inspect the pixel artifact once for all pixel-based gates."""
    abs_path, rel_path = _resolve_artifact(conn, attempt_id, "pixel")
    if abs_path is None:
        return {"status": "missing_record", "rel_path": None}
    if not abs_path.exists():
        return {"status": "missing_file", "rel_path": rel_path}
    with Image.open(abs_path) as img:
        size = img.size
        mode = img.mode
        corners = None
        if mode == "RGBA":
            w, h = size
            corners = [
                img.getpixel((0, 0)),
                img.getpixel((w - 1, 0)),
                img.getpixel((0, h - 1)),
                img.getpixel((w - 1, h - 1)),
            ]
    return {
        "status": "ok",
        "rel_path": rel_path,
        "size": size,
        "mode": mode,
        "corners": corners,
    }


def _load_raw_foreground(conn, attempt_id: int) -> dict:
    """Resolve, decode, and compute the foreground mask of the raw artifact once."""
    import numpy as np

    abs_path, rel_path = _resolve_artifact(conn, attempt_id, "raw")
    if abs_path is None:
        return {"status": "missing_record", "rel_path": None}
    if not abs_path.exists():
        return {"status": "missing_file", "rel_path": rel_path}

    with Image.open(abs_path) as _src:
        raw_img = _src.convert("RGBA")  # decoupled copy; source handle closes here
    arr = np.array(raw_img)
    h, w = arr.shape[:2]

    # Estimate background from corners
    corners_arr = np.array([
        arr[0, 0, :3], arr[0, w - 1, :3],
        arr[h - 1, 0, :3], arr[h - 1, w - 1, :3],
    ], dtype=np.float32)
    bg = np.mean(corners_arr, axis=0)
    rgb_delta = arr[:, :, :3].astype(np.float32) - bg
    sq_dist = np.sum(rgb_delta * rgb_delta, axis=2)
    fg_mask = sq_dist > (40.0 * 40.0)
    fg_count = int(np.sum(fg_mask))
    return {
        "status": "ok",
        "rel_path": rel_path,
        "width": w,
        "height": h,
        "total": h * w,
        "fg_mask": fg_mask,
        "fg_count": fg_count,
    }


# ── Individual gates ────────────────────────────────────────

def gate_dimension(conn, attempt_id: int, target: int, *, _pixel_info: dict | None = None) -> dict:
    """Check that the pixel artifact is exactly target x target."""
    info = _pixel_info if _pixel_info is not None else _load_pixel_info(conn, attempt_id)
    if info["status"] == "missing_record":
        return dict(
            gate_name="dimension",
            result="fail",
            measured="no pixel artifact registered",
            expected=f"{target}x{target}",
            artifact_kind="pixel",
            artifact_path=None,
        )
    if info["status"] == "missing_file":
        return dict(
            gate_name="dimension",
            result="fail",
            measured=f"file missing: {info['rel_path']}",
            expected=f"{target}x{target}",
            artifact_kind="pixel",
            artifact_path=info["rel_path"],
        )
    w, h = info["size"]
    passed = (w == target and h == target)
    return dict(
        gate_name="dimension",
        result="pass" if passed else "fail",
        measured=f"{w}x{h}",
        expected=f"{target}x{target}",
        artifact_kind="pixel",
        artifact_path=info["rel_path"],
    )


def gate_alpha(conn, attempt_id: int, *, _pixel_info: dict | None = None) -> dict:
    """Check that the pixel artifact has an alpha channel (RGBA)."""
    info = _pixel_info if _pixel_info is not None else _load_pixel_info(conn, attempt_id)
    if info["status"] == "missing_record":
        return dict(
            gate_name="alpha",
            result="fail",
            measured="no pixel artifact registered",
            expected="RGBA",
            artifact_kind="pixel",
            artifact_path=None,
        )
    if info["status"] == "missing_file":
        return dict(
            gate_name="alpha",
            result="fail",
            measured=f"file missing: {info['rel_path']}",
            expected="RGBA",
            artifact_kind="pixel",
            artifact_path=info["rel_path"],
        )
    mode = info["mode"]
    return dict(
        gate_name="alpha",
        result="pass" if mode == "RGBA" else "fail",
        measured=mode,
        expected="RGBA",
        artifact_kind="pixel",
        artifact_path=info["rel_path"],
    )


def gate_corner_transparency(
    conn, attempt_id: int, target: int, *, _pixel_info: dict | None = None
) -> dict:
    """Check that at least 3 of 4 corners are transparent (alpha < 128)."""
    info = _pixel_info if _pixel_info is not None else _load_pixel_info(conn, attempt_id)
    if info["status"] == "missing_record":
        return dict(
            gate_name="corner_transparency",
            result="fail",
            measured="no pixel artifact registered",
            expected=">=3/4 corners transparent",
            artifact_kind="pixel",
            artifact_path=None,
        )
    if info["status"] == "missing_file":
        return dict(
            gate_name="corner_transparency",
            result="fail",
            measured=f"file missing: {info['rel_path']}",
            expected=">=3/4 corners transparent",
            artifact_kind="pixel",
            artifact_path=info["rel_path"],
        )
    if info["mode"] != "RGBA":
        return dict(
            gate_name="corner_transparency",
            result="fail",
            measured=f"mode={info['mode']}, no alpha to check",
            expected=">=3/4 corners transparent",
            artifact_kind="pixel",
            artifact_path=info["rel_path"],
        )
    corners = info["corners"]
    opaque = sum(1 for c in corners if c[3] > 128)
    transparent = 4 - opaque
    passed = opaque < 3  # fail if 3+ corners are opaque
    return dict(
        gate_name="corner_transparency",
        result="pass" if passed else "fail",
        measured=f"{transparent}/4 corners transparent (alpha values: {[c[3] for c in corners]})",
        expected=">=3/4 corners transparent",
        artifact_kind="pixel",
        artifact_path=info["rel_path"],
    )


def gate_foreground_content(conn, attempt_id: int, *, _raw_fg: dict | None = None) -> dict:
    """Check that the raw artifact has foreground content (not an empty frame)."""
    info = _raw_fg if _raw_fg is not None else _load_raw_foreground(conn, attempt_id)
    if info["status"] == "missing_record":
        return dict(
            gate_name="foreground_content",
            result="fail",
            measured="no raw artifact registered",
            expected="foreground pixels > 0",
            artifact_kind="raw",
            artifact_path=None,
        )
    if info["status"] == "missing_file":
        return dict(
            gate_name="foreground_content",
            result="fail",
            measured=f"file missing: {info['rel_path']}",
            expected="foreground pixels > 0",
            artifact_kind="raw",
            artifact_path=info["rel_path"],
        )

    fg_count = info["fg_count"]
    total = info["total"]
    return dict(
        gate_name="foreground_content",
        result="pass" if fg_count > 0 else "fail",
        measured=f"{fg_count}/{total} foreground pixels ({fg_count * 100 / total:.1f}%)",
        expected="foreground pixels > 0",
        artifact_kind="raw",
        artifact_path=info["rel_path"],
    )


def gate_single_subject(
    conn, attempt_id: int, body_class: str = None, *, _raw_fg: dict | None = None
) -> dict:
    """Check that the raw artifact contains a single subject (thirds analysis).

    Body classes like 'amorphous' and 'wide_squat' have relaxed thresholds
    because their mass naturally spreads across the frame.
    """
    import numpy as np

    info = _raw_fg if _raw_fg is not None else _load_raw_foreground(conn, attempt_id)
    if info["status"] == "missing_record":
        return dict(
            gate_name="single_subject",
            result="fail",
            measured="no raw artifact registered",
            expected="single subject (center-dominant composition)",
            artifact_kind="raw",
            artifact_path=None,
        )
    if info["status"] == "missing_file":
        return dict(
            gate_name="single_subject",
            result="fail",
            measured=f"file missing: {info['rel_path']}",
            expected="single subject (center-dominant composition)",
            artifact_kind="raw",
            artifact_path=info["rel_path"],
        )

    fg_mask = info["fg_mask"]
    total_fg = info["fg_count"]
    if total_fg == 0:
        return dict(
            gate_name="single_subject",
            result="fail",
            measured="no foreground detected (0 fg pixels)",
            expected="single subject (center-dominant composition)",
            artifact_kind="raw",
            artifact_path=info["rel_path"],
        )

    third = info["width"] // 3
    left_fg = int(np.sum(fg_mask[:, :third]))
    center_fg = int(np.sum(fg_mask[:, third:2 * third]))
    right_fg = int(np.sum(fg_mask[:, 2 * third:]))
    left_r = left_fg / total_fg
    center_r = center_fg / total_fg
    right_r = right_fg / total_fg

    # Body-class-aware thresholds
    # Amorphous/wide creatures naturally spread mass across the frame
    WIDE_BODY_CLASSES = {"amorphous", "wide_squat", "quadruped", "arthropod"}
    if body_class in WIDE_BODY_CLASSES:
        # Relaxed: only fail if extreme split with very weak center
        multi = left_r > 0.35 and right_r > 0.35 and center_r < 0.20
        expected = f"single subject (relaxed for {body_class})"
    else:
        # Standard: significant mass in both edges, weak center
        multi = left_r > 0.25 and right_r > 0.25 and center_r < 0.35
        expected = "single subject (center-dominant composition)"

    return dict(
        gate_name="single_subject",
        result="fail" if multi else "pass",
        measured=f"thirds: L={left_r:.2f} C={center_r:.2f} R={right_r:.2f} (total_fg={total_fg})",
        expected=expected,
        artifact_kind="raw",
        artifact_path=info["rel_path"],
    )


# ── Gate runner ─────────────────────────────────────────────

# Map gate_name → mechanical decision code for failures
GATE_FAIL_CODES = {
    "dimension": "wrong_size",
    "alpha": "no_alpha",
    "corner_transparency": "background_opaque",
    "foreground_content": "empty_frame",
    "single_subject": "multi_subject_composition",
}


def run_all_gates(conn, attempt_id: int, target: int, body_class: str = None) -> list[dict]:
    """Run all mechanical gates on an attempt. Returns list of evidence dicts.

    Loads the pixel and raw artifacts once and shares decoded metadata and
    foreground masks across all five gates.
    """
    pixel_info = _load_pixel_info(conn, attempt_id)
    raw_fg = _load_raw_foreground(conn, attempt_id)
    return [
        gate_dimension(conn, attempt_id, target, _pixel_info=pixel_info),
        gate_alpha(conn, attempt_id, _pixel_info=pixel_info),
        gate_corner_transparency(conn, attempt_id, target, _pixel_info=pixel_info),
        gate_foreground_content(conn, attempt_id, _raw_fg=raw_fg),
        gate_single_subject(conn, attempt_id, body_class=body_class, _raw_fg=raw_fg),
    ]
