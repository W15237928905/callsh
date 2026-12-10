"""Run external programs with their inherited process context."""

import json
import signal
import subprocess
import threading


def run(*, program: str, args: str = "[]") -> None:
    if not program:
        raise ValueError("program must be a non-empty name or executable path")

    try:
        argv = json.loads(args)
    except (ValueError, RecursionError) as error:
        raise ValueError(f"could not parse args as JSON: {error}") from None
    if not isinstance(argv, list) or any(not isinstance(arg, str) for arg in argv):
        raise ValueError("args must be a JSON array of strings")

    previous_handler = signal.getsignal(signal.SIGINT)
    keep_waiting = (
        threading.current_thread() is threading.main_thread()
        and previous_handler is signal.default_int_handler
    )
    if keep_waiting:
        # Keep the parent waiting if the child handles Ctrl+C and stays open.
        # A caught signal disposition resets on exec, unlike SIG_IGN.
        signal.signal(signal.SIGINT, lambda *_: None)

    try:
        subprocess.run([program, *argv], shell=False, check=True)
    except FileNotFoundError:
        raise ValueError(f"program not found: {program!r}") from None
    except PermissionError:
        raise ValueError(f"permission denied executing program {program!r}") from None
    except OSError as error:
        raise ValueError(f"could not start program {program!r}: {error}") from None
    except subprocess.CalledProcessError as error:
        raise ValueError(f"program {program!r} returned status {error.returncode}") from None
    except KeyboardInterrupt:
        raise ValueError(f"program {program!r} interrupted") from None
    finally:
        if keep_waiting:
            signal.signal(signal.SIGINT, previous_handler)
