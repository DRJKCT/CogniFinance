"""Local AI Slice 3a: local-model configuration, manifest/weights checks, the
child-process runtime and the six ``MODEL_*`` messages.

Qt-free, stdlib only (``subprocess``, ``http.client``, ``socket``, ``threading``,
``hashlib``, ``json``, ``ctypes``, ``atexit``).  Nothing here runs at import
time and no child is spawned until :meth:`ModelRuntime.chat` needs one.

The runtime is a small state machine ``stopped -> starting -> ready -> failed``
around a user-supplied local OpenAI-compatible executable (D8/D9):

* the config is ``config.LOCAL_AI_CONFIG_PATH`` (read through the module
  attribute at call time), holds a command whose argv carries ``{host}``,
  ``{port}`` and ``{weights}``, and never holds an endpoint URL;
* the transport is ``http.client.HTTPConnection("127.0.0.1", port)`` -- no
  proxy lookup, no redirect following;
* after readiness the parent runs a bind-scope probe to the machine's
  non-loopback IPv4 address on the allocated port: an accepted connection means
  the runtime is bound beyond loopback and is killed with ``MODEL_UNAVAILABLE``;
  a refused probe is the pass case;
* on Windows a Job Object carries ``JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`` (the
  primary orphan guard) and the memory limit, and a 0.2 s sampler of the child
  tree's private commit plus working set records ``peak_total_mb`` and kills at
  ``memory_ceiling_mb`` as the secondary guard; an unmeasurable tree is
  ``MODEL_UNAVAILABLE`` (fail-safe);
* a single request timer (``request_timeout_s``, default 300 s), a 0.2 s cancel
  poll, a JSON-mode fallback (HTTP 400 to the ``response_format`` request is
  retried once without it and ``constrained: false`` is recorded), HTTP
  400/413 -> ``MODEL_UNRESOLVED``, any other non-200 or transport failure ->
  ``MODEL_UNAVAILABLE``;
* ``close()``/``atexit`` kill the child; a killed or transport-failed runtime
  marks itself ``failed`` and the next request starts a fresh child on a fresh
  port.  On non-Windows the Job Object and the sampler do not exist: only
  ``terminate()``/``atexit`` apply (a recorded limitation, with a platform seam
  for the test).

Weights are user-supplied, streamed-SHA-256 verified against a manifest and
must be ``commercial_ok: true``; weights, manifest and the config must stay
outside ``config.PROJECT_ROOT``.  Failure details are statement-free: ids,
codes, counts and HTTP statuses only -- never prompt text, reply text,
statement words or HTTP bodies.
"""
from __future__ import annotations

import atexit
import ctypes
import hashlib
import http.client
import json
import logging
import math
import os
import re
import socket
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable

import config

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# the six file-level MODEL_* messages (the single source; model_extract
# re-exports them) and the matching code names
# ---------------------------------------------------------------------------

MODEL_UNAVAILABLE = "The local model is not available. The PDF was not imported."
MODEL_TIMEOUT = "The local model did not finish in time. The PDF was not imported."
MODEL_MEMORY = "The local model used too much memory and was stopped. The PDF was not imported."
MODEL_OUTPUT = "The local model's answer could not be used. The PDF was not imported."
MODEL_UNRESOLVED = "The local model could not read this statement. The PDF was not imported."
MODEL_CANCELLED = "The local model was stopped. The PDF was not imported."

#: Code name -> user-visible message (one message per code, D5/D13).
MODEL_MESSAGES: dict[str, str] = {
    "MODEL_UNAVAILABLE": MODEL_UNAVAILABLE,
    "MODEL_TIMEOUT": MODEL_TIMEOUT,
    "MODEL_MEMORY": MODEL_MEMORY,
    "MODEL_OUTPUT": MODEL_OUTPUT,
    "MODEL_UNRESOLVED": MODEL_UNRESOLVED,
    "MODEL_CANCELLED": MODEL_CANCELLED,
}
#: The six file-level failure codes, in design order.
MODEL_CODES: tuple[str, ...] = tuple(MODEL_MESSAGES)

#: Code constants (not config keys; D9).
temperature = 0
rss_interval_s = 0.2
cancel_poll_s = 0.2

#: Runtime defaults (D9); every one is overridable in ``runtime`` of the config.
DEFAULT_MAX_LINES = 150
DEFAULT_MAX_PROMPT_CHARS = 60000
DEFAULT_MAX_OUTPUT_TOKENS = 4096
DEFAULT_STARTUP_TIMEOUT_S = 90
DEFAULT_REQUEST_TIMEOUT_S = 300
DEFAULT_MEMORY_CEILING_MB = 8192
DEFAULT_JSON_MODE = True

#: Windows Job Object constants (kernel32).
_JOB_OBJECT_LIMIT_JOB_MEMORY = 0x200
_JOB_OBJECT_LIMIT_PROCESS_MEMORY = 0x100
_JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
_JOB_OBJECT_EXTENDED_LIMIT_INFORMATION_CLASS = 9
_PROCESS_SET_QUOTA = 0x0100
_PROCESS_TERMINATE = 0x0001
_PROCESS_QUERY_INFORMATION = 0x0400
_PROCESS_VM_READ = 0x0010
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_TH32CS_SNAPPROCESS = 0x0002
_STILL_ACTIVE = 259
_MIB = 1024 * 1024
_HASH_CHUNK = 1024 * 1024
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")

#: Verify cache: (manifest path, mtime_ns, weights path, size, mtime_ns) ->
#: ModelManifest.  A streamed SHA-256 of a multi-GB weights file is cached by
#: path + size + mtime (D10).
_VERIFY_CACHE: dict[tuple, "ModelManifest"] = {}


# ---------------------------------------------------------------------------
# failure type
# ---------------------------------------------------------------------------

