import io
import json
import os
import signal
import subprocess
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from types import ModuleType
from unittest.mock import patch

import callsh_file
import callsh_process
from callsh import (
    OPERATIONS,
    CallshError,
    Parameter,
    execute,
    load_operations,
    parse,
    validate,
)


class CommandTests(unittest.TestCase):
    def validated(self, line):
        action, arguments = parse(line)
        return validate(OPERATIONS[action].parameters, arguments)

    def test_argument_order_and_default(self):
        first = self.validated("file.copy source=a.txt destination=b.txt")
        second = self.validated("file.copy destination=b.txt source=a.txt")
        self.assertEqual(first, second)
        self.assertEqual(
            first, {"source": "a.txt", "destination": "b.txt", "force": False}
        )

    def test_action_paths_map_to_operation_functions(self):
        registered = {path: operation.handler for path, operation in OPERATIONS.items()}
        self.assertEqual(
            registered,
            {
                "file.copy": callsh_file.copy,
                "file.list": callsh_file.list,
                "process.run": callsh_process.run,
            },
        )

    def test_action_paths_and_string_values(self):
        for literal, expected in [
            ('"hello world.txt"', "hello world.txt"),
            ('"a=b.txt"', "a=b.txt"),
            ("a=b.txt", "a=b.txt"),
            ("-draft.txt", "-draft.txt"),
            ('""', ""),
            (r'"a quote: \" and a slash: \\"', 'a quote: " and a slash: \\'),
        ]:
            with self.subTest(literal=literal):
                action, arguments = parse(f"example.any.depth.action key={literal}")
                self.assertEqual(action, "example.any.depth.action")
                self.assertEqual(arguments[0].name, "key")
                self.assertEqual(arguments[0].value, expected)

    def test_booleans_use_exact_literals(self):
        self.assertIs(self.validated("file.list path=. recursive=true")["recursive"], True)
        self.assertIs(self.validated("file.list path=. recursive=false")["recursive"], False)
        for value in ("True", "FALSE", "yes", "1", '"true"', '""'):
            with self.subTest(value=value):
                with self.assertRaisesRegex(CallshError, "must be true or false"):
                    self.validated(f"file.list path=. recursive={value}")

    def test_schema_errors(self):
        for line, message in [
            ("file.list path=. path=..", "duplicate argument 'path'"),
            ("file.list path=. rec=true", "unknown argument 'rec'"),
            ("file.copy source=a.txt", "missing required argument 'destination'"),
            ("file.move source=a.txt", "unknown action 'file.move'"),
        ]:
            with self.subTest(line=line):
                with self.assertRaisesRegex(CallshError, message):
                    execute(line)

    def test_alternative_and_malformed_syntax_is_rejected(self):
        for arguments in (
            ".",
            "-a",
            "--path=.",
            "--path .",
            "path=. --",
            "path= .",
            "path=",
            'path="unclosed',
            'path="value"suffix',
            "path='value'",
        ):
            with self.subTest(arguments=arguments):
                with self.assertRaisesRegex(CallshError, "expected a named argument"):
                    parse(f"file.list {arguments}")


class RegistrationTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.manifest = Path(directory.name) / "operations.toml"
        self.module = ModuleType("callsh_test_operations")
        modules = patch.dict(sys.modules, {self.module.__name__: self.module})
        modules.start()
        self.addCleanup(modules.stop)

    def load(self, entries):
        self.manifest.write_text(f"[operations]\n{entries}\n", encoding="utf-8")
        return load_operations(self.manifest)

    def test_file_operation_schemas_are_inferred_from_signatures(self):
        self.assertEqual(
            OPERATIONS["file.copy"].parameters,
            {
                "source": Parameter(str),
                "destination": Parameter(str),
                "force": Parameter(bool, default=False),
            },
        )
        self.assertEqual(
            OPERATIONS["file.list"].parameters,
            {"path": Parameter(str), "recursive": Parameter(bool, default=False)},
        )

    def test_exposes_only_functions_in_the_manifest(self):
        def echo(*, message: "str", loud: "bool" = False):
            print(message.upper() if loud else message)

        self.module.echo = echo
        self.module.hidden = echo
        operations = self.load('"example.echo" = "callsh_test_operations.echo"')
        self.assertIs(operations["example.echo"].handler, echo)

        output = io.StringIO()
        with patch("callsh.OPERATIONS", operations), redirect_stdout(output):
            execute('example.echo message="hello world" loud=true')
            with self.assertRaisesRegex(CallshError, "missing required argument 'message'"):
                execute("example.echo")
            with self.assertRaisesRegex(CallshError, "unknown action 'example.hidden'"):
                execute("example.hidden message=hello")
        self.assertEqual(output.getvalue(), "HELLO WORLD\n")

    def test_new_registry_infers_an_updated_signature(self):
        def original(*, message: str):
            print(message)

        def revised(*, message: str, loud: bool = True, prefix: str = ""):
            print(prefix + (message.upper() if loud else message))

        self.module.echo = original
        before = self.load('"example.echo" = "callsh_test_operations.echo"')
        self.module.echo = revised
        after = load_operations(self.manifest)

        self.assertEqual(before["example.echo"].parameters, {"message": Parameter(str)})
        self.assertEqual(
            after["example.echo"].parameters,
            {
                "message": Parameter(str),
                "loud": Parameter(bool, default=True),
                "prefix": Parameter(str, default=""),
            },
        )
        output = io.StringIO()
        with patch("callsh.OPERATIONS", after), redirect_stdout(output):
            execute("example.echo message=hello")
            execute("example.echo message=hello prefix=tag: loud=false")
        self.assertEqual(output.getvalue(), "HELLO\ntag:hello\n")

    def test_rejects_invalid_manifests(self):
        with self.assertRaisesRegex(CallshError, "could not load operation manifest"):
            load_operations(self.manifest)
        for text, message in [
            ("[operations", "could not load operation manifest"),
            ("operations = []", r"expected an \[operations\] table"),
        ]:
            with self.subTest(text=text):
                self.manifest.write_text(text, encoding="utf-8")
                with self.assertRaisesRegex(CallshError, message):
                    load_operations(self.manifest)

    def test_rejects_invalid_action_paths_and_function_targets(self):
        self.module.builtin = len
        for entry, message in [
            ('"example..echo" = "callsh_test_operations.echo"', "invalid action path"),
            ('"example.echo" = 1', "invalid function path"),
            ('"example.echo" = "echo"', "invalid function path"),
            ('"example.echo" = ".echo"', "invalid function path"),
            ('"example.echo" = "callsh_test_operations.echo()"', "invalid function path"),
            (
                '"example.echo" = "callsh_nonexistent_module.echo"',
                "could not import module",
            ),
            (
                '"example.echo" = "callsh_test_operations.missing"',
                "function .* was not found",
            ),
            (
                '"example.echo" = "callsh_test_operations.builtin"',
                "must be a synchronous, non-generator Python function",
            ),
        ]:
            with self.subTest(entry=entry):
                with self.assertRaisesRegex(CallshError, message):
                    self.load(entry)

    def test_rejects_unsupported_parameter_signatures(self):
        def positional_only(value: str, /):
            pass

        def positional(value: str):
            pass

        def varargs(*values: str):
            pass

        def kwargs(**values: str):
            pass

        def unicode_name(*, café: str):
            pass

        def untyped(*, value):
            pass

        def integer(*, value: int):
            pass

        def union(*, value: str | bool):
            pass

        def generic(*, value: list[str]):
            pass

        def invalid_default(*, value: bool = 1):
            pass

        async def coroutine(*, value: str):
            pass

        for handler, message in [
            (positional_only, "must be keyword-only"),
            (positional, "must be keyword-only"),
            (varargs, "must be keyword-only"),
            (kwargs, "must be keyword-only"),
            (unicode_name, "invalid parameter name"),
            (untyped, "needs a type annotation"),
            (integer, "unsupported type"),
            (union, "unsupported type"),
            (generic, "unsupported type"),
            (invalid_default, "default for parameter 'value' must be bool"),
            (coroutine, "must be a synchronous, non-generator Python function"),
        ]:
            with self.subTest(handler=handler.__name__):
                self.module.echo = handler
                with self.assertRaisesRegex(CallshError, message):
                    self.load('"example.echo" = "callsh_test_operations.echo"')


