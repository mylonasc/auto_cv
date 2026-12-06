"""First-boot master seeding keeps a fresh checkout self-contained.

A fresh clone ships the two templates and the tracked initial-master
snapshot but no runtime data dir. Requesting a missing master seeds it
deterministically from shipped assets instead of 404ing; existing files
and other versions/candidates keep their previous behavior.
"""

import json

import pytest

from server_application.backend.repositories import CVRepository
from src.cv_storage import cv_version_path, normalize_cv_data

CANDIDATE = "charilaos_mylonas"


def seed_snapshot():
    from src.paths import project_root
    return json.loads((project_root() / "assets" / "initial_master.json").read_text(encoding="utf-8"))


def test_missing_master_is_seeded_from_shipped_assets(tmp_path):
    repo = CVRepository(tmp_path)
    result = repo.get(CANDIDATE, "master")
    assert result == normalize_cv_data(seed_snapshot(), CANDIDATE)
    assert cv_version_path(tmp_path, CANDIDATE, "master").is_file()


def test_existing_master_is_never_overwritten(tmp_path):
    repo = CVRepository(tmp_path)
    edited = dict(seed_snapshot(), personal_statement="Edited statement")
    repo.save(CANDIDATE, "master", edited)
    assert repo.get(CANDIDATE, "master").personal_statement == "Edited statement"
    assert not list((tmp_path / CANDIDATE).glob("master.json.backup-*"))


def test_unknown_version_still_raises_not_found(tmp_path):
    repo = CVRepository(tmp_path)
    with pytest.raises(FileNotFoundError):
        repo.get(CANDIDATE, "no-such-version")


def test_seed_is_skipped_for_other_candidates(tmp_path):
    repo = CVRepository(tmp_path)
    with pytest.raises(FileNotFoundError):
        repo.get("someone_else", "master")
    assert not (tmp_path / "someone_else").exists()


def test_version_list_shows_seeded_master(tmp_path):
    repo = CVRepository(tmp_path)
    assert "master" in [row["id"] for row in repo.list(CANDIDATE)]
