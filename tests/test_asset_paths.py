import argparse
import subprocess
import sys

import pytest

from foundry import cli, db
from foundry.paths import InvalidAssetPath, asset_path, identifier
from pipeline import foundry_finish as finish


@pytest.mark.parametrize("name", ["front_left", "__contact_sheets__", "pack-v1.2", "A_v2"])
def test_portable_names(name):
    assert identifier(name) == name


@pytest.mark.parametrize("name", ["", "two words", "nested/name", "con", "aux.txt", "unfinished."])
def test_invalid_identifiers(name):
    with pytest.raises(InvalidAssetPath):
        identifier(name)


def test_real_cli_checks_names_before_registration():
    proc = subprocess.run(
        [sys.executable, "-m", "foundry.cli", "subject-add", "two words", "--name", "Two Words"],
        capture_output=True, text=True, check=False,
    )
    assert proc.returncode == 2
    assert "invalid identifier" in proc.stderr


def test_existing_registry_subject_rechecked_before_export(tmp_path, monkeypatch, registry, db_conn):
    registry.subject("Old Label")
    registry.run(subject_id="Old Label")
    monkeypatch.setattr(db, "init_db", lambda: db_conn)
    monkeypatch.setattr(db, "FOUNDRY_ROOT", tmp_path)
    for command in (cli.cmd_export, cli.cmd_ship_export):
        with pytest.raises(InvalidAssetPath):
            command(argparse.Namespace(run_id="run1", state="new", overwrite=True))
    assert not (tmp_path / "exports").exists()


def test_accepted_direction_checked_before_asset_copy(tmp_path, monkeypatch, registry, db_conn):
    registry.subject()
    registry.run()
    registry.attempt(direction="front left", state="accepted")
    monkeypatch.setattr(finish, "GODOT_PROJECT", tmp_path)
    with pytest.raises(InvalidAssetPath):
        finish.copy_assets(db_conn, "run1", "subj1")
    assert not (tmp_path / "assets").exists()


def test_capture_template_uses_validated_names(tmp_path, monkeypatch):
    monkeypatch.setattr(finish, "GODOT_PROJECT", tmp_path)
    (tmp_path / "scripts").mkdir()
    script = tmp_path / "scripts" / "auto_lab.gd"
    finish.write_auto_lab("hero", ["front_left"], "frame")
    text = script.read_text(encoding="utf-8")
    assert "res://assets/hero_sprites" in text and '"front_left"' in text
    assert "res://assets/hero_normals" in text and "frame" in text
    for args in (("Hero One", ["front"], "frame"), ("hero", ["front left"], "frame"),
                 ("hero", ["front"], "frame one")):
        with pytest.raises(InvalidAssetPath):
            finish.write_auto_lab(*args)
        assert script.read_text(encoding="utf-8") == text


def test_output_ancestors_must_be_ordinary_directories(tmp_path):
    assert asset_path(tmp_path, "exports", "hero") == tmp_path / "exports" / "hero"
    alias = tmp_path / "preview"
    alias.symlink_to(tmp_path / "exports", target_is_directory=True)
    with pytest.raises(InvalidAssetPath):
        asset_path(tmp_path, "preview", "hero")
    first = tmp_path / "one.png"
    first.touch()
    (tmp_path / "two.png").hardlink_to(first)
    with pytest.raises(InvalidAssetPath):
        asset_path(tmp_path, "one.png")
