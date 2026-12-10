# Callsh — Rethinking Command-Line Syntax

[Chinese](README-zh.md)

**Commands are calls, not strings of flags.**

Callsh is a proof of concept for command-line syntax. The interactive shell
supports `file.copy`, `file.list`, and `process.run`.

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
                  Callsh Core
                       |
               Operation Registry
                       |
              handler(**arguments)
                       |
             +---------+---------+
             |                   |
       callsh_file.py     callsh_process.py
             |                   |
      Native Operations    External Process
             |                   |
             +---------+---------+
                       |
                    Terminal
```

`operations.toml` is the trusted local **function exposure manifest**.
Each entry declaratively maps a Callsh action path to a Python function.
The shell can invoke the functions explicitly exposed here.

```toml
[operations]
"file.copy" = "callsh_file.copy"
"file.list" = "callsh_file.list"
"process.run" = "callsh_process.run"
```

On startup, Callsh loads the manifest and inspects each registered signature.
The signature is the **single source of truth** for parameter names, types,
and defaults. Parameters are keyword-only and annotated as `str` or `bool`.
A parameter without a default is required.

For example, `file.copy source=a.txt destination=b.txt force=true` becomes
this keyword-only function call after validation converts `true` to `True`.

```python
callsh_file.copy(source="a.txt", destination="b.txt", force=True)
```

The shell core parses, validates, and invokes registered functions. Each function
owns its behavior. For example, `file.list` prints paths directly and `process.run`
lets the child process handle its own input and output. Both use the same
`key=value` syntax and dispatch mechanism.

To add an operation, define a function and add its manifest entry. To change
an operation's parameters, update its signature and implementation. Both changes
take effect on restart with the same shell core.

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

Callsh requires Python 3.11 or newer for the standard-library `tomllib` module.
From the repository directory, run:

```sh
python3 callsh.py
```

```text
Callsh — An experimental function-oriented shell
callsh> file.list path=.
```

Press Ctrl+D at the prompt to exit on Unix-like terminals. Run the tests
from the same directory with `python3 -m unittest -v`.
Callsh loads the manifest next to `callsh.py`, so it can also start from another
working directory by using the script's path.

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

## External Program Execution

`process.run` executes an external program in the foreground. The required
`program` string is an executable path or a name found on `PATH`. The optional
`args` string is a JSON array of strings and defaults to `[]`. Use Callsh's
double quotes for the whole value and escape the inner JSON quotes as `\"`.
The operation decodes the array and passes its elements in order, with
`shell=False`.

```text
process.run program=git args="[\"status\"]"
process.run program=ls args="[\"-l\",\"-a\"]"
process.run program=python args="[\"--version\"]"
```

The child inherits Callsh's stdin, stdout, stderr, environment, and working
directory. Callsh waits for the child to exit. Nonzero status codes are
reported when the prompt resumes. Foreground programs handle Ctrl+C according
to their own behavior. Interactive programs use the same call.
For example, if Python is installed as `python`, you can start its interpreter
and return to Callsh with `exit()`.

```text
callsh> process.run program=python
>>> print("Hello Callsh")
Hello Callsh
>>> exit()
callsh>
```

The same Callsh syntax can invoke a native operation or pass arguments to an
existing tool, as in these two ways to copy a file.

```text
file.copy source=a.txt destination=b.txt force=true
process.run program=cp args="[\"-f\",\"a.txt\",\"b.txt\"]"
```

Bash implements `export`, `cd`, and `alias` as shell built-ins. They act within
that shell, while `process.run` expects an executable. Even when a child shell
changes its environment or directory, the changes stay within that child
process and its descendants.

## Non-goals

Callsh has the scope of a syntax experiment. Production shell features and
compatibility with existing shells are outside that scope.

- Pipelines, input or output redirection, and output capture
- Environment and working-directory management, variable and glob expansion
- Scripting, control flow, background jobs, terminal job control, and full signal handling
- Plugins, autocompletion, and a structured type system
- Directory copying and preservation of file metadata
