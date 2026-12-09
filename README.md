# Callsh — Rethinking Command-Line Syntax

[Chinese](README-zh.md)

**Commands are calls, not strings of flags.**

Callsh is a proof of concept for command-line syntax. Its interactive shell has
two operations, `file.copy` and `file.list`, to demonstrate the design.

## Why Callsh?

Traditional command lines offer several ways to express the same kind of input:
`-abc`, `-a -b -c`, `-avalue`, `-a value`, `--opt=value`, and `--opt value`.
Each program decides which forms it accepts and how positional operands are
interpreted. These conventions preserve decades of compatibility, make
frequent commands quick to type, and support a large ecosystem.

Callsh explores a different trade-off. Writing each parameter name takes more
keystrokes and makes the role of each value visible in the command itself.

## Commands as Function Calls

```text
file.copy source="hello world.txt" destination=backup.txt force=false
```

Read this as a call to `file.copy` with three named inputs. The action path
selects the operation. The operation's schema declares its parameter names,
types, required inputs, and defaults.

### Action Paths

The first token is an action path. Dots express a logical hierarchy, as in
`file.copy` or `namespace.namespace.action`. The parser supports any number of
segments. Each segment starts with a letter or underscore and may also contain
digits. Names use ASCII and are case-sensitive.

### Named Arguments Only

Every argument has the form `key=value`. Keys follow the same naming rules as
action path segments. Reordering distinct arguments leaves the meaning of the
call unchanged. A standalone word, flag, or `--` separator is a syntax error.
Values such as `-draft.txt` work as written after the equals sign.

### Explicit Values

A bare string can contain characters such as `=` and `-`. Use double quotes to
write a string containing whitespace or quotes, and use `""` for the empty
string. Within double quotes, `\"` represents a double quote and `\\` represents
a backslash. Backslashes in bare strings are literal.

Boolean parameters accept the unquoted, lowercase literals `true` and `false`.
Omitting an optional parameter uses the default declared by its operation.

### Deterministic Parsing

The first equals sign in each argument separates the key from its value.
For example, `source=a=b.txt` assigns the string `a=b.txt` to `source`.
Whitespace separates arguments outside quotes. The parser applies the same
grammar to every action. After parsing, operation lookup and schema validation
report unknown actions, unknown or duplicate arguments, missing required
arguments, and invalid values.

### One Canonical Syntax

```text
action.path key=value key=value
```

The same syntax applies to strings, boolean settings, and arguments that a
traditional CLI would supply by position. Parameter names are written in
full. Quotes keep a string together within the value part of `key=value`.

## Architecture

```text
Command Input
    |
    v
Parser
    |
    v
Schema & Validation
    |
    v
Dispatcher
    |
    v
Operation Function
```

The shell core in `callsh.py` parses and validates commands, then invokes
the Python function registered for the action path. The `file` namespace
maps to `callsh_file.py`, with `file.copy` registered as `callsh_file.copy`
and `file.list` as `callsh_file.list`.

For example, `file.copy source=a.txt destination=b.txt force=true` becomes
this keyword-only function call after validation converts `true` to `True`.

```python
callsh_file.copy(source="a.txt", destination="b.txt", force=True)
```

The operation functions implement the filesystem behavior and can be imported
and called directly from Python. Their keyword-only signatures enforce named
arguments in Python as well.

## Comparison with Traditional CLI

These examples show commands with similar intent.

| Intent | Traditional CLI | Callsh |
| --- | --- | --- |
| Copy with overwrite protection | `cp -n a.txt b.txt` | `file.copy source=a.txt destination=b.txt force=false` |
| Copy and allow replacement | `cp -f "hello world.txt" backup.txt` | `file.copy source="hello world.txt" destination=backup.txt force=true` |
| List directory contents recursively | `ls -AR -- .` | `file.list path=. recursive=true` |

Callsh reports an error when overwrite protection prevents a copy. Its listing
prints one path per line, relative to the requested directory.

## Getting Started

Run Callsh from the repository directory with Python 3.10 or newer. It uses
the Python standard library.

```sh
python3 callsh.py
```

```text
Callsh — An experimental function-oriented shell
callsh> file.list path=.
```

Press Ctrl+D at the prompt to exit on Unix-like terminals. Run the tests
from the same directory with `python3 -m unittest -v`.

## Examples

List the current directory or walk into its subdirectories.

```text
file.list path=.
file.list path="my project" recursive=true
```

Copy an existing file in the current directory.

```text
file.copy source=a.txt destination=b.txt
file.copy source="hello world.txt" destination=backup.txt force=true
file.copy source=-draft.txt destination="draft=backup.txt"
```

| Operation | Required string parameters | Optional boolean parameter |
| --- | --- | --- |
| `file.copy` | `source`, `destination` | `force`, defaults to `false` |
| `file.list` | `path` | `recursive`, defaults to `false` |

`file.copy` copies the contents of a single regular file. By default, an
existing destination is protected. Publishing a protected copy uses a hard
link in the destination filesystem, so that filesystem must support hard links.
With `force=true`, a completed copy replaces the destination entry. The
destination parent directory must already exist.

`file.list` includes hidden entries. Recursive listing skips traversal into
symbolic links to subdirectories.

## Non-goals

Callsh has the scope of a syntax experiment. Production shell features and
compatibility with existing shells are outside that scope.

- External program execution, pipelines, and input or output redirection
- Environment variable and glob expansion
- Scripting, control flow, background jobs, and process management
- Plugins, autocompletion, and a structured type system
- Directory copying and preservation of file metadata
