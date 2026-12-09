import io
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from callsh import OPERATIONS, CallshError, execute, parse, validate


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


class FileTests(unittest.TestCase):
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

            with patch("callsh.shutil.copyfile", side_effect=fail_after_writing):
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


if __name__ == "__main__":
    unittest.main()
