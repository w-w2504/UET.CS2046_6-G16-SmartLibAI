"""Copy a verified snapshot into the demo volume without changing active.json."""

import argparse
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from ai_library.snapshot_control import ID, control_lock, snapshot_lease
from ai_library.snapshot_validation import validate_snapshot_directory


def stage_snapshot(source: Path, root: Path, control: Path, snapshot_id: str) -> Path:
    if not ID.fullmatch(snapshot_id):
        raise ValueError("ID snapshot không hợp lệ")
    destination = root / snapshot_id
    with control_lock(control), snapshot_lease(control, snapshot_id, exclusive=True):
        if destination.exists() or destination.is_symlink():
            raise FileExistsError(f"Snapshot đã tồn tại: {snapshot_id}")
        # Keep the temporary directory on the same filesystem as the final ID.
        with TemporaryDirectory(prefix=".stage-", dir=root) as scratch:
            staged = Path(scratch) / snapshot_id
            shutil.copytree(source, staged, symlinks=True)
            validate_snapshot_directory(staged)
            staged.rename(destination)
    return destination


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("snapshot_id")
    args = parser.parse_args()
    print(stage_snapshot(
        args.source, Path(os.environ["SNAPSHOT_ROOT"]),
        Path(os.environ["CONTROL_ROOT"]), args.snapshot_id,
    ))
