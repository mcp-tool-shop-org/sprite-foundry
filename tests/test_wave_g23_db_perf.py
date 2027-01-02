"""Wave G23 [138c42b3] — SQLite foreign-key index and batched CLI query regression tests."""

from __future__ import annotations

import argparse
from pathlib import Path

from foundry import cli, db, decisions


def _seed_catalog(db_path: Path, n_runs: int = 40) -> None:
    conn = db.init_db(db_path)
    with conn:
        for s_idx in range(4):
            conn.execute(
                "INSERT INTO subjects (id, display_name, role, consumer, created_at) VALUES (?, ?, ?, ?, ?)",
                (f"subj_{s_idx}", f"Hero {s_idx}", "hero", "game", "2027-01-01T00:00:00Z"),
            )
        for r_idx in range(n_runs):
            rid = f"run_{r_idx:03d}"
            sid = f"subj_{r_idx % 4}"
            conn.execute(
                """INSERT INTO runs (id, subject_id, stack, seed, gen_width, gen_height, sprite_target, created_at)
                   VALUES (?, ?, 'qwen', ?, 1024, 1024, 64, ?)""",
                (rid, sid, 1000 + r_idx, f"2027-01-01T00:{r_idx:02d}:00Z"),
            )
            for d_idx, direction in enumerate(("front", "back", "left", "right")):
                state = "finish_accepted" if d_idx == 0 else "raw_rejected"
                cur = conn.execute(
                    "INSERT INTO attempts (run_id, direction, seed, state, created_at) VALUES (?, ?, ?, ?, ?)",
                    (rid, direction, r_idx * 10 + d_idx, state, "2027-01-01T00:00:00Z"),
                )
                aid = cur.lastrowid
                conn.execute(
                    "INSERT INTO artifacts (attempt_id, kind, path, created_at) VALUES (?, 'pixel', ?, ?)",
                    (aid, f"/tmp/{aid}.png", "2027-01-01T00:00:00Z"),
                )
                conn.execute(
                    "INSERT INTO gate_results (attempt_id, gate_name, result, measured, expected, created_at) "
                    "VALUES (?, 'alpha', 'pass', '1', '1', ?)",
                    (aid, "2027-01-01T00:00:00Z"),
                )
                if state == "finish_accepted":
                    conn.execute(
                        "INSERT INTO finish_captures (attempt_id, lighting_state, path, created_at) "
                        "VALUES (?, 'neutral', ?, ?)",
                        (aid, f"/tmp/cap_{aid}.png", "2027-01-01T00:00:00Z"),
                    )
                else:
                    conn.execute(
                        "INSERT INTO reviews (attempt_id, review_type, decision, code, note, reviewer, created_at) "
                        "VALUES (?, 'raw', 'reject', 'silhouette_drift', 'drift', 'qa', ?)",
                        (aid, "2027-01-01T00:00:00Z"),
                    )
    conn.close()


def test_schema_creates_foreign_key_indexes(tmp_path: Path) -> None:
    db_path = tmp_path / "foundry.db"
    conn = db.init_db(db_path)
    indexes = {
        row["name"]
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'index'").fetchall()
    }
    expected = {
        "idx_runs_subject",
        "idx_attempts_run_dir",
        "idx_attempts_parent",
        "idx_artifacts_attempt_kind",
        "idx_reviews_attempt",
        "idx_finish_captures_attempt",
        "idx_gate_results_attempt",
    }
    assert expected.issubset(indexes)

    plan = " ".join(
        row["detail"]
        for row in conn.execute(
            "EXPLAIN QUERY PLAN SELECT path FROM artifacts WHERE attempt_id = 1 AND kind = 'pixel'"
        ).fetchall()
    )
    assert "idx_artifacts_attempt_kind" in plan
    conn.close()


def test_status_metrics_and_lineage_use_bounded_query_counts(tmp_path: Path, monkeypatch, capsys) -> None:
    db_path = tmp_path / "foundry.db"
    _seed_catalog(db_path, n_runs=40)

    queries: list[str] = []
    real_init = db.init_db

    def traced_init(_path=None):
        conn = real_init(db_path)
        conn.set_trace_callback(lambda sql: queries.append(sql) if sql.lstrip().upper().startswith("SELECT") else None)
        return conn

    monkeypatch.setattr(db, "init_db", traced_init)

    # cmd_status across 40 runs should execute O(1) SELECTs (not 160+)
    queries.clear()
    cli.cmd_status(argparse.Namespace(subject=None, verbose=False))
    status_out = capsys.readouterr().out
    assert "FOUNDRY OPERATOR DASHBOARD" in status_out
    assert "silhouette_drift" in status_out
    assert len(queries) <= 12, f"cmd_status issued too many SELECTs: {len(queries)}"

    # cmd_metrics across 40 runs should execute O(1) SELECTs (not 240+)
    queries.clear()
    cli.cmd_metrics(argparse.Namespace(run_id=None))
    metrics_out = capsys.readouterr().out
    assert "THROUGHPUT METRICS" in metrics_out
    assert "Runs: 40" in metrics_out
    assert len(queries) <= 12, f"cmd_metrics issued too many SELECTs: {len(queries)}"

    # run_lineage_summary should execute O(1) SELECTs across all 8 directions
    conn = traced_init()
    queries.clear()
    summary = decisions.run_lineage_summary(conn, "run_000")
    assert summary["run"]["id"] == "run_000"
    assert len(summary["directions"]["front"]) == 1
    assert summary["directions"]["front"][0]["is_winner"] is True
    assert len(queries) <= 6, f"run_lineage_summary issued too many SELECTs: {len(queries)}"
    conn.close()
