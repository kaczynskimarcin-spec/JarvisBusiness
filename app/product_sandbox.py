"""Trusted native commands only; inherits the worker's process group and hard deadline."""

import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from app.errors import DomainError

FILE_LIMIT = 8_000_000
BUNDLE_LIMIT = 32_000_000
MESH_LIMIT = 150_000  # Triangles; a binary STL of this size stays below FILE_LIMIT.


def native_limits():
    import resource

    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_FSIZE, (FILE_LIMIT, FILE_LIMIT))
    resource.setrlimit(resource.RLIMIT_CPU, (1200, 1200))


class ProductSandbox:
    def __init__(self, shared=None):
        self.shared = {} if shared is None else shared  # Work reused within one product build.

    def __enter__(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="jarvis-product-")
        self.directory = Path(self.temporary.name).resolve()
        self.commands = []
        return self

    def __exit__(self, *exc):
        self.temporary.cleanup()

    def write(self, name, data):
        if Path(name).name != name or name in {".", ".."}:
            raise DomainError("invalid_product_path", 422)
        (self.directory / name).write_bytes(data)

    def read(self, name):
        path = self.directory / name
        if (
            Path(name).name != name
            or path.is_symlink()
            or not path.is_file()
            or path.resolve().parent != self.directory
            or path.stat().st_size > FILE_LIMIT
        ):
            raise DomainError("invalid_product_output", 422)
        return path.read_bytes()

    def run(self, tool, args, *, timeout=70):
        try:
            self.once(tool, args, timeout)
        except DomainError as exc:
            if exc.status != 422:
                raise
            self.once(tool, args, timeout)  # A second try here is free; a new design is not.

    def once(self, tool, args, timeout):
        if tool not in {"blender", "openscad", "cadquery"}:
            raise DomainError("product_command_forbidden", 403)
        executable = sys.executable if tool == "cadquery" else shutil.which(tool)
        if not executable:
            raise DomainError("product_tool_unavailable_" + tool, 422)
        if tool == "blender":
            # Background products never need audio. PulseAudio allocates a 64 MiB
            # memfd at startup, which violates the intentional 8 MB file limit.
            # Disable audio instead of weakening limits for generated files.
            args = ["-noaudio", *args]
        env = {
            "PATH": os.environ.get("PATH", ""),
            "HOME": str(self.directory),
            "TMPDIR": str(self.directory),
            "TEMP": str(self.directory),
            "QT_QPA_PLATFORM": "offscreen",
            "OPENBLAS_NUM_THREADS": "2",
            "OMP_NUM_THREADS": "2",
            "PYTHONNOUSERSITE": "1",
        }
        if os.name == "nt":
            env["SYSTEMROOT"] = os.environ.get("SYSTEMROOT", "C:\\Windows")
        started = time.monotonic()
        try:
            result = subprocess.run(
                [executable, *args],
                cwd=self.directory,
                env=env,
                shell=False,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=timeout,
                check=False,
                preexec_fn=native_limits if os.name == "posix" else None,
            )
        except (OSError, subprocess.TimeoutExpired):
            raise DomainError("product_tool_unavailable_or_timeout", 422) from None
        self.commands.append(
            {
                "tool": tool,
                "seconds": round(time.monotonic() - started, 3),
                "exit_code": result.returncode,
            }
        )
        if result.returncode:
            raise DomainError("product_tool_failed_" + tool, 422)