class FileTests(unittest.TestCase):
    def test_operation_functions_can_be_called_directly(self):
        with TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            source = root / "source.txt"
            destination = root / "destination.txt"
            source.write_bytes(b"contents")
            (root / "nested").mkdir()
            (root / "nested" / "child.txt").touch()

            callsh_file.copy(source=str(source), destination=str(destination))
            self.assertEqual(destination.read_bytes(), b"contents")
            with self.assertRaisesRegex(callsh_file.FileOperationError, "already exists"):
                callsh_file.copy(source=str(source), destination=str(destination))

            output = io.StringIO()
            with redirect_stdout(output):
                callsh_file.list(path=str(root))
            self.assertEqual(
                output.getvalue().splitlines(), ["destination.txt", "nested", "source.txt"]
            )

    def test_operation_functions_reject_positional_arguments(self):
        with self.assertRaises(TypeError):
            callsh_file.copy("source.txt", "destination.txt")
        with self.assertRaises(TypeError):
            callsh_file.list(".")

    def test_copy_and_overwrite_protection(self):
        with TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            source = root / "hello world.txt"
            destination = root / "-result=copy.txt"
            source.write_bytes(b"\x00original")
            command = (
                f'file.copy destination="{destination.as_posix()}" '
                f'source="{source.as_posix()}"'
            )
            execute(command)
            self.assertEqual(destination.read_bytes(), b"\x00original")

            source.write_bytes(b"updated")
            with self.assertRaisesRegex(CallshError, "destination already exists"):
                execute(command)
            self.assertEqual(destination.read_bytes(), b"\x00original")

            execute(f"{command} force=true")
            self.assertEqual(destination.read_bytes(), b"updated")

    def test_interrupted_copy_preserves_destination(self):
        with TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            source = root / "source"
            destination = root / "destination"
            source.write_bytes(b"new")
            destination.write_bytes(b"original")

            def fail_after_writing(_source, staged):
                staged.write_bytes(b"partial")
                raise OSError("write failed")

            with patch("callsh_file.shutil.copyfile", side_effect=fail_after_writing):
                with self.assertRaisesRegex(OSError, "write failed"):
                    execute(
                        f'file.copy source="{source.as_posix()}" '
                        f'destination="{destination.as_posix()}" force=true'
                    )
            self.assertEqual(destination.read_bytes(), b"original")
            self.assertCountEqual(root.iterdir(), [source, destination])

    def test_list_shallow_and_recursive(self):
        with TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            (root / "nested").mkdir()
            (root / "nested" / "child.txt").touch()
            (root / ".hidden").touch()
            command = f'file.list path="{root.as_posix()}"'

            for suffix, expected in (
                ("", [".hidden", "nested"]),
                (" recursive=true", [".hidden", "nested", str(Path("nested/child.txt"))]),
            ):
                with self.subTest(suffix=suffix):
                    output = io.StringIO()
                    with redirect_stdout(output):
                        execute(command + suffix)
                    self.assertEqual(output.getvalue().splitlines(), expected)


class ProcessTests(unittest.TestCase):
    def test_process_schema_is_inferred_from_signature(self):
        self.assertEqual(
            OPERATIONS["process.run"].parameters,
            {"program": Parameter(str), "args": Parameter(str, default="[]")},
        )
        with self.assertRaisesRegex(CallshError, "missing required argument 'program'"):
            execute("process.run")

    def test_runs_program_without_arguments_by_default(self):
        with patch("callsh_process.subprocess.run") as child:
            self.assertIsNone(execute("process.run program=example"))
        child.assert_called_once_with(["example"], shell=False, check=True)

    def test_preserves_arguments_and_inherits_process_context(self):
        argv = ["--flag", "two words", "name=value", 'say "hello"', r"a\b", ""]
        command = f"process.run program=example args={json.dumps(json.dumps(argv))}"
        with patch("callsh_process.subprocess.run") as child:
            execute(command)
        child.assert_called_once_with(["example", *argv], shell=False, check=True)

    def test_rejects_invalid_inputs_without_starting_child(self):
        with patch("callsh_process.subprocess.run") as child:
            with self.assertRaisesRegex(CallshError, "program must be a non-empty"):
                execute('process.run program=""')
            for args, message in [
                ("[", "could not parse args as JSON"),
                ("{}", "args must be a JSON array of strings"),
                ('"arg"', "args must be a JSON array of strings"),
                ('["arg", 1]', "args must be a JSON array of strings"),
            ]:
                with self.subTest(args=args), self.assertRaisesRegex(CallshError, message):
                    execute(f"process.run program=example args={json.dumps(args)}")
        child.assert_not_called()

    def test_bare_program_names_are_not_executed(self):
        with patch("callsh_process.subprocess.run") as child:
            for command in ("python", "git status", "ls -la"):
                with self.subTest(command=command), self.assertRaises(CallshError):
                    execute(command)
        child.assert_not_called()

    def test_reports_launch_failures_and_interruptions(self):
        previous_handler = signal.getsignal(signal.SIGINT)
        for error, message in [
            (FileNotFoundError(), "program not found: 'example'"),
            (PermissionError(), "permission denied executing program 'example'"),
            (
                OSError("invalid executable"),
                "could not start program 'example': invalid executable",
            ),
            (KeyboardInterrupt(), "program 'example' interrupted"),
        ]:
            with self.subTest(error=type(error).__name__):
                with patch("callsh_process.subprocess.run", side_effect=error):
                    with self.assertRaisesRegex(CallshError, message):
                        execute("process.run program=example")
                self.assertIs(signal.getsignal(signal.SIGINT), previous_handler)


