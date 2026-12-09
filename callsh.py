"""A small, function-oriented command-line experiment."""

import os
import re
import shutil
import stat
import sys
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Callable


class CallshError(ValueError):
    """An error in a Callsh command."""


IDENTIFIER = r"[A-Za-z_][A-Za-z0-9_]*"
ACTION_PATH = re.compile(rf"{IDENTIFIER}(?:\.{IDENTIFIER})*")
NAMED_ARGUMENT = re.compile(
    rf"\s*(?P<name>{IDENTIFIER})="
    r"""(?:"(?P<quoted>(?:[^"\\]|\\["\\])*)"|(?P<bare>[^\s"']+))(?=\s|$)"""
)


@dataclass(frozen=True)
class Argument:
    name: str
    value: str
    quoted: bool


def parse(line: str) -> tuple[str, list[Argument]]:
    parts = line.strip().split(maxsplit=1)
    if not parts or not ACTION_PATH.fullmatch(parts[0]):
        raise CallshError("expected an action path such as file.list")

    arguments = []
    remainder = parts[1] if len(parts) == 2 else ""
    offset = 0
    while offset < len(remainder):
        match = NAMED_ARGUMENT.match(remainder, offset)
        if match is None:
            near = remainder[offset:].split(maxsplit=1)[0]
            raise CallshError(f"expected a named argument (key=value) near {near!r}")

        quoted = match["quoted"]
        if quoted is None:
            argument = Argument(match["name"], match["bare"], quoted=False)
        else:
            value = re.sub(r'\\(["\\])', r"\1", quoted)
            argument = Argument(match["name"], value, quoted=True)
        arguments.append(argument)
        offset = match.end()

    return parts[0], arguments


@dataclass(frozen=True)
class Parameter:
    kind: type[str] | type[bool]
    default: str | bool | None = None


def validate(
    parameters: dict[str, Parameter], arguments: list[Argument]
) -> dict[str, str | bool]:
    values: dict[str, str | bool] = {}
    for argument in arguments:
        name = argument.name
        if name in values:
            raise CallshError(f"duplicate argument {name!r}")
        if name not in parameters:
            raise CallshError(f"unknown argument {name!r}")

        if parameters[name].kind is bool:
            if argument.quoted or argument.value not in ("true", "false"):
                raise CallshError(f"argument {name!r} must be true or false")
            values[name] = argument.value == "true"
        else:
            values[name] = argument.value

    for name, parameter in parameters.items():
        if name not in values:
            if parameter.default is None:
                raise CallshError(f"missing required argument {name!r}")
            values[name] = parameter.default
    return values


def copy_file(source: str, destination: str, force: bool) -> None:
    if not source or not destination:
        raise CallshError("source and destination must be non-empty file paths")

    source_path = Path(source)
    destination_path = Path(destination)
    exists_message = (
        f"destination already exists: {destination!r}. Use force=true to replace it."
    )
    if not force and os.path.lexists(destination_path):
        raise CallshError(exists_message)

    source_stat = source_path.stat()
    if not stat.S_ISREG(source_stat.st_mode):
        raise CallshError(f"source is not a regular file: {source!r}")

    if force:
        try:
            destination_stat = destination_path.stat()
        except FileNotFoundError:
            pass
        else:
            if os.path.samestat(source_stat, destination_stat):
                raise CallshError("source and destination refer to the same file")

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
                raise CallshError(exists_message) from None


def raise_walk_error(error: OSError) -> None:
    raise error


def list_files(path: str, recursive: bool) -> None:
    if not path:
        raise CallshError("path must be a non-empty directory path")

    directory = Path(path)
    for root, directories, files in os.walk(directory, onerror=raise_walk_error):
        relative_root = Path(root).relative_to(directory)
        for name in sorted(directories + files):
            print(relative_root / name)
        if not recursive:
            break
        directories.sort()


@dataclass(frozen=True)
class Operation:
    parameters: dict[str, Parameter]
    handler: Callable[..., None]


OPERATIONS = {
    "file.copy": Operation(
        {
            "source": Parameter(str),
            "destination": Parameter(str),
            "force": Parameter(bool, default=False),
        },
        copy_file,
    ),
    "file.list": Operation(
        {"path": Parameter(str), "recursive": Parameter(bool, default=False)},
        list_files,
    ),
}


def execute(line: str) -> None:
    action, arguments = parse(line)
    if action not in OPERATIONS:
        raise CallshError(f"unknown action {action!r}")
    operation = OPERATIONS[action]
    operation.handler(**validate(operation.parameters, arguments))


def main() -> None:
    print("Callsh — An experimental function-oriented shell")
    while True:
        try:
            line = input("callsh> ")
        except EOFError:
            print()
            return
        if line.strip():
            try:
                execute(line)
            except (OSError, ValueError) as error:
                print(f"error: {error}", file=sys.stderr)


if __name__ == "__main__":
    main()
