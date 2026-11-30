"""Unit tests for the output storage probe and startup readiness check."""

from concurrent.futures import ThreadPoolExecutor
from unittest.mock import MagicMock

import pytest

from app.main import main
from app.utils import file_storage
from app.utils.file_storage import ensure_output_storage, probe_output_storage


def test_probe_creates_missing_tmp_and_leaves_it_empty(tmp_path):
    output_dir = tmp_path / "output"

    probe_output_storage(str(output_dir))

    tmp_dir = output_dir / ".tmp"
    assert tmp_dir.is_dir()
    assert list(tmp_dir.iterdir()) == []


def test_probe_keeps_other_tmp_files(tmp_path):
    output_dir = tmp_path / "output"
    tmp_dir = output_dir / ".tmp"
    tmp_dir.mkdir(parents=True)
    seeded = tmp_dir / "file_seed.tmp"
    seeded.write_bytes(b"in-flight")
    unknown = tmp_dir / "keep.dat"
    unknown.write_bytes(b"unknown")

    probe_output_storage(str(output_dir))

    assert seeded.exists()
    assert unknown.exists()
    assert list(tmp_dir.glob(".probe-*")) == []


def test_probe_raises_when_tmp_not_creatable(tmp_path):
    output_dir = tmp_path / "output"
    output_dir.mkdir()
    (output_dir / ".tmp").write_text("not a directory")

    with pytest.raises(OSError):
        probe_output_storage(str(output_dir))


def test_probe_raises_when_unlink_fails(tmp_path, monkeypatch):
    output_dir = tmp_path / "output"

    def deny_unlink(path):
        raise PermissionError("delete denied")

    monkeypatch.setattr(file_storage.os, "unlink", deny_unlink)

    with pytest.raises(OSError):
        probe_output_storage(str(output_dir))


def test_concurrent_probes_only_remove_own_files(tmp_path):
    output_dir = tmp_path / "output"
    tmp_dir = output_dir / ".tmp"
    tmp_dir.mkdir(parents=True)
    seeded = tmp_dir / "file_seed.tmp"
    seeded.write_bytes(b"in-flight")

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(
            pool.map(lambda _: probe_output_storage(str(output_dir)), range(8))
        )

    assert results == [None] * 8
    assert seeded.exists()
    assert list(tmp_dir.glob(".probe-*")) == []


def test_ensure_creates_output_and_clears_app_leftovers(tmp_path):
    output_dir = tmp_path / "output"
    tmp_dir = output_dir / ".tmp"
    tmp_dir.mkdir(parents=True)
    stale_download = tmp_dir / "file_a.tmp"
    stale_probe = tmp_dir / ".probe-old"
    unknown = tmp_dir / "other.dat"
    subdir = tmp_dir / "subdir"
    stale_download.write_bytes(b"a")
    stale_probe.write_bytes(b"p")
    unknown.write_bytes(b"o")
    subdir.mkdir()

    ensure_output_storage(str(output_dir))

    assert output_dir.is_dir()
    assert not stale_download.exists()
    assert not stale_probe.exists()
    assert unknown.exists()
    assert subdir.is_dir()
    assert list(tmp_dir.glob(".probe-*")) == []


def test_ensure_leaves_unknown_tmp_entries(tmp_path):
    output_dir = tmp_path / "output"
    tmp_dir = output_dir / ".tmp"
    tmp_dir.mkdir(parents=True)
    unknown = tmp_dir / "keep.dat"
    unknown.write_bytes(b"unknown")

    ensure_output_storage(str(output_dir))

    assert unknown.read_bytes() == b"unknown"


def test_ensure_raises_when_output_is_a_file(tmp_path):
    output_dir = tmp_path / "output"
    output_dir.write_text("not a directory")

    with pytest.raises(OSError):
        ensure_output_storage(str(output_dir))


def test_ensure_raises_when_cleanup_fails(tmp_path, monkeypatch):
    output_dir = tmp_path / "output"
    tmp_dir = output_dir / ".tmp"
    tmp_dir.mkdir(parents=True)
    (tmp_dir / "file_a.tmp").write_bytes(b"a")

    def deny_unlink(path):
        raise PermissionError("delete denied")

    monkeypatch.setattr(file_storage.os, "unlink", deny_unlink)

    with pytest.raises(OSError):
        ensure_output_storage(str(output_dir))


def test_main_exits_when_output_storage_unavailable(tmp_path, monkeypatch):
    monkeypatch.setenv("CLIENT_ID", "test_id")
    monkeypatch.setenv("CLIENT_SECRET", "test_secret")
    blocked = tmp_path / "blocked"
    blocked.write_text("not a directory")

    store_cls = MagicMock()
    service_cls = MagicMock()
    monkeypatch.setattr("app.main.MetadataStore", store_cls)
    monkeypatch.setattr("app.main.BotService", service_cls)

    with pytest.raises(SystemExit) as excinfo:
        main(["--output-dir", str(blocked)])

    assert excinfo.value.code == 1
    store_cls.assert_not_called()
    service_cls.assert_not_called()