class ReplTests(unittest.TestCase):
    def test_errors_do_not_end_the_session_and_eof_exits(self):
        script = Path(__file__).resolve().with_name("callsh.py")
        with TemporaryDirectory() as temporary_directory:
            working_directory = Path(temporary_directory)
            (working_directory / "operations.toml").write_text("[invalid", encoding="utf-8")
            (working_directory / "listing").mkdir()
            (working_directory / "listing" / "sample.txt").touch()
            result = subprocess.run(
                [sys.executable, str(script)],
                cwd=temporary_directory,
                input='file.list path=. recursive=yes\nfile.list path=""\nfile.list path=listing\n',
                capture_output=True,
                text=True,
                check=True,
                timeout=10,
            )

        self.assertEqual(
            result.stdout,
            "Callsh — An experimental function-oriented shell\n"
            "callsh> callsh> callsh> sample.txt\n"
            "callsh> \n",
        )
        self.assertEqual(
            result.stderr,
            "error: argument 'recursive' must be true or false\n"
            "error: path must be a non-empty directory path\n",
        )

    def test_child_output_and_nonzero_status_return_to_repl(self):
        script = Path(__file__).resolve().with_name("callsh.py")
        program = json.dumps(sys.executable, ensure_ascii=False)
        code = (
            "import os, sys\n"
            "from pathlib import Path\n"
            "print(os.environ['CALLSH_TEST_CHILD_MESSAGE'])\n"
            "print(Path('marker.txt').read_text(encoding='utf-8'), file=sys.stderr)\n"
            "sys.exit(7)\n"
        )
        args = json.dumps(json.dumps(["-c", code]))
        with TemporaryDirectory() as temporary_directory:
            (Path(temporary_directory) / "marker.txt").write_text(
                "child stderr", encoding="utf-8"
            )
            result = subprocess.run(
                [sys.executable, str(script)],
                cwd=temporary_directory,
                env={**os.environ, "CALLSH_TEST_CHILD_MESSAGE": "child stdout"},
                input=f"process.run program={program} args={args}\nfile.list path=.\n",
                capture_output=True,
                text=True,
                check=True,
                timeout=10,
            )

        self.assertEqual(
            result.stdout,
            "Callsh — An experimental function-oriented shell\n"
            "callsh> child stdout\n"
            "callsh> marker.txt\n"
            "callsh> \n",
        )
        self.assertEqual(
            result.stderr,
            f"child stderr\nerror: program {sys.executable!r} returned status 7\n",
        )

    def test_invalid_manifest_is_reported_before_the_repl_starts(self):
        source = Path(__file__).resolve().with_name("callsh.py")
        with TemporaryDirectory() as temporary_directory:
            directory = Path(temporary_directory)
            script = directory / source.name
            script.write_bytes(source.read_bytes())
            manifest = directory / "operations.toml"
            manifest.write_text(
                '[operations]\n"example.echo" = ".echo"\n', encoding="utf-8"
            )
            result = subprocess.run(
                [sys.executable, str(script)],
                input="",
                capture_output=True,
                text=True,
                timeout=10,
            )

        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("operation 'example.echo': invalid function path", result.stderr)
        self.assertNotIn("Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()
