"""Unit tests for file storage, naming conventions, and sanitization."""

import os
from datetime import datetime
import pytest
from app.utils.file_storage import (
    generate_saved_filename,
    save_file,
)


def test_generate_saved_filename_sanitizes_traversal_and_defaults_extension():
    fixed_time = datetime(2026, 9, 24, 15, 30, 45, 123456)

    filename = generate_saved_filename(
        sender_staff_id="../../evil",
        original_filename="../../etc/passwd",
        timestamp=fixed_time,
        default_ext=".bin",
    )

    assert filename == "20260924_153045_evil.bin"


def test_generate_saved_filename():
    fixed_time = datetime(2026, 9, 24, 15, 30, 45, 123456)
    filename = generate_saved_filename(
        sender_staff_id="staff-001",
        original_filename="document.pdf",
        timestamp=fixed_time,
    )
    assert filename == "20260924_153045_-001.pdf"


def test_generate_saved_filename_truncates_to_last_four_chars():
    fixed_time = datetime(2026, 9, 24, 15, 30, 45, 123456)

    long_id = generate_saved_filename(
        sender_staff_id="1234567890123456",
        original_filename="document.pdf",
        timestamp=fixed_time,
    )
    assert long_id == "20260924_153045_3456.pdf"

    short_id = generate_saved_filename(
        sender_staff_id="manager4521",
        original_filename="document.pdf",
        timestamp=fixed_time,
    )
    assert short_id == "20260924_153045_4521.pdf"


def test_generate_saved_filename_keeps_ids_shorter_than_four_chars():
    fixed_time = datetime(2026, 9, 24, 15, 30, 45, 123456)
    filename = generate_saved_filename(
        sender_staff_id="abc",
        original_filename="document.pdf",
        timestamp=fixed_time,
    )
    assert filename == "20260924_153045_abc.pdf"


def test_generate_saved_filename_truncates_after_sanitizing():
    fixed_time = datetime(2026, 9, 24, 15, 30, 45, 123456)
    # Trailing space is stripped before slicing, so the suffix keeps four
    # real characters instead of fewer plus a trailing blank.
    filename = generate_saved_filename(
        sender_staff_id="abc def ",
        original_filename="document.pdf",
        timestamp=fixed_time,
    )
    assert filename == "20260924_153045_ def.pdf"


def test_generate_saved_filename_without_sender_id():
    fixed_time = datetime(2026, 9, 24, 15, 30, 45, 123456)
    filename = generate_saved_filename(
        sender_staff_id=None,
        original_filename="document.pdf",
        timestamp=fixed_time,
    )
    assert filename == "20260924_153045.pdf"


def test_generate_saved_filename_with_empty_sender_id():
    fixed_time = datetime(2026, 9, 24, 15, 30, 45, 123456)
    filename = generate_saved_filename(
        sender_staff_id="   ",
        original_filename="document.pdf",
        timestamp=fixed_time,
    )
    assert filename == "20260924_153045.pdf"


def _write_temp_file(tmp_path, name):
    temp_file = tmp_path / name
    temp_file.write_text(name)
    return str(temp_file)


def test_save_file_default_uses_date_directory(tmp_path):
    output_dir = tmp_path / "storage"
    fixed_time = datetime(2026, 9, 24, 15, 30, 45, 123456)

    saved_path = save_file(
        temp_path=_write_temp_file(tmp_path, "temp1.tmp"),
        output_dir=str(output_dir),
        sender_staff_id="staff-001",
        original_filename="data.txt",
        timestamp=fixed_time,
    )

    assert saved_path == str(output_dir / "2026-09-24" / "20260924_153045_-001.txt")
    assert os.path.exists(saved_path)


def test_save_file_flat_writes_output_root(tmp_path):
    output_dir = tmp_path / "storage"
    fixed_time = datetime(2026, 9, 24, 15, 30, 45, 123456)

    saved_path = save_file(
        temp_path=_write_temp_file(tmp_path, "temp1.tmp"),
        output_dir=str(output_dir),
        sender_staff_id="staff-001",
        original_filename="data.txt",
        timestamp=fixed_time,
        flat=True,
    )

    assert saved_path == str(output_dir / "20260924_153045_-001.txt")
    assert os.path.exists(saved_path)
    assert not (output_dir / "2026-09-24").exists()


def test_save_file_date_directory_matches_filename_timestamp(tmp_path):
    output_dir = tmp_path / "storage"
    # Close to midnight: the date directory and the filename must both come
    # from the same timestamp value, not from separate clock reads.
    fixed_time = datetime(2026, 9, 24, 23, 59, 59, 999999)

    saved_path = save_file(
        temp_path=_write_temp_file(tmp_path, "temp1.tmp"),
        output_dir=str(output_dir),
        sender_staff_id="staff-001",
        original_filename="data.txt",
        timestamp=fixed_time,
    )

    assert saved_path == str(output_dir / "2026-09-24" / "20260924_235959_-001.txt")


def test_save_file_collision_in_date_directory(tmp_path):
    output_dir = tmp_path / "storage"
    fixed_time = datetime(2026, 9, 24, 15, 30, 45, 123456)

    saved_path1 = save_file(
        temp_path=_write_temp_file(tmp_path, "temp1.tmp"),
        output_dir=str(output_dir),
        sender_staff_id="staff-001",
        original_filename="data.txt",
        timestamp=fixed_time,
    )
    saved_path2 = save_file(
        temp_path=_write_temp_file(tmp_path, "temp2.tmp"),
        output_dir=str(output_dir),
        sender_staff_id="staff-001",
        original_filename="data.txt",
        timestamp=fixed_time,
    )

    assert saved_path1 == str(output_dir / "2026-09-24" / "20260924_153045_-001.txt")
    assert saved_path2 == str(output_dir / "2026-09-24" / "20260924_153045_-001_1.txt")
    assert os.path.exists(saved_path1)
    assert os.path.exists(saved_path2)


def test_save_file_collision_in_flat_mode(tmp_path):
    output_dir = tmp_path / "storage"
    fixed_time = datetime(2026, 9, 24, 15, 30, 45, 123456)

    saved_path1 = save_file(
        temp_path=_write_temp_file(tmp_path, "temp1.tmp"),
        output_dir=str(output_dir),
        sender_staff_id="staff-001",
        original_filename="data.txt",
        timestamp=fixed_time,
        flat=True,
    )
    saved_path2 = save_file(
        temp_path=_write_temp_file(tmp_path, "temp2.tmp"),
        output_dir=str(output_dir),
        sender_staff_id="staff-001",
        original_filename="data.txt",
        timestamp=fixed_time,
        flat=True,
    )

    assert saved_path1 == str(output_dir / "20260924_153045_-001.txt")
    assert saved_path2 == str(output_dir / "20260924_153045_-001_1.txt")
    assert not (output_dir / "2026-09-24").exists()


def test_save_file_without_sender_id_uses_date_directory(tmp_path):
    output_dir = tmp_path / "storage"
    fixed_time = datetime(2026, 9, 24, 15, 30, 45, 123456)

    saved_path = save_file(
        temp_path=_write_temp_file(tmp_path, "temp1.tmp"),
        output_dir=str(output_dir),
        sender_staff_id=None,
        original_filename="data.txt",
        timestamp=fixed_time,
    )

    assert saved_path == str(output_dir / "2026-09-24" / "20260924_153045.txt")
    assert os.path.exists(saved_path)
