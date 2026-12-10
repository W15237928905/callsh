"""A small, function-oriented command-line experiment."""

import inspect
import re
import sys
import tomllib
from dataclasses import dataclass
from importlib import import_module
from keyword import iskeyword
from pathlib import Path
from typing import Callable, get_type_hints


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
        raise CallshError("expected an action path such as namespace.action")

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


def _load_operation(target: object) -> Operation:
    if (
        not isinstance(target, str)
        or "." not in target
        or not all(
            part.isidentifier() and not iskeyword(part) for part in target.split(".")
        )
    ):
        raise CallshError(f"invalid function path {target!r}; expected module.function")

    module_name, _, function_name = target.rpartition(".")
    try:
        module = import_module(module_name)
    except Exception as error:
        raise CallshError(f"could not import module {module_name!r}: {error}") from error

    try:
        handler = getattr(module, function_name)
    except AttributeError as error:
        raise CallshError(f"function {target!r} was not found") from error
    if (
        not inspect.isfunction(handler)
        or inspect.iscoroutinefunction(handler)
        or inspect.isgeneratorfunction(handler)
        or inspect.isasyncgenfunction(handler)
    ):
        raise CallshError(f"{target!r} must be a synchronous, non-generator Python function")

    try:
        signature = inspect.signature(handler, follow_wrapped=False)
        hints = get_type_hints(handler, include_extras=True)
    except Exception as error:
        raise CallshError(f"could not inspect function {target!r}: {error}") from error

    parameters = {}
    for name, parameter in signature.parameters.items():
        if not re.fullmatch(IDENTIFIER, name):
            raise CallshError(f"invalid parameter name {name!r}")
        if parameter.kind is not inspect.Parameter.KEYWORD_ONLY:
            raise CallshError(f"parameter {name!r} must be keyword-only")
        if name not in hints:
            raise CallshError(f"parameter {name!r} needs a type annotation")
        kind = hints[name]
        if kind is not str and kind is not bool:
            raise CallshError(f"unsupported type for parameter {name!r}: {kind!r}")

        default = parameter.default
        if default is inspect.Parameter.empty:
            parameters[name] = Parameter(kind)
        elif type(default) is kind:
            parameters[name] = Parameter(kind, default)
        else:
            raise CallshError(f"default for parameter {name!r} must be {kind.__name__}")

    return Operation(parameters, handler)


def load_operations(config_path: str | Path) -> dict[str, Operation]:
    """Load operations from a trusted local manifest."""
    path = Path(config_path)
    try:
        with path.open("rb") as manifest:
            entries = tomllib.load(manifest).get("operations")
    except (OSError, tomllib.TOMLDecodeError, UnicodeDecodeError) as error:
        raise CallshError(f"could not load operation manifest {path}: {error}") from error
    if not isinstance(entries, dict):
        raise CallshError(f"{path}: expected an [operations] table")

    operations = {}
    for action, target in entries.items():
        try:
            if not ACTION_PATH.fullmatch(action):
                raise CallshError("invalid action path")
            operations[action] = _load_operation(target)
        except CallshError as error:
            raise CallshError(f"{path}: operation {action!r}: {error}") from error
    return operations


try:
    OPERATIONS = load_operations(Path(__file__).resolve().with_name("operations.toml"))
except CallshError as error:
    if __name__ == "__main__":
        sys.exit(f"error: {error}")
    raise


def execute(line: str) -> None:
    action, arguments = parse(line)
    if action not in OPERATIONS:
        raise CallshError(f"unknown action {action!r}")
    operation = OPERATIONS[action]
    values = validate(operation.parameters, arguments)
    try:
        operation.handler(**values)
    except ValueError as error:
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