class ModelFailure(Exception):
    """A local-model failure with a ``MODEL_*`` code and a statement-free detail.

    ``code`` is one of :data:`MODEL_CODES` (or ``NO_TEXT_LAYER``, which
    :func:`model_extract.extract_with_model` raises with the unchanged no-text
    message).  ``detail`` is for the log/diagnostics only and never contains
    prompt text, reply text, statement words or HTTP bodies.  ``message`` /
    ``str(self)`` is the one user-visible message for the code.
    """

    def __init__(self, code: str, detail: str = "", *, message: str | None = None):
        self.code = str(code)
        self.detail = str(detail or "")
        self.message = (
            message if message is not None
            else MODEL_MESSAGES.get(self.code, self.detail or self.code)
        )
        #: Optional per-document diagnostics attached by ``extract_with_model``
        #: (model_timing / model_memory / model id) for the harness.
        self.diagnostics: dict | None = None
        super().__init__(self.message)


# ---------------------------------------------------------------------------
# config and manifest types
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class LocalModelConfig:
    """A validated ``local_ai.json``: the command, limits and weights paths."""

    command: tuple[str, ...]
    weights_path: Path
    manifest_path: Path
    max_lines: int = DEFAULT_MAX_LINES
    max_prompt_chars: int = DEFAULT_MAX_PROMPT_CHARS
    max_output_tokens: int = DEFAULT_MAX_OUTPUT_TOKENS
    startup_timeout_s: int = DEFAULT_STARTUP_TIMEOUT_S
    request_timeout_s: int = DEFAULT_REQUEST_TIMEOUT_S
    memory_ceiling_mb: int = DEFAULT_MEMORY_CEILING_MB
    json_mode: bool = DEFAULT_JSON_MODE


@dataclass(frozen=True)
class ModelManifest:
    """A validated model manifest (D10); ``sha256`` is the weights digest."""

    id: str
    family: str
    revision: str
    quantisation: str
    sha256: str
    size_bytes: int | None
    license_spdx: str
    commercial_ok: bool
    context_tokens: int


def context_token_bound(model_config: LocalModelConfig) -> int:
    """The manifest ``context_tokens`` lower bound: ``max_output_tokens +
    ceil(max_prompt_chars / 3)`` (24096 with the defaults, D10)."""
    return int(model_config.max_output_tokens) + int(
        math.ceil(int(model_config.max_prompt_chars) / 3))


def _parse_config(data: Any) -> LocalModelConfig:
    """Validate the config schema; raises ``ValueError`` with a safe message."""
    if not isinstance(data, dict):
        raise ValueError("config is not a JSON object")
    if data.get("enabled") is not True:
        raise ValueError("enabled must be true")
    runtime = data.get("runtime")
    if not isinstance(runtime, dict):
        raise ValueError("runtime must be a JSON object")
    weights = data.get("weights")
    if not isinstance(weights, dict):
        raise ValueError("weights must be a JSON object")

    command = runtime.get("command")
    if (
        not isinstance(command, list) or not command
        or not all(isinstance(arg, str) and arg for arg in command)
    ):
        raise ValueError("runtime.command must be a non-empty list of strings")
    joined = "\n".join(command)
    for placeholder in ("{host}", "{port}", "{weights}"):
        if placeholder not in joined:
            raise ValueError(f"runtime.command must contain {placeholder}")

    def positive_int(key: str, default: int) -> int:
        value = runtime.get(key, default)
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise ValueError(f"runtime.{key} must be a positive integer")
        return value

    max_lines = positive_int("max_lines", DEFAULT_MAX_LINES)
    max_prompt_chars = positive_int("max_prompt_chars", DEFAULT_MAX_PROMPT_CHARS)
    max_output_tokens = positive_int("max_output_tokens", DEFAULT_MAX_OUTPUT_TOKENS)
    startup_timeout_s = positive_int("startup_timeout_s", DEFAULT_STARTUP_TIMEOUT_S)
    request_timeout_s = positive_int("request_timeout_s", DEFAULT_REQUEST_TIMEOUT_S)
    memory_ceiling_mb = positive_int("memory_ceiling_mb", DEFAULT_MEMORY_CEILING_MB)
    json_mode = runtime.get("json_mode", DEFAULT_JSON_MODE)
    if not isinstance(json_mode, bool):
        raise ValueError("runtime.json_mode must be a boolean")

    weights_path = weights.get("path")
    manifest_path = weights.get("manifest")
    if not isinstance(weights_path, str) or not weights_path.strip():
        raise ValueError("weights.path must be a non-empty string")
    if not isinstance(manifest_path, str) or not manifest_path.strip():
        raise ValueError("weights.manifest must be a non-empty string")

    return LocalModelConfig(
        command=tuple(command),
        weights_path=Path(weights_path).expanduser(),
        manifest_path=Path(manifest_path).expanduser(),
        max_lines=max_lines,
        max_prompt_chars=max_prompt_chars,
        max_output_tokens=max_output_tokens,
        startup_timeout_s=startup_timeout_s,
        request_timeout_s=request_timeout_s,
        memory_ceiling_mb=memory_ceiling_mb,
        json_mode=json_mode,
    )


