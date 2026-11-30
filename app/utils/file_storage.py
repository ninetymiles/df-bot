"""File storage utilities for sanitization, naming, and persisting downloaded files."""

import glob
import os
import re
import shutil
import tempfile
from datetime import datetime
from typing import Optional


TMP_DIRNAME = ".tmp"
PROBE_PREFIX = ".probe-"
DOWNLOAD_TEMP_GLOB = "file_*.tmp"


def probe_output_storage(output_dir: str) -> None:
    """Create, write, fsync, and remove a probe file on the output volume.

    A real write is required because metadata checks can hit client caches and
    falsely succeed on a sleeping volume. The probe file is removed with an
    explicit unlink so a failed delete surfaces instead of being masked by
    close-time cleanup. Only this probe's own file is touched: the function
    never scans or clears the temp directory.
    """
    tmp_dir = os.path.join(output_dir, TMP_DIRNAME)
    os.makedirs(tmp_dir, exist_ok=True)
    fd, path = tempfile.mkstemp(dir=tmp_dir, prefix=PROBE_PREFIX)
    with os.fdopen(fd, "wb") as f:
        f.write(b"1")
        f.flush()
        os.fsync(f.fileno())
    os.unlink(path)


def ensure_output_storage(output_dir: str) -> None:
    """Make the output volume ready at startup, or raise ``OSError``.

    Cleans only temp files this application creates (``file_*.tmp`` and
    ``.probe-*``); unknown entries stay untouched because the app cleans up
    what it can explain, not everything it finds. Deletion is not
    best-effort: a volume that can create but not delete files is treated as
    unavailable, so a failed unlink aborts startup.
    """
    tmp_dir = os.path.join(output_dir, TMP_DIRNAME)
    os.makedirs(output_dir, exist_ok=True)
    os.makedirs(tmp_dir, exist_ok=True)
    leftovers = glob.glob(os.path.join(tmp_dir, DOWNLOAD_TEMP_GLOB))
    leftovers += glob.glob(os.path.join(tmp_dir, PROBE_PREFIX + "*"))
    for path in leftovers:
        os.unlink(path)
    probe_output_storage(output_dir)


def sanitize_sender_id(sender_id: Optional[str]) -> str:
    """Sanitize sender staff id for safe filename usage.

    Returns an empty string when the id is missing or nothing survives
    sanitization. Callers use the empty string as the signal to omit the
    sender segment from the filename entirely.
    """
    if not sender_id:
        return ""
    # Remove characters invalid in filenames or dangerous for path traversal
    cleaned = re.sub(r'[\\/*?:"<>|\[\]\x00-\x1f]', '', sender_id).strip()
    # Strip leading/trailing dots or spaces
    return cleaned.strip('. ')


def sanitize_extension(original_filename: Optional[str], default_ext: str = "") -> str:
    """Extract and sanitize file extension from original filename."""
    if not original_filename:
        ext = default_ext
    else:
        # Strip path traversal and get extension
        base = os.path.basename(original_filename)
        _, ext = os.path.splitext(base)
        if not ext and default_ext:
            ext = default_ext

    if not ext:
        return ""

    if not ext.startswith("."):
        ext = "." + ext

    # Only allow alphanumeric extensions
    clean_ext = re.sub(r'[^a-zA-Z0-9.]', '', ext)
    return clean_ext


def generate_saved_filename(
    sender_staff_id: Optional[str],
    original_filename: Optional[str],
    timestamp: Optional[datetime] = None,
    default_ext: str = "",
) -> str:
    """Generate safe filename in format 'timestamp[_senderStaffId].ext'."""
    clean_sender_id = sanitize_sender_id(sender_staff_id)
    clean_ext = sanitize_extension(original_filename, default_ext=default_ext)

    ts = timestamp or datetime.now()
    # Format timestamp without milliseconds: YYYYMMDD_HHMMSS
    time_str = ts.strftime("%Y%m%d_%H%M%S")

    sender_suffix = f"_{clean_sender_id[-4:]}" if clean_sender_id else ""
    return f"{time_str}{sender_suffix}{clean_ext}"


def save_file(
    temp_path: str,
    output_dir: str,
    sender_staff_id: Optional[str],
    original_filename: Optional[str],
    timestamp: Optional[datetime] = None,
    default_ext: str = "",
    flat: bool = False,
) -> str:
    """Move a temporary file into the output directory with a formatted name.

    By default the file is stored under a ``YYYY-MM-DD`` subdirectory derived
    from the same timestamp used for the filename. ``flat=True`` keeps the
    legacy layout in the output root. Consumers pass an already-parsed flag;
    this module never reads environment variables.
    """
    ts = timestamp or datetime.now()
    target_dir = output_dir if flat else os.path.join(output_dir, ts.strftime("%Y-%m-%d"))
    os.makedirs(target_dir, exist_ok=True)

    filename = generate_saved_filename(
        sender_staff_id, original_filename, timestamp=ts, default_ext=default_ext
    )
    target_path = os.path.join(target_dir, filename)

    # Collision prevention if exact second collision occurs
    counter = 1
    base_name, ext = os.path.splitext(target_path)
    while os.path.exists(target_path):
        target_path = f"{base_name}_{counter}{ext}"
        counter += 1

    shutil.move(temp_path, target_path)
    return os.path.abspath(target_path)
