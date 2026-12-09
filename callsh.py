"""A small, function-oriented command-line experiment."""

import re
import sys
from dataclasses import dataclass
from typing import Callable

import callsh_file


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
        callsh_file.copy,
    ),
    "file.list": Operation(
        {"path": Parameter(str), "recursive": Parameter(bool, default=False)},
        callsh_file.list,
    ),
}


def execute(line: str) -> None:
    action, arguments = parse(line)
    if action not in OPERATIONS:
        raise CallshError(f"unknown action {action!r}")
    operation = OPERATIONS[action]
    values = validate(operation.parameters, arguments)
    try:
        operation.handler(**values)
    except callsh_file.FileOperationError as error:
        raise CallshError(str(error)) from None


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