def load_local_model_config(path=None) -> LocalModelConfig | None:
    """Load ``config.LOCAL_AI_CONFIG_PATH`` (or ``path``); ``None`` when disabled.

    Absent, unparseable, malformed, ``enabled`` not ``true``, a command missing
    any of ``{host}``/``{port}``/``{weights}``, or a config path resolving
    inside ``config.PROJECT_ROOT`` -> ``None`` and the reason is logged; the app
    then behaves as today (D11).  The config path is read from the ``config``
    module attribute at call time when ``path`` is ``None``.
    """
    config_path = Path(path) if path is not None else Path(config.LOCAL_AI_CONFIG_PATH)
    try:
        config_path = config_path.expanduser()
    except (OSError, RuntimeError):
        logger.warning("Local model config path could not be resolved; the local model is disabled.")
        return None
    try:
        in_repo = config.inside_project(config_path)
    except (OSError, RuntimeError):
        in_repo = False
    if in_repo:
        logger.warning(
            "Local model config %s is inside the project root; the local model "
            "is disabled.", config_path)
        return None
    if not config_path.is_file():
        logger.info(
            "Local model config not found at %s; the local model is disabled.",
            config_path)
        return None
    try:
        data = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        logger.warning(
            "Local model config %s is not readable JSON (%s); the local model "
            "is disabled.", config_path, type(error).__name__)
        return None
    try:
        parsed = _parse_config(data)
    except ValueError as error:
        logger.warning(
            "Local model config %s is invalid (%s); the local model is disabled.",
            config_path, error)
        return None
    return parsed


def _parse_manifest(data: Any) -> ModelManifest:
    """Validate the manifest fields; raises ``ValueError`` with a safe message."""
    if not isinstance(data, dict):
        raise ValueError("manifest is not a JSON object")

    def text_field(key: str) -> str:
        value = data.get(key)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{key} must be a non-empty string")
        return value.strip()

    sha256 = text_field("sha256").lower()
    if not _SHA256_RE.match(sha256):
        raise ValueError("sha256 must be 64 hex characters")
    size_bytes = data.get("size_bytes")
    if size_bytes is not None:
        if isinstance(size_bytes, bool) or not isinstance(size_bytes, int) or size_bytes <= 0:
            raise ValueError("size_bytes must be a positive integer when given")
    commercial_ok = data.get("commercial_ok")
    if not isinstance(commercial_ok, bool):
        raise ValueError("commercial_ok must be a boolean")
    context_tokens = data.get("context_tokens")
    if (
        isinstance(context_tokens, bool)
        or not isinstance(context_tokens, int)
        or context_tokens <= 0
    ):
        raise ValueError("context_tokens must be a positive integer")
    return ModelManifest(
        id=text_field("id"),
        family=text_field("family"),
        revision=text_field("revision"),
        quantisation=text_field("quantisation"),
        sha256=sha256,
        size_bytes=size_bytes,
        license_spdx=text_field("license_spdx"),
        commercial_ok=commercial_ok,
        context_tokens=context_tokens,
    )


def read_manifest(path) -> ModelManifest | None:
    """Best-effort manifest read for the harness's ``model`` block: the manifest
    or ``None`` when unreadable/invalid (the runtime still verifies lazily)."""
    try:
        data = json.loads(Path(path).expanduser().read_text(encoding="utf-8"))
        return _parse_manifest(data)
    except (OSError, ValueError, TypeError):
        return None


def _stream_sha256(path) -> str:
    """Streamed SHA-256 of a file in 1 MiB chunks (one-off multi-second read)."""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            chunk = handle.read(_HASH_CHUNK)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def verify_manifest_and_weights(model_config: LocalModelConfig) -> ModelManifest:
    """Verify the manifest and the weights; raise ``ModelFailure`` on any failure.

    Checks, in order: weights and manifest outside ``config.PROJECT_ROOT``;
    readable; manifest structure; ``commercial_ok is True``; ``context_tokens``
    at least :func:`context_token_bound`; streamed SHA-256 equals the manifest
    ``sha256``; ``size_bytes`` matches when given.  A successful verification is
    cached by path + size + mtime.  Any failure -> ``MODEL_UNAVAILABLE`` with a
    statement-free detail.
    """
    manifest_path = Path(model_config.manifest_path)
    weights_path = Path(model_config.weights_path)
    if config.inside_project(manifest_path):
        raise ModelFailure(
            "MODEL_UNAVAILABLE", "the manifest path is inside the project root")
    if config.inside_project(weights_path):
        raise ModelFailure(
            "MODEL_UNAVAILABLE", "the weights path is inside the project root")
    try:
        manifest_stat = manifest_path.stat()
        weights_stat = weights_path.stat()
    except OSError as error:
        raise ModelFailure(
            "MODEL_UNAVAILABLE",
            f"manifest or weights path is not readable ({type(error).__name__})",
        ) from error
    key = (
        str(manifest_path.resolve()), manifest_stat.st_mtime_ns,
        str(weights_path.resolve()), weights_stat.st_size,
        weights_stat.st_mtime_ns,
    )
    cached = _VERIFY_CACHE.get(key)
    if cached is not None:
        return cached
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ModelFailure(
            "MODEL_UNAVAILABLE",
            f"manifest is not readable JSON ({type(error).__name__})",
        ) from error
    try:
        manifest = _parse_manifest(data)
    except ValueError as error:
        raise ModelFailure(
            "MODEL_UNAVAILABLE", f"manifest is invalid: {error}") from error
    if manifest.commercial_ok is not True:
        raise ModelFailure(
            "MODEL_UNAVAILABLE", "manifest commercial_ok is not true")
    bound = context_token_bound(model_config)
    if manifest.context_tokens < bound:
        raise ModelFailure(
            "MODEL_UNAVAILABLE",
            f"manifest context_tokens {manifest.context_tokens} is below the "
            f"required {bound}")
    try:
        actual_sha = _stream_sha256(weights_path)
    except OSError as error:
        raise ModelFailure(
            "MODEL_UNAVAILABLE",
            f"weights file is not readable ({type(error).__name__})",
        ) from error
    if actual_sha != manifest.sha256:
        raise ModelFailure(
            "MODEL_UNAVAILABLE", "weights sha256 does not match the manifest")
    if manifest.size_bytes is not None and weights_stat.st_size != manifest.size_bytes:
        raise ModelFailure(
            "MODEL_UNAVAILABLE",
            f"weights size {weights_stat.st_size} does not match the manifest "
            f"size {manifest.size_bytes}")
    _VERIFY_CACHE[key] = manifest
    return manifest


