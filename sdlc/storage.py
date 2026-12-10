"""Small durable-file and subprocess primitives used by source/delivery adapters."""

import contextlib
import errno
import hashlib
import json
import os
from pathlib import Path
import signal
import stat
import subprocess
import tempfile
import time


def linked_path(path):
    if os.name != "nt":
        return path.is_symlink()
    try:
        attrs = path.lstat().st_file_attributes
    except FileNotFoundError:
        return False
    return bool(attrs & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def digest(value):
    if isinstance(value, str):
        value = value.encode()
    return hashlib.sha256(value).hexdigest()


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".sdlc-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(value, stream, ensure_ascii=False, indent=2, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        replace_file(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def replace_file(source, destination):
    os.replace(source, destination)
    if os.name == "posix":
        directory = os.open(Path(destination).parent, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)


class LockBusy(BlockingIOError):
    """A competing process owns this file lock."""


@contextlib.contextmanager
def exclusive(path, blocking=True):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as stream:
        if os.name == "nt":
            import msvcrt
            # All participants lock the same byte, even in an empty lock file.
            stream.seek(0)
            while True:
                try:
                    msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError as exc:
                    if exc.errno not in (errno.EACCES, errno.EDEADLK):
                        raise
                    if not blocking:
                        raise LockBusy(str(path)) from exc
                    time.sleep(0.05)
            try:
                yield
            finally:
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            try:
                fcntl.flock(stream, fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB))
            except BlockingIOError as exc:
                raise LockBusy(str(path)) from exc
            try:
                yield
            finally:
                fcntl.flock(stream, fcntl.LOCK_UN)


def command(argv, cwd=None, stdin=None, timeout=60, allowed=(0,), max_bytes=16 * 1024 * 1024):
    """Execute an argv without a shell; never expose provider stderr or credentials."""
    if os.name != "posix":
        raise ValueError("the managed subprocess adapter requires POSIX process groups")
    with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors, tempfile.TemporaryFile() as input_file:
        if stdin is not None:
            input_file.write(stdin)
            input_file.seek(0)
        try:
            process = subprocess.Popen(
                argv, cwd=cwd, stdin=input_file, stdout=output, stderr=errors, start_new_session=True,
                env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "GH_PROMPT_DISABLED": "1"},
            )
        except FileNotFoundError as exc:
            raise ValueError(f"required executable is unavailable: {argv[0]}") from exc
        start = time.monotonic()
        failure = None
        while process.poll() is None:
            if time.monotonic() - start > timeout:
                failure = "timed out; reconcile external state before retrying"
            elif output.tell() > max_bytes or errors.tell() > max_bytes:
                failure = "exceeded output limit"
            if failure:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait()
                break
            time.sleep(0.01)
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        if failure:
            raise ValueError(f"{argv[0]} {failure}")
        if process.returncode not in allowed:
            raise ValueError(f"{argv[0]} failed with exit code {process.returncode}; check authentication/capability locally")
        if output.tell() > max_bytes or errors.tell() > max_bytes:
            raise ValueError(f"{argv[0]} exceeded output limit")
        output.seek(0)
        return output.read(max_bytes)


def confined(root, path):
    root = Path(root).resolve()
    path = Path(path)
    resolved = (root / path).resolve() if not path.is_absolute() else path.resolve()
    if not resolved.is_relative_to(root):
        raise ValueError("path escapes the authorized root")
    return resolved


def secret_path(path):
    from .policy import secret_path as protected
    name = Path(path).name.lower()
    return (".git" in Path(path).parts or protected("/" + str(path).lstrip("/"))
            or name in {"credentials", "secrets.json", "token.json"}
            or name.endswith((".pem", ".key", ".p12", ".pfx")))
