"""File operations with keyword-only interfaces."""

import os
import shutil
import stat
from pathlib import Path
from tempfile import TemporaryDirectory


class FileOperationError(ValueError):
    """A file operation rejected its arguments or destination."""


def copy(*, source: str, destination: str, force: bool = False) -> None:
    if not source or not destination:
        raise FileOperationError("source and destination must be non-empty file paths")

    source_path = Path(source)
    destination_path = Path(destination)
    exists_message = (
        f"destination already exists: {destination!r}. Use force=true to replace it."
    )
    if not force and os.path.lexists(destination_path):
        raise FileOperationError(exists_message)

    source_stat = source_path.stat()
    if not stat.S_ISREG(source_stat.st_mode):
        raise FileOperationError(f"source is not a regular file: {source!r}")

    if force:
        try:
            destination_stat = destination_path.stat()
        except FileNotFoundError:
            pass
        else:
            if os.path.samestat(source_stat, destination_stat):
                raise FileOperationError("source and destination refer to the same file")

    # Stage in the destination directory so publication stays on one filesystem.
    with TemporaryDirectory(dir=destination_path.parent) as temporary_directory:
        staged = Path(temporary_directory) / "copy"
        shutil.copyfile(source_path, staged)
        if force:
            staged.replace(destination_path)
        else:
            try:
                os.link(staged, destination_path)
            except FileExistsError:
                raise FileOperationError(exists_message) from None


def _raise_walk_error(error: OSError) -> None:
    raise error


def list(*, path: str, recursive: bool = False) -> None:
    if not path:
        raise FileOperationError("path must be a non-empty directory path")

    directory = Path(path)
    for root, directories, files in os.walk(directory, onerror=_raise_walk_error):
        relative_root = Path(root).relative_to(directory)
        for name in sorted(directories + files):
            print(relative_root / name)
        if not recursive:
            break
        directories.sort()