# ---------------------------------------------------------------------------
# Windows Job Object, tree memory, bind-scope probe and tree kill
# ---------------------------------------------------------------------------

class _JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_int64),
        ("PerJobUserTimeLimit", ctypes.c_int64),
        ("LimitFlags", ctypes.c_uint32),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", ctypes.c_uint32),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", ctypes.c_uint32),
        ("SchedulingClass", ctypes.c_uint32),
    ]


class _IO_COUNTERS(ctypes.Structure):
    _fields_ = [
        ("ReadOperationCount", ctypes.c_uint64),
        ("WriteOperationCount", ctypes.c_uint64),
        ("OtherOperationCount", ctypes.c_uint64),
        ("ReadTransferCount", ctypes.c_uint64),
        ("WriteTransferCount", ctypes.c_uint64),
        ("OtherTransferCount", ctypes.c_uint64),
    ]


class _JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("BasicLimitInformation", _JOBOBJECT_BASIC_LIMIT_INFORMATION),
        ("IoInfo", _IO_COUNTERS),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


class _PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", ctypes.c_uint32),
        ("cntUsage", ctypes.c_uint32),
        ("th32ProcessID", ctypes.c_uint32),
        ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", ctypes.c_uint32),
        ("cntThreads", ctypes.c_uint32),
        ("th32ParentProcessID", ctypes.c_uint32),
        ("pcPriClassBase", ctypes.c_long),
        ("dwFlags", ctypes.c_uint32),
        ("szExeFile", ctypes.c_wchar * 260),
    ]


class _PROCESS_MEMORY_COUNTERS_EX(ctypes.Structure):
    _fields_ = [
        ("cb", ctypes.c_uint32),
        ("PageFaultCount", ctypes.c_uint32),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
        ("PrivateUsage", ctypes.c_size_t),
    ]


def _create_job_object(memory_ceiling_mb: int) -> int:
    """Create a Job Object with kill-on-close and the memory limit."""
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateJobObjectW.restype = ctypes.c_void_p
    kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p]
    handle = kernel32.CreateJobObjectW(None, None)
    if not handle:
        raise OSError(ctypes.get_last_error(), "CreateJobObjectW failed")
    info = _JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
    info.BasicLimitInformation.LimitFlags = (
        _JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        | _JOB_OBJECT_LIMIT_JOB_MEMORY
        | _JOB_OBJECT_LIMIT_PROCESS_MEMORY
    )
    limit = int(memory_ceiling_mb) * _MIB
    info.ProcessMemoryLimit = limit
    info.JobMemoryLimit = limit
    kernel32.SetInformationJobObject.restype = ctypes.c_int
    kernel32.SetInformationJobObject.argtypes = [
        ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32]
    ok = kernel32.SetInformationJobObject(
        handle, _JOB_OBJECT_EXTENDED_LIMIT_INFORMATION_CLASS,
        ctypes.byref(info), ctypes.sizeof(info))
    if not ok:
        error = ctypes.get_last_error()
        kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
        kernel32.CloseHandle(handle)
        raise OSError(error, "SetInformationJobObject failed")
    return int(handle)


def _assign_process_to_job(job_handle: int, pid: int) -> None:
    """Assign the child to the Job Object (kill-on-close covers its tree)."""
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = ctypes.c_void_p
    kernel32.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
    process_handle = kernel32.OpenProcess(
        _PROCESS_SET_QUOTA | _PROCESS_TERMINATE, False, int(pid))
    if not process_handle:
        raise OSError(ctypes.get_last_error(), "OpenProcess failed")
    try:
        kernel32.AssignProcessToJobObject.restype = ctypes.c_int
        kernel32.AssignProcessToJobObject.argtypes = [
            ctypes.c_void_p, ctypes.c_void_p]
        if not kernel32.AssignProcessToJobObject(job_handle, process_handle):
            raise OSError(
                ctypes.get_last_error(), "AssignProcessToJobObject failed")
    finally:
        kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
        kernel32.CloseHandle(process_handle)


def _close_job_handle(job_handle) -> None:
    if not job_handle:
        return
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    kernel32.CloseHandle(job_handle)


def _windows_tree_memory(root_pid: int) -> tuple[float, float, float] | None:
    """Sum private commit + working set over the child process tree.

    Returns ``(total_mb, commit_mb, working_set_mb)`` or ``None`` when the tree
    cannot be measured (fail-safe -> ``MODEL_UNAVAILABLE``).  The root process
    must be measurable; measurable descendants are summed too.
    """
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        psapi = ctypes.WinDLL("psapi", use_last_error=True)
        kernel32.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
        kernel32.CreateToolhelp32Snapshot.argtypes = [
            ctypes.c_uint32, ctypes.c_uint32]
        snapshot = kernel32.CreateToolhelp32Snapshot(_TH32CS_SNAPPROCESS, 0)
        invalid = ctypes.c_void_p(-1).value
        if not snapshot or snapshot == invalid:
            return None
        try:
            entry = _PROCESSENTRY32W()
            entry.dwSize = ctypes.sizeof(_PROCESSENTRY32W)
            kernel32.Process32FirstW.restype = ctypes.c_int
            kernel32.Process32FirstW.argtypes = [
                ctypes.c_void_p, ctypes.POINTER(_PROCESSENTRY32W)]
            kernel32.Process32NextW.restype = ctypes.c_int
            kernel32.Process32NextW.argtypes = [
                ctypes.c_void_p, ctypes.POINTER(_PROCESSENTRY32W)]
            children: dict[int, list[int]] = {}
            present: set[int] = set()
            ok = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
            while ok:
                pid = int(entry.th32ProcessID)
                parent = int(entry.th32ParentProcessID)
                present.add(pid)
                children.setdefault(parent, []).append(pid)
                ok = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
        finally:
            kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
            kernel32.CloseHandle(snapshot)
        root = int(root_pid)
        if root not in present:
            return None
        tree: list[int] = []
        stack = [root]
        seen: set[int] = set()
        while stack:
            pid = stack.pop()
            if pid in seen:
                continue
            seen.add(pid)
            tree.append(pid)
            stack.extend(children.get(pid, ()))
        kernel32.OpenProcess.restype = ctypes.c_void_p
        kernel32.OpenProcess.argtypes = [
            ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
        psapi.GetProcessMemoryInfo.restype = ctypes.c_int
        psapi.GetProcessMemoryInfo.argtypes = [
            ctypes.c_void_p, ctypes.POINTER(_PROCESS_MEMORY_COUNTERS_EX),
            ctypes.c_uint32]
        total_private = 0
        total_working = 0
        root_measured = False
        for pid in tree:
            handle = kernel32.OpenProcess(
                _PROCESS_QUERY_INFORMATION | _PROCESS_VM_READ, False, pid)
            if not handle:
                continue
            try:
                counters = _PROCESS_MEMORY_COUNTERS_EX()
                counters.cb = ctypes.sizeof(_PROCESS_MEMORY_COUNTERS_EX)
                if psapi.GetProcessMemoryInfo(
                        handle, ctypes.byref(counters), counters.cb):
                    total_private += int(counters.PrivateUsage)
                    total_working += int(counters.WorkingSetSize)
                    if pid == root:
                        root_measured = True
            finally:
                kernel32.CloseHandle(handle)
        if not root_measured:
            return None
        commit_mb = total_private / _MIB
        working_mb = total_working / _MIB
        return commit_mb + working_mb, commit_mb, working_mb
    except Exception:
        logger.debug("local model tree memory could not be read", exc_info=True)
        return None


def _machine_ipv4() -> str | None:
    """The machine's non-loopback IPv4 address, or ``None``."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.settimeout(0.2)
        sock.connect(("10.255.255.255", 1))
        address = sock.getsockname()[0]
    except OSError:
        try:
            address = socket.gethostbyname(socket.gethostname())
        except OSError:
            return None
    finally:
        sock.close()
    if not address or address.startswith("127."):
        return None
    return address


def _default_bind_probe(port: int) -> bool:
    """True when the runtime accepts a connection on the machine's non-loopback
    IPv4 address on ``port`` (i.e. it is bound beyond loopback)."""
    address = _machine_ipv4()
    if not address:
        return False
    try:
        with socket.create_connection((address, int(port)), timeout=0.5):
            return True
    except OSError:
        return False


def _free_port() -> int:
    """Allocate a free loopback TCP port (the allocation race is documented)."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _kill_process_tree(process, platform: str) -> None:
    """Kill the child and its tree: taskkill on Windows, terminate() elsewhere."""
    if process is None:
        return
    pid = getattr(process, "pid", None)
    if platform == "win32" and pid:
        try:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(pid)],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=config._NO_WINDOW, timeout=10)
        except Exception:
            logger.debug("taskkill failed for local model child", exc_info=True)
        try:
            process.kill()
        except Exception:
            pass
    else:
        try:
            process.terminate()
        except Exception:
            try:
                process.kill()
            except Exception:
                pass
    try:
        process.wait(timeout=3)
    except Exception:
        pass


# ---------------------------------------------------------------------------
# the runtime
# ---------------------------------------------------------------------------

class ModelRuntime:
    """Owns the local-model child and the request transport (D8/D9).

    ``config`` is a :class:`LocalModelConfig`.  ``cancel`` is a zero-argument
    callable polled every 0.2 s; ``notify`` receives the stage messages
    (``"Loading local model…"`` here; ``"Checking local model…"`` and
    ``"Reading <file> with the local model…"`` in ``row_source`` /
    ``model_extract``).  Test seams: ``process_factory`` (default
    ``subprocess.Popen``), ``rss_reader`` (``pid -> (total, commit, ws) MB`` or
    ``None``; default the Windows tree reader), ``bind_probe`` (``port -> bool``;
    default the non-loopback probe) and ``platform`` (default ``sys.platform``).

    State: ``stopped -> starting -> ready -> failed``.  A fresh ``start()``
    after a failed/killed state is allowed and uses a new port and a new child.
    """

    def __init__(
        self,
        config: LocalModelConfig | None = None,
        *,
        process_factory: Callable[..., Any] | None = None,
        rss_reader: Callable[[int], tuple[float, float, float] | None] | None = None,
        bind_probe: Callable[[int], bool] | None = None,
        platform: str | None = None,
        cancel: Callable[[], bool] | None = None,
        notify: Callable[[str], None] | None = None,
    ):
        self.config = config
        self._process_factory = process_factory
        self._rss_reader = rss_reader
        self._bind_probe = bind_probe
        self._platform = platform if platform is not None else sys.platform
        self._cancel = cancel
        self._notify_callback = notify
        self.state = "stopped"
        self.port: int | None = None
        self.pid: int | None = None
        self.process = None
        self.job = None
        self.job_flags = 0
        self.job_memory_limit_bytes = 0
        self.job_process_limit_bytes = 0
        self.sampler = None
        # Per-document timing (reset by begin_document); memory peaks and
        # samples accumulate over the runtime/producer lifetime.
        self.hash_s = 0.0
        self.startup_s = 0.0
        self.chat_s = 0.0
        self.constrained = bool(config.json_mode) if config is not None else True
        self.request_sent = False
        self.last_failure_phase: str | None = None
        self.last_error: str | None = None
        # Memory telemetry (peak_total_mb = private commit + working set).
        self.peak_total_mb: float | None = None
        self.peak_commit_mb: float | None = None
        self.peak_working_set_mb: float | None = None
        self.samples = 0
        self.model_id: str | None = None
        self.manifest_sha256: str | None = None
        self._ceiling_breached = False
        self._unmeasurable = False
        self._sampler_stop = threading.Event()
        self._sampler_thread: threading.Thread | None = None
        self._atexit_registered = True
        atexit.register(self.close)

    # -- small utilities ---------------------------------------------------

    @property
    def atexit_registered(self) -> bool:
        return self._atexit_registered

    def _notify(self, message: str) -> None:
        callback = self._notify_callback
        if callback is None:
            return
        try:
            callback(message)
        except Exception:
            logger.debug("local model notify callback failed", exc_info=True)

    def _process_alive(self) -> bool:
        process = self.process
        if process is None:
            return False
        try:
            return process.poll() is None
        except Exception:
            return False

    # -- memory sampler ----------------------------------------------------

    def _sample_once(self) -> None:
        if self.pid is None or self.config is None:
            return
        reader = self._rss_reader or _windows_tree_memory
        try:
            value = reader(self.pid)
        except Exception:
            value = None
        if value is None:
            if self._process_alive():
                self._unmeasurable = True
            return
        try:
            total, commit, working = float(value[0]), float(value[1]), float(value[2])
        except (TypeError, ValueError, IndexError):
            if self._process_alive():
                self._unmeasurable = True
            return
        if self.peak_total_mb is None or total > self.peak_total_mb:
            self.peak_total_mb = round(total, 1)
        if self.peak_commit_mb is None or commit > self.peak_commit_mb:
            self.peak_commit_mb = round(commit, 1)
        if self.peak_working_set_mb is None or working > self.peak_working_set_mb:
            self.peak_working_set_mb = round(working, 1)
        self.samples += 1
        if total > float(self.config.memory_ceiling_mb):
            self._ceiling_breached = True

    def _sample_loop(self) -> None:
        while True:
            self._sample_once()
            if self._unmeasurable:
                break
            if self._sampler_stop.wait(rss_interval_s):
                break

    def _start_sampler(self) -> None:
        if self._platform != "win32":
            self.sampler = None
            return
        self._sampler_stop.clear()
        thread = threading.Thread(
            target=self._sample_loop, name="local-model-memory-sampler",
            daemon=True)
        self._sampler_thread = thread
        self.sampler = thread
        thread.start()

    def _stop_sampler(self) -> None:
        self._sampler_stop.set()
        thread = self._sampler_thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=2.0)
        self._sampler_thread = None
        self.sampler = None

    # -- child lifecycle ---------------------------------------------------

    def _kill_child(self) -> None:
        if self.process is not None:
            try:
                _kill_process_tree(self.process, self._platform)
            except Exception:
                logger.debug("local model child kill failed", exc_info=True)

    def _close_job(self) -> None:
        job = self.job
        self.job = None
        if job is None:
            return
        try:
            _close_job_handle(job)
        except Exception:
            logger.debug("local model job object close failed", exc_info=True)

    def _abort_child(self) -> None:
        """Stop the sampler, kill the child and close the Job Object."""
        try:
            self._stop_sampler()
        except Exception:
            pass
        try:
            self._kill_child()
        except Exception:
            pass
        try:
            self._close_job()
        except Exception:
            pass

    def begin_document(self) -> None:
        """Reset the per-document timing; keep the lifetime memory peaks."""
        self.hash_s = 0.0
        self.startup_s = 0.0
        self.chat_s = 0.0
        self.request_sent = False
        self.last_failure_phase = None
        self.constrained = (
            bool(self.config.json_mode) if self.config is not None else True)

    def _job_peak_memory(self) -> tuple[int, int] | None:
        """``(PeakJobMemoryUsed, PeakProcessMemoryUsed)`` bytes from the Job
        Object, or ``None`` when no Job Object exists (non-Windows/failed)."""
        job = self.job
        if job is None or self._platform != "win32":
            return None
        try:
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            info = _JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
            kernel32.QueryInformationJobObject.restype = ctypes.c_int
            kernel32.QueryInformationJobObject.argtypes = [
                ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p,
                ctypes.c_uint32, ctypes.c_void_p]
            ok = kernel32.QueryInformationJobObject(
                job, _JOB_OBJECT_EXTENDED_LIMIT_INFORMATION_CLASS,
                ctypes.byref(info), ctypes.sizeof(info), None)
            if not ok:
                return None
            return int(info.PeakJobMemoryUsed), int(info.PeakProcessMemoryUsed)
        except Exception:
            logger.debug("local model job peak memory could not be read",
                         exc_info=True)
            return None

    def _memory_kill_suspected(self) -> bool:
        """True when the Job Object's peak accounting reached the configured
        memory limit.

        The Job Object memory limit is the hard primary ceiling: when it kills
        the child before the 0.2 s sampler can record a breach sample, the
        job's peak memory still identifies the kill as a memory kill (D9).
        """
        if self.config is None:
            return False
        peak = self._job_peak_memory()
        if peak is None:
            return False
        limit = int(self.config.memory_ceiling_mb) * _MIB
        return peak[0] >= limit or peak[1] >= limit

    def _models_ready(self, port: int) -> bool:
        connection = None
        try:
            connection = http.client.HTTPConnection(
                "127.0.0.1", int(port), timeout=1.0)
            connection.request("GET", "/v1/models")
            response = connection.getresponse()
            response.read()
            return int(response.status) == 200
        except (OSError, http.client.HTTPException, ValueError):
            return False
        finally:
            if connection is not None:
                try:
                    connection.close()
                except Exception:
                    pass

    def start(self) -> None:
        """Spawn the child, wait for ``GET /v1/models`` and run the bind-scope
        probe; a no-op when the runtime is already ``ready``.

        Emits ``Loading local model…`` only when a start actually runs.  Any
        failure kills the child, marks the runtime ``failed`` (with
        ``last_failure_phase`` = ``"start"`` or ``"cancel"``) and raises
        ``MODEL_UNAVAILABLE`` / ``MODEL_MEMORY`` / ``MODEL_CANCELLED``.
        """
        if self.state == "ready":
            return
        if self.state == "starting":
            return
        self.state = "starting"
        self.last_failure_phase = None
        self.last_error = None
        self._ceiling_breached = False
        self._unmeasurable = False
        self.job_flags = 0
        self.job_memory_limit_bytes = 0
        self.job_process_limit_bytes = 0
        self._notify("Loading local model…")
        spawn_started: float | None = None
        verify_started = time.perf_counter()
        try:
            if self.config is None:
                raise ModelFailure("MODEL_UNAVAILABLE", "no local model config")
            try:
                manifest = verify_manifest_and_weights(self.config)
            finally:
                self.hash_s = round(time.perf_counter() - verify_started, 4)
            self.model_id = manifest.id
            self.manifest_sha256 = manifest.sha256

            port = _free_port()
            weights_path = str(self.config.weights_path)
            argv = [
                arg.replace("{host}", "127.0.0.1")
                   .replace("{port}", str(port))
                   .replace("{weights}", weights_path)
                for arg in self.config.command
            ]
            flags = 0
            if self._platform == "win32":
                flags = (
                    getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
                    | config._NO_WINDOW
                )
            factory = self._process_factory or subprocess.Popen
            spawn_started = time.perf_counter()
            process = factory(
                argv,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=flags,
            )
            self.process = process
            self.port = port
            self.pid = int(getattr(process, "pid", 0) or 0)
            if self._platform == "win32":
                try:
                    job = _create_job_object(self.config.memory_ceiling_mb)
                    self.job = job
                    self.job_flags = (
                        _JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
                        | _JOB_OBJECT_LIMIT_JOB_MEMORY
                        | _JOB_OBJECT_LIMIT_PROCESS_MEMORY
                    )
                    limit = int(self.config.memory_ceiling_mb) * _MIB
                    self.job_memory_limit_bytes = limit
                    self.job_process_limit_bytes = limit
                    _assign_process_to_job(job, self.pid)
                except OSError as error:
                    logger.warning(
                        "Local model: Windows Job Object could not be set up "
                        "(%s); the memory sampler remains the guard.", error)
            self._start_sampler()

            deadline = time.monotonic() + float(self.config.startup_timeout_s)
            while True:
                if self._cancel is not None and self._cancel():
                    raise ModelFailure(
                        "MODEL_CANCELLED", "cancelled while starting the local model")
                if self._ceiling_breached:
                    raise ModelFailure(
                        "MODEL_MEMORY",
                        "memory ceiling exceeded while loading the local model")
                if self._unmeasurable:
                    raise ModelFailure(
                        "MODEL_UNAVAILABLE", "child memory could not be measured")
                if process.poll() is not None:
                    if self._memory_kill_suspected():
                        raise ModelFailure(
                            "MODEL_MEMORY",
                            "memory ceiling exceeded while loading the local model")
                    raise ModelFailure(
                        "MODEL_UNAVAILABLE",
                        "runtime process exited before it was ready")
                if self._models_ready(port):
                    break
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise ModelFailure(
                        "MODEL_UNAVAILABLE",
                        "runtime did not become ready within the startup timeout")
                time.sleep(min(cancel_poll_s, remaining))

            probe = self._bind_probe or _default_bind_probe
            try:
                accepted = bool(probe(port))
            except Exception:
                accepted = False
            if accepted:
                raise ModelFailure(
                    "MODEL_UNAVAILABLE",
                    "runtime is listening beyond loopback; the local model was stopped")
            self.startup_s = round(time.perf_counter() - spawn_started, 4)
            self.state = "ready"
        except ModelFailure as error:
            if spawn_started is not None:
                self.startup_s = round(time.perf_counter() - spawn_started, 4)
            self.state = "failed"
            self.last_failure_phase = (
                "cancel" if error.code == "MODEL_CANCELLED" else "start")
            self.last_error = error.detail
            self._abort_child()
            raise
        except Exception as error:
            if spawn_started is not None:
                self.startup_s = round(time.perf_counter() - spawn_started, 4)
            self.state = "failed"
            self.last_failure_phase = "start"
            self.last_error = type(error).__name__
            self._abort_child()
            raise ModelFailure(
                "MODEL_UNAVAILABLE",
                f"runtime could not be started ({type(error).__name__})") from error

    # -- request -----------------------------------------------------------

    def _fail_request(self, error: ModelFailure) -> None:
        """Mark a killed/transport-failed request: failed state + killed tree."""
        self.state = "failed"
        self.last_failure_phase = (
            "cancel" if error.code == "MODEL_CANCELLED" else "request")
        self.last_error = error.detail
        self._abort_child()

    def chat(self, system: str, user: str, max_tokens: int) -> str:
        """Send one OpenAI-compatible chat request; return ``choices[0].message.content``.

        Lazy-start: if the runtime is not ``ready`` it calls :meth:`start`
        first.  The single request timer covers the request (including the
        one-time JSON-mode fallback); a 0.2 s loop polices cancel, the memory
        ceiling, the unmeasurable-tree flag, the deadline and child exit.  On
        a kill or transport failure the runtime is marked ``failed`` and the
        next request starts a fresh child on a fresh port.
        """
        if self.config is None:
            raise ModelFailure("MODEL_UNAVAILABLE", "no local model config")
        self.chat_s = 0.0
        self.request_sent = False
        self.last_failure_phase = None
        self.last_error = None
        self.constrained = bool(self.config.json_mode)
        if self.state != "ready":
            self.start()
        payload: dict[str, Any] = {
            "model": self.model_id or "local-model",
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": temperature,
            "max_tokens": int(max_tokens),
            "stream": False,
        }
        deadline = time.monotonic() + float(self.config.request_timeout_s)
        request_started = time.perf_counter()
        attempt = 0
        while True:
            use_format = bool(self.config.json_mode) and attempt == 0
            body = dict(payload)
            if use_format:
                body["response_format"] = {"type": "json_object"}
            result: dict[str, Any] = {}
            done = threading.Event()
            port = self.port

            def worker(body=body, result=result, done=done, port=port):
                connection = None
                try:
                    connection = http.client.HTTPConnection(
                        "127.0.0.1", int(port), timeout=None)
                    encoded = json.dumps(body).encode("utf-8")
                    connection.request(
                        "POST", "/v1/chat/completions", body=encoded,
                        headers={
                            "Content-Type": "application/json",
                            "Accept": "application/json",
                        })
                    response = connection.getresponse()
                    raw = response.read()
                    result["status"] = int(response.status)
                    result["body"] = raw
                except (OSError, http.client.HTTPException, ValueError) as error:
                    result["error"] = type(error).__name__
                except Exception as error:  # pragma: no cover - defensive
                    result["error"] = type(error).__name__
                finally:
                    if connection is not None:
                        try:
                            connection.close()
                        except Exception:
                            pass
                    done.set()

            self.request_sent = True
            thread = threading.Thread(
                target=worker, name="local-model-chat", daemon=True)
            thread.start()
            failure: ModelFailure | None = None
            while not done.is_set():
                if self._cancel is not None and self._cancel():
                    failure = ModelFailure(
                        "MODEL_CANCELLED",
                        "cancelled while waiting for the local model")
                    break
                if self._ceiling_breached:
                    failure = ModelFailure(
                        "MODEL_MEMORY",
                        "memory ceiling exceeded during the request")
                    break
                if self._unmeasurable:
                    failure = ModelFailure(
                        "MODEL_UNAVAILABLE", "child memory could not be measured")
                    break
                now = time.monotonic()
                if now >= deadline:
                    failure = ModelFailure(
                        "MODEL_TIMEOUT",
                        "the local model did not answer within the request timeout")
                    break
                if not self._process_alive():
                    # The child exited; give the helper a moment to surface the
                    # transport error, then fail the request.  A Job Object
                    # memory-limit kill is reported as MODEL_MEMORY.
                    if done.wait(0.2):
                        break
                    if self._memory_kill_suspected():
                        failure = ModelFailure(
                            "MODEL_MEMORY",
                            "memory ceiling exceeded during the request")
                    else:
                        failure = ModelFailure(
                            "MODEL_UNAVAILABLE",
                            "the local model process exited during the request")
                    break
                done.wait(min(cancel_poll_s, max(0.01, deadline - now)))
            self.chat_s = round(time.perf_counter() - request_started, 4)
            if failure is not None:
                self._fail_request(failure)
                raise failure
            if "error" in result:
                if self._memory_kill_suspected():
                    error = ModelFailure(
                        "MODEL_MEMORY",
                        "memory ceiling exceeded during the request")
                else:
                    error = ModelFailure(
                        "MODEL_UNAVAILABLE",
                        f"request failed ({result['error']})")
                self._fail_request(error)
                raise error
            status = int(result.get("status") or 0)
            raw = result.get("body") or b""
            self.constrained = bool(use_format)
            if status == 400 and use_format:
                # The runtime rejected response_format: retry once without it
                # and record constrained: false (same single request timer).
                attempt += 1
                self.constrained = False
                continue
            if status in (400, 413):
                # A rejected/unusable request: the child stays alive, the file
                # abstains MODEL_UNRESOLVED (status logged; no body).
                self.last_failure_phase = "request"
                self.last_error = f"HTTP {status}"
                raise ModelFailure(
                    "MODEL_UNRESOLVED",
                    f"runtime rejected the request with HTTP {status}")
            if status != 200:
                error = ModelFailure(
                    "MODEL_UNAVAILABLE", f"runtime returned HTTP {status}")
                self._fail_request(error)
                raise error
            try:
                data = json.loads(raw.decode("utf-8"))
                content = data["choices"][0]["message"]["content"]
            except (ValueError, UnicodeDecodeError, KeyError, IndexError, TypeError):
                error = ModelFailure(
                    "MODEL_UNAVAILABLE", "runtime returned an unusable response")
                self._fail_request(error)
                raise error
            if not isinstance(content, str):
                error = ModelFailure(
                    "MODEL_UNAVAILABLE", "runtime returned an unusable response")
                self._fail_request(error)
                raise error
            return content

    # -- close -------------------------------------------------------------

    def close(self) -> None:
        """Kill the child, close the Job Object, stop the sampler; idempotent."""
        self._abort_child()
        self.process = None
        self.pid = None
        self.port = None
        self.state = "stopped"
        if self._atexit_registered:
            self._atexit_registered = False
            try:
                atexit.unregister(self.close)
            except Exception:
                pass

    def __del__(self):  # best effort; close()/atexit are the real paths
        try:
            self._kill_child()
            self._close_job()
        except Exception:
            pass


__all__ = [
    "DEFAULT_JSON_MODE",
    "DEFAULT_MAX_LINES",
    "DEFAULT_MAX_OUTPUT_TOKENS",
    "DEFAULT_MAX_PROMPT_CHARS",
    "DEFAULT_MEMORY_CEILING_MB",
    "DEFAULT_REQUEST_TIMEOUT_S",
    "DEFAULT_STARTUP_TIMEOUT_S",
    "LocalModelConfig",
    "MODEL_CANCELLED",
    "MODEL_CODES",
    "MODEL_MEMORY",
    "MODEL_MESSAGES",
    "MODEL_OUTPUT",
    "MODEL_TIMEOUT",
    "MODEL_UNAVAILABLE",
    "MODEL_UNRESOLVED",
    "ModelFailure",
    "ModelManifest",
    "ModelRuntime",
    "cancel_poll_s",
    "context_token_bound",
    "load_local_model_config",
    "read_manifest",
    "rss_interval_s",
    "temperature",
    "verify_manifest_and_weights",
]
