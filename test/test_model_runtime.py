"""Local AI Slice 3a: the local-model config, manifest, weights verification
and child-process runtime (``model_runtime.py``), exercised against the
scripted stdlib fake runtime ``test/fake_model_runtime.py``.

Covers: config validation and defaults, the in-repo config vs in-repo
weights/manifest outcomes, the manifest/weights checks (commercial_ok,
streamed SHA-256, size, context_tokens bound, cache), the six MODEL_* messages
and ``ModelFailure``, the HTTP transport (http.client to 127.0.0.1; proxy env
ignored; redirects never followed; 400/413 -> MODEL_UNRESOLVED; other non-200
-> MODEL_UNAVAILABLE; JSON-mode fallback), the bind-scope probe (a 0.0.0.0
bind is accepted and the child killed; a refused probe passes), the Windows
Job Object (kill-on-close + memory limit; parent-kill test), the memory
sampler/ceiling/peak/breach, the single request timeout, cancel, crash, the
state machine/restart on a fresh port, close/atexit, the unmeasurable-tree
fail-safe, the non-Windows fallback seam and statement-free failure details.

The tests run with TMP/TEMP inside the repository, so the project-root seam is
always monkeypatched to ``tmp_path / "fake_project"`` and the config path to a
temp file; nothing is written outside pytest's temp directory.
"""
from __future__ import annotations

import ctypes
import hashlib
import json
import logging
import os
import socket
import subprocess
import sys
import threading
import time
from ctypes import wintypes
from pathlib import Path
from types import SimpleNamespace

import pytest

import config
import model_runtime
from model_runtime import (
    MODEL_CANCELLED,
    MODEL_CODES,
    MODEL_MEMORY,
    MODEL_MESSAGES,
    MODEL_OUTPUT,
    MODEL_TIMEOUT,
    MODEL_UNAVAILABLE,
    MODEL_UNRESOLVED,
    ModelFailure,
    ModelManifest,
    ModelRuntime,
    load_local_model_config,
    verify_manifest_and_weights,
)

FAKE = Path(__file__).resolve().parent / "fake_model_runtime.py"
REPO_ROOT = Path(__file__).resolve().parent.parent
MIB = 1024 * 1024

EXPECTED_MESSAGES = {
    "MODEL_UNAVAILABLE": "The local model is not available. The PDF was not imported.",
    "MODEL_TIMEOUT": "The local model did not finish in time. The PDF was not imported.",
    "MODEL_MEMORY": "The local model used too much memory and was stopped. The PDF was not imported.",
    "MODEL_OUTPUT": "The local model's answer could not be used. The PDF was not imported.",
    "MODEL_UNRESOLVED": "The local model could not read this statement. The PDF was not imported.",
    "MODEL_CANCELLED": "The local model was stopped. The PDF was not imported.",
}


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _machine_ipv4() -> str | None:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.settimeout(0.2)
        sock.connect(("10.255.255.255", 1))
        address = sock.getsockname()[0]
    except OSError:
        return None
    finally:
        sock.close()
    if not address or address.startswith("127."):
        return None
    return address


def _pid_alive(pid: int | None) -> bool:
    if not pid:
        return False
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    handle = kernel32.OpenProcess(0x1000, False, int(pid))
    if not handle:
        return False
    try:
        code = wintypes.DWORD()
        kernel32.GetExitCodeProcess.argtypes = [
            wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
            return False
        return code.value == 259  # STILL_ACTIVE
    finally:
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle(handle)


def _wait_until(predicate, timeout: float = 15.0, interval: float = 0.05):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(interval)
    return predicate()


def _log_events(path) -> list[dict]:
    if not Path(path).exists():
        return []
    events = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            events.append(json.loads(line))
    return events


def _write_files(tmp_path, *, weights_bytes=b"fake model weights " * 48,
                 manifest_overrides=None):
    """Weights + a valid manifest in ``tmp_path``; returns (weights, manifest, sha)."""
    weights = tmp_path / "weights.gguf"
    weights.write_bytes(weights_bytes)
    sha = hashlib.sha256(weights_bytes).hexdigest()
    manifest = {
        "id": "fake-model",
        "family": "fake",
        "revision": "fake/model@0000000",
        "quantisation": "Q4_K_M",
        "sha256": sha,
        "size_bytes": len(weights_bytes),
        "license_spdx": "Apache-2.0",
        "commercial_ok": True,
        "context_tokens": 24096,
    }
    if manifest_overrides:
        manifest.update(manifest_overrides)
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    return weights, manifest_path, sha


def _config_dict(weights, manifest, log_path=None, *, mode="normal",
                 command=None, command_extra=(), runtime=None):
    if command is None:
        command = [
            sys.executable, str(FAKE),
            "--host", "{host}", "--port", "{port}",
            "--weights", "{weights}", "--mode", mode,
        ]
        if log_path is not None:
            command += ["--log", str(log_path)]
        command += list(command_extra)
    data = {
        "enabled": True,
        "runtime": {
            "command": list(command),
            "max_lines": 150,
            "max_prompt_chars": 60000,
            "max_output_tokens": 4096,
            "startup_timeout_s": 90,
            "request_timeout_s": 300,
            "memory_ceiling_mb": 8192,
            "json_mode": True,
        },
        "weights": {"path": str(weights), "manifest": str(manifest)},
    }
    if runtime:
        data["runtime"].update(runtime)
    return data


def _env(tmp_path, monkeypatch, *, mode="normal", command=None,
         command_extra=(), runtime=None, weights_bytes=b"fake model weights " * 48,
         manifest_overrides=None, weights_path=None, manifest_path=None,
         log_name="fake.log", fake_root=None, write_config=True):
    """Write a complete fake model setup outside a fake project root."""
    root = fake_root or (tmp_path / "fake_project")
    root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(config, "PROJECT_ROOT", root)
    if weights_path is None:
        weights, manifest, sha = _write_files(
            tmp_path, weights_bytes=weights_bytes,
            manifest_overrides=manifest_overrides)
    else:
        weights = Path(weights_path)
        manifest = Path(manifest_path) if manifest_path is not None else (
            tmp_path / "manifest.json")
        sha = hashlib.sha256(weights.read_bytes()).hexdigest() if weights.exists() else "0" * 64
    log = tmp_path / log_name
    data = _config_dict(weights, manifest, log, mode=mode, command=command,
                        command_extra=command_extra, runtime=runtime)
    cfg_path = tmp_path / "local_ai.json"
    cfg_path.write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setattr(config, "LOCAL_AI_CONFIG_PATH", cfg_path)
    return SimpleNamespace(
        cfg_path=cfg_path, weights=weights, manifest=manifest, log=log,
        data=data, sha=sha, fake_root=root)


@pytest.fixture
def make_runtime(tmp_path, monkeypatch):
    """Factory: build a ModelRuntime + fake environment; closes at teardown."""
    created: list[ModelRuntime] = []

    def _make(*, mode="normal", command=None, command_extra=(),
              runtime=None, weights_bytes=b"fake model weights " * 48,
              manifest_overrides=None, log_name="fake.log", platform=None,
              **runtime_kwargs):
        env = _env(
            tmp_path, monkeypatch, mode=mode, command=command,
            command_extra=command_extra, runtime=runtime,
            weights_bytes=weights_bytes, manifest_overrides=manifest_overrides,
            log_name=log_name)
        cfg = load_local_model_config(env.cfg_path)
        assert cfg is not None
        rt = ModelRuntime(cfg, platform=platform, **runtime_kwargs)
        created.append(rt)
        return rt, env

    yield _make
    for rt in created:
        try:
            rt.close()
        except Exception:
            pass


class _ProxyTrap:
    """A local TCP listener that records any accepted connection."""

    def __init__(self):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(5)
        self.sock.settimeout(0.1)
        self.port = self.sock.getsockname()[1]
        self.accepted = 0
        self._stop = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self):
        while not self._stop.is_set():
            try:
                conn, _addr = self.sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            self.accepted += 1
            try:
                conn.close()
            except OSError:
                pass

    def close(self):
        self._stop.set()
        try:
            self.sock.close()
        except OSError:
            pass
        self.thread.join(timeout=2)


# ===========================================================================
# messages and ModelFailure
# ===========================================================================

class TestMessages:
    def test_six_codes_and_messages_are_the_design_ones(self):
        assert list(MODEL_CODES) == [
            "MODEL_UNAVAILABLE", "MODEL_TIMEOUT", "MODEL_MEMORY",
            "MODEL_OUTPUT", "MODEL_UNRESOLVED", "MODEL_CANCELLED"]
        assert MODEL_MESSAGES == EXPECTED_MESSAGES
        assert MODEL_UNAVAILABLE == EXPECTED_MESSAGES["MODEL_UNAVAILABLE"]
        assert MODEL_TIMEOUT == EXPECTED_MESSAGES["MODEL_TIMEOUT"]
        assert MODEL_MEMORY == EXPECTED_MESSAGES["MODEL_MEMORY"]
        assert MODEL_OUTPUT == EXPECTED_MESSAGES["MODEL_OUTPUT"]
        assert MODEL_UNRESOLVED == EXPECTED_MESSAGES["MODEL_UNRESOLVED"]
        assert MODEL_CANCELLED == EXPECTED_MESSAGES["MODEL_CANCELLED"]
        assert set(MODEL_MESSAGES) == set(MODEL_CODES)

    def test_model_failure_carries_code_detail_and_message(self):
        error = ModelFailure("MODEL_OUTPUT", "reply contained a digit")
        assert isinstance(error, Exception)
        assert error.code == "MODEL_OUTPUT"
        assert error.detail == "reply contained a digit"
        assert str(error) == EXPECTED_MESSAGES["MODEL_OUTPUT"]
        assert error.message == EXPECTED_MESSAGES["MODEL_OUTPUT"]

    def test_model_failure_supports_a_custom_message_for_no_text_layer(self):
        error = ModelFailure("NO_TEXT_LAYER", "no words",
                             message="This PDF has no readable text.")
        assert error.code == "NO_TEXT_LAYER"
        assert str(error) == "This PDF has no readable text."

    def test_code_constants_are_not_config_keys(self):
        assert model_runtime.temperature == 0
        assert model_runtime.rss_interval_s == 0.2
        assert model_runtime.cancel_poll_s == 0.2


# ===========================================================================
# config loading
# ===========================================================================

class TestConfig:
    def test_valid_config_loads_with_defaults(self, tmp_path, monkeypatch):
        root = tmp_path / "fake_project"
        root.mkdir()
        monkeypatch.setattr(config, "PROJECT_ROOT", root)
        weights = tmp_path / "w.gguf"
        manifest = tmp_path / "m.json"
        data = _config_dict(weights, manifest)
        data["runtime"] = {"command": data["runtime"]["command"]}
        cfg_path = tmp_path / "local_ai.json"
        cfg_path.write_text(json.dumps(data), encoding="utf-8")
        monkeypatch.setattr(config, "LOCAL_AI_CONFIG_PATH", cfg_path)

        cfg = load_local_model_config()
        assert cfg is not None
        assert list(cfg.command) == data["runtime"]["command"]
        assert cfg.weights_path == weights
        assert cfg.manifest_path == manifest
        assert cfg.max_lines == 150
        assert cfg.max_prompt_chars == 60000
        assert cfg.max_output_tokens == 4096
        assert cfg.startup_timeout_s == 90
        assert cfg.request_timeout_s == 300
        assert cfg.memory_ceiling_mb == 8192
        assert cfg.json_mode is True
        # An explicit path overrides the module attribute.
        assert load_local_model_config(cfg_path) == cfg

    def test_reads_the_config_path_attribute_at_call_time(self, tmp_path, monkeypatch):
        root = tmp_path / "fake_project"
        root.mkdir()
        monkeypatch.setattr(config, "PROJECT_ROOT", root)
        data = _config_dict(tmp_path / "w.gguf", tmp_path / "m.json")
        first = tmp_path / "first.json"
        second = tmp_path / "second.json"
        first.write_text(json.dumps(data), encoding="utf-8")
        data2 = dict(data, enabled=False)
        second.write_text(json.dumps(data2), encoding="utf-8")
        monkeypatch.setattr(config, "LOCAL_AI_CONFIG_PATH", first)
        assert load_local_model_config() is not None
        monkeypatch.setattr(config, "LOCAL_AI_CONFIG_PATH", second)
        assert load_local_model_config() is None

    def _valid(self, tmp_path):
        return _config_dict(tmp_path / "w.gguf", tmp_path / "m.json")

    def test_missing_file_is_disabled_and_logged(self, tmp_path, monkeypatch, caplog):
        root = tmp_path / "fake_project"
        root.mkdir()
        monkeypatch.setattr(config, "PROJECT_ROOT", root)
        monkeypatch.setattr(config, "LOCAL_AI_CONFIG_PATH", tmp_path / "absent.json")
        with caplog.at_level(logging.DEBUG):
            assert load_local_model_config() is None
        assert any("local model" in record.getMessage().lower()
                   for record in caplog.records)

    @pytest.mark.parametrize("mutate", [
        lambda d: d.__setitem__("enabled", False),
        lambda d: d.pop("enabled"),
        lambda d: d.__setitem__("enabled", "true"),
        lambda d: d.pop("runtime"),
        lambda d: d["runtime"].pop("command"),
        lambda d: d["runtime"].__setitem__("command", []),
        lambda d: d["runtime"].__setitem__("command", "python"),
        lambda d: d["runtime"].__setitem__("command", [1, "{host}", "{port}", "{weights}"]),
        lambda d: d["runtime"].__setitem__(
            "command", ["exe", "-m", "{weights}", "--host", "{host}"]),
        lambda d: d["runtime"].__setitem__(
            "command", ["exe", "-m", "{weights}", "--port", "{port}"]),
        lambda d: d["runtime"].__setitem__(
            "command", ["exe", "--host", "{host}", "--port", "{port}"]),
        lambda d: d["runtime"].__setitem__("max_lines", 0),
        lambda d: d["runtime"].__setitem__("max_lines", -5),
        lambda d: d["runtime"].__setitem__("max_lines", "150"),
        lambda d: d["runtime"].__setitem__("max_lines", True),
        lambda d: d["runtime"].__setitem__("max_prompt_chars", 0),
        lambda d: d["runtime"].__setitem__("max_output_tokens", 0),
        lambda d: d["runtime"].__setitem__("startup_timeout_s", 0),
        lambda d: d["runtime"].__setitem__("request_timeout_s", 0),
        lambda d: d["runtime"].__setitem__("memory_ceiling_mb", 0),
        lambda d: d["runtime"].__setitem__("json_mode", "yes"),
        lambda d: d.pop("weights"),
        lambda d: d["weights"].__setitem__("path", ""),
        lambda d: d["weights"].__setitem__("manifest", ""),
        lambda d: d["weights"].__setitem__("path", 123),
    ])
    def test_invalid_configs_are_disabled_and_logged(self, tmp_path, monkeypatch,
                                                     caplog, mutate):
        root = tmp_path / "fake_project"
        root.mkdir()
        monkeypatch.setattr(config, "PROJECT_ROOT", root)
        data = self._valid(tmp_path)
        mutate(data)
        cfg_path = tmp_path / "local_ai.json"
        cfg_path.write_text(json.dumps(data), encoding="utf-8")
        monkeypatch.setattr(config, "LOCAL_AI_CONFIG_PATH", cfg_path)
        with caplog.at_level(logging.DEBUG):
            assert load_local_model_config() is None
        assert any("local model" in record.getMessage().lower()
                   for record in caplog.records)

    def test_unparseable_and_non_object_json_are_disabled(self, tmp_path, monkeypatch):
        root = tmp_path / "fake_project"
        root.mkdir()
        monkeypatch.setattr(config, "PROJECT_ROOT", root)
        cfg_path = tmp_path / "local_ai.json"
        monkeypatch.setattr(config, "LOCAL_AI_CONFIG_PATH", cfg_path)
        cfg_path.write_text("{not json", encoding="utf-8")
        assert load_local_model_config() is None
        cfg_path.write_text("[1, 2]", encoding="utf-8")
        assert load_local_model_config() is None

    def test_in_repo_config_is_refused_and_logged(self, tmp_path, monkeypatch, caplog):
        fake_root = tmp_path / "fake_project"
        (fake_root / "SystemState").mkdir(parents=True)
        data = _config_dict(tmp_path / "w.gguf", tmp_path / "m.json")
        cfg_path = fake_root / "SystemState" / "local_ai.json"
        cfg_path.write_text(json.dumps(data), encoding="utf-8")
        monkeypatch.setattr(config, "PROJECT_ROOT", fake_root)
        monkeypatch.setattr(config, "LOCAL_AI_CONFIG_PATH", cfg_path)
        with caplog.at_level(logging.DEBUG):
            assert load_local_model_config() is None
        messages = " ".join(record.getMessage().lower() for record in caplog.records)
        assert "inside the project root" in messages or "refused" in messages

    def test_in_repo_weights_or_manifest_loads_but_fails_verification(
            self, tmp_path, monkeypatch):
        fake_root = tmp_path / "fake_project"
        fake_root.mkdir()
        monkeypatch.setattr(config, "PROJECT_ROOT", fake_root)
        outside_weights, outside_manifest, _sha = _write_files(tmp_path)

        # weights inside the project root, manifest outside
        in_repo_weights = fake_root / "weights.gguf"
        in_repo_weights.write_bytes(outside_weights.read_bytes())
        data = _config_dict(in_repo_weights, outside_manifest)
        cfg_path = tmp_path / "cfg1.json"
        cfg_path.write_text(json.dumps(data), encoding="utf-8")
        cfg = load_local_model_config(cfg_path)
        assert cfg is not None  # in-repo weights is not a load failure
        with pytest.raises(ModelFailure) as caught:
            verify_manifest_and_weights(cfg)
        assert caught.value.code == "MODEL_UNAVAILABLE"
        assert "project root" in caught.value.detail

        # manifest inside the project root, weights outside
        in_repo_manifest = fake_root / "manifest.json"
        in_repo_manifest.write_bytes(outside_manifest.read_bytes())
        data = _config_dict(outside_weights, in_repo_manifest)
        cfg_path = tmp_path / "cfg2.json"
        cfg_path.write_text(json.dumps(data), encoding="utf-8")
        cfg = load_local_model_config(cfg_path)
        assert cfg is not None
        with pytest.raises(ModelFailure) as caught:
            verify_manifest_and_weights(cfg)
        assert caught.value.code == "MODEL_UNAVAILABLE"
        assert "project root" in caught.value.detail


# ===========================================================================
# manifest and weights verification
# ===========================================================================

class TestVerify:
    def _cfg(self, tmp_path, monkeypatch, weights=None, manifest=None, **overrides):
        fake_root = tmp_path / "fake_project"
        fake_root.mkdir(exist_ok=True)
        monkeypatch.setattr(config, "PROJECT_ROOT", fake_root)
        if weights is None or manifest is None:
            weights, manifest, _sha = _write_files(
                tmp_path, manifest_overrides=overrides or None)
        cfg_path = tmp_path / "local_ai.json"
        data = _config_dict(weights, manifest)
        cfg_path.write_text(json.dumps(data), encoding="utf-8")
        cfg = load_local_model_config(cfg_path)
        assert cfg is not None
        return cfg, weights, manifest

    def test_valid_manifest_and_weights_verify(self, tmp_path, monkeypatch):
        cfg, weights, manifest = self._cfg(tmp_path, monkeypatch)
        result = verify_manifest_and_weights(cfg)
        assert isinstance(result, ModelManifest)
        assert result.id == "fake-model"
        assert result.sha256 == hashlib.sha256(weights.read_bytes()).hexdigest()
        assert result.commercial_ok is True
        assert result.context_tokens == 24096

    def test_verification_is_cached_by_path_size_mtime(self, tmp_path, monkeypatch):
        cfg, weights, manifest = self._cfg(tmp_path, monkeypatch)
        calls = []
        original = model_runtime._stream_sha256

        def counting(path):
            calls.append(str(path))
            return original(path)

        monkeypatch.setattr(model_runtime, "_stream_sha256", counting)
        verify_manifest_and_weights(cfg)
        assert len(calls) == 1
        verify_manifest_and_weights(cfg)
        assert len(calls) == 1  # cached by path + size + mtime
        # Changing the weights bytes invalidates the cache and fails the hash.
        with open(weights, "ab") as handle:
            handle.write(b"tampered")
        with pytest.raises(ModelFailure) as caught:
            verify_manifest_and_weights(cfg)
        assert caught.value.code == "MODEL_UNAVAILABLE"
        assert "sha256" in caught.value.detail.lower()
        assert len(calls) == 2

    def test_commercial_ok_false_is_unavailable(self, tmp_path, monkeypatch):
        cfg, _weights, _manifest = self._cfg(
            tmp_path, monkeypatch, commercial_ok=False)
        with pytest.raises(ModelFailure) as caught:
            verify_manifest_and_weights(cfg)
        assert caught.value.code == "MODEL_UNAVAILABLE"
        assert "commercial_ok" in caught.value.detail

    def test_sha256_mismatch_is_unavailable(self, tmp_path, monkeypatch):
        cfg, _weights, _manifest = self._cfg(
            tmp_path, monkeypatch, sha256="0" * 64)
        with pytest.raises(ModelFailure) as caught:
            verify_manifest_and_weights(cfg)
        assert caught.value.code == "MODEL_UNAVAILABLE"
        assert "sha256" in caught.value.detail.lower()

    def test_size_mismatch_is_unavailable(self, tmp_path, monkeypatch):
        cfg, _weights, _manifest = self._cfg(
            tmp_path, monkeypatch, size_bytes=123456789)
        with pytest.raises(ModelFailure) as caught:
            verify_manifest_and_weights(cfg)
        assert caught.value.code == "MODEL_UNAVAILABLE"
        assert "size" in caught.value.detail.lower()

    def test_size_is_not_required(self, tmp_path, monkeypatch):
        weights, manifest, _sha = _write_files(tmp_path)
        data = json.loads(manifest.read_text(encoding="utf-8"))
        data.pop("size_bytes")
        manifest.write_text(json.dumps(data), encoding="utf-8")
        cfg, _w, _m = self._cfg(tmp_path, monkeypatch, weights, manifest)
        assert verify_manifest_and_weights(cfg).id == "fake-model"

    def test_missing_weights_is_unavailable(self, tmp_path, monkeypatch):
        weights, manifest, _sha = _write_files(tmp_path)
        weights.unlink()
        cfg, _w, _m = self._cfg(tmp_path, monkeypatch, weights, manifest)
        with pytest.raises(ModelFailure) as caught:
            verify_manifest_and_weights(cfg)
        assert caught.value.code == "MODEL_UNAVAILABLE"
        assert caught.value.detail

    def test_bad_manifest_json_and_missing_fields_are_unavailable(
            self, tmp_path, monkeypatch):
        weights, manifest, _sha = _write_files(tmp_path)
        manifest.write_text("{not json", encoding="utf-8")
        cfg, _w, _m = self._cfg(tmp_path, monkeypatch, weights, manifest)
        with pytest.raises(ModelFailure) as caught:
            verify_manifest_and_weights(cfg)
        assert caught.value.code == "MODEL_UNAVAILABLE"

        bad = {"id": "", "family": "x", "revision": "r", "quantisation": "q",
               "sha256": "0" * 64, "license_spdx": "MIT",
               "commercial_ok": True, "context_tokens": 24096}
        manifest.write_text(json.dumps(bad), encoding="utf-8")
        cfg, _w, _m = self._cfg(tmp_path, monkeypatch, weights, manifest)
        with pytest.raises(ModelFailure) as caught:
            verify_manifest_and_weights(cfg)
        assert caught.value.code == "MODEL_UNAVAILABLE"

    def test_context_tokens_bound_is_max_output_plus_ceil_of_prompt_over_three(
            self, tmp_path, monkeypatch):
        _cfg0, weights, manifest = self._cfg(tmp_path, monkeypatch)
        sha = hashlib.sha256(weights.read_bytes()).hexdigest()
        # Defaults: 4096 + ceil(60000 / 3) = 4096 + 20000 = 24096.
        data = _config_dict(weights, manifest)
        assert model_runtime.context_token_bound(
            load_local_model_config(self._write_cfg(tmp_path, data))) == 24096

        # A small-config bound: 10 + ceil(30 / 3) = 20.
        data = _config_dict(
            weights, manifest,
            runtime={"max_output_tokens": 10, "max_prompt_chars": 30})
        data["runtime"]["max_lines"] = 5
        cfg_path = self._write_cfg(tmp_path, data)
        cfg = load_local_model_config(cfg_path)
        assert model_runtime.context_token_bound(cfg) == 20

        manifest_data = {
            "id": "fake-model", "family": "fake", "revision": "r",
            "quantisation": "Q4", "sha256": sha,
            "license_spdx": "Apache-2.0", "commercial_ok": True,
            "context_tokens": 19,
        }
        manifest.write_text(json.dumps(manifest_data), encoding="utf-8")
        with pytest.raises(ModelFailure) as caught:
            verify_manifest_and_weights(cfg)
        assert caught.value.code == "MODEL_UNAVAILABLE"
        assert "context_tokens" in caught.value.detail

        manifest_data["context_tokens"] = 20
        manifest.write_text(json.dumps(manifest_data), encoding="utf-8")
        assert verify_manifest_and_weights(cfg).context_tokens == 20

    def _write_cfg(self, tmp_path, data):
        fake_root = tmp_path / "fake_project"
        fake_root.mkdir(exist_ok=True)
        cfg_path = tmp_path / "bound.json"
        cfg_path.write_text(json.dumps(data), encoding="utf-8")
        return cfg_path

    def test_failure_detail_is_statement_free(self, tmp_path, monkeypatch):
        weights, manifest, _sha = _write_files(tmp_path)
        # Statement-looking bytes in the weights must not be echoed by a
        # failing verification (the manifest hash no longer matches).
        secret = b"SECRET STATEMENT TEXT 12345"
        weights.write_bytes(secret)
        cfg, _w, _m = self._cfg(tmp_path, monkeypatch, weights, manifest)
        with pytest.raises(ModelFailure) as caught:
            verify_manifest_and_weights(cfg)
        assert "SECRET STATEMENT" not in caught.value.detail
        assert "SECRET STATEMENT" not in str(caught.value)
        assert "12345" not in caught.value.detail


# ===========================================================================
# runtime: real fake child
# ===========================================================================

class TestRuntime:
    def test_start_and_chat_with_the_fake_child(self, make_runtime):
        rt, env = make_runtime()
        assert rt.state == "stopped"
        assert rt.port is None
        assert not env.log.exists()  # lazy: no child until the first request

        content = rt.chat("system prompt", "user prompt", 16)
        assert isinstance(content, str) and "rows" in content
        assert rt.state == "ready"
        assert rt.model_id == "fake-model"
        assert rt.manifest_sha256 == env.sha
        assert rt.constrained is True
        assert rt.request_sent is True
        assert rt.chat_s is not None and rt.chat_s > 0
        assert rt.startup_s > 0
        assert rt.hash_s >= 0
        assert isinstance(rt.port, int)
        assert rt.pid and _pid_alive(rt.pid)
        # The sampler measured the tree from spawn: total = commit + working set.
        assert rt.samples >= 1
        assert rt.peak_total_mb is not None and rt.peak_total_mb > 0
        assert rt.peak_commit_mb is not None and rt.peak_commit_mb > 0
        assert rt.peak_working_set_mb is not None
        assert abs(rt.peak_total_mb - (rt.peak_commit_mb + rt.peak_working_set_mb)) < 50.0

        events = _log_events(env.log)
        assert [e["event"] for e in events].count("serve") == 1
        chats = [e for e in events if e["event"] == "chat"]
        assert len(chats) == 1
        assert chats[0]["response_format"] is True
        assert chats[0]["mode"] == "normal"

        # One child reused across requests.
        pid = rt.pid
        rt.begin_document()
        assert rt.request_sent is False
        assert rt.chat_s == 0.0
        rt.chat("system prompt", "second prompt", 16)
        assert rt.pid == pid
        assert rt.samples >= 2
        assert len([e for e in _log_events(env.log) if e["event"] == "chat"]) == 2

        atexit_before = rt.atexit_registered
        rt.close()
        assert rt.state == "stopped"
        assert rt.atexit_registered is False
        assert _wait_until(lambda: not _pid_alive(pid), timeout=10)
        rt.close()  # idempotent

    def test_spawn_flags_are_creation_group_plus_no_window(self, tmp_path,
                                                           monkeypatch):
        captured = {}

        def factory(argv, **kwargs):
            captured["argv"] = list(argv)
            captured["kwargs"] = dict(kwargs)
            raise RuntimeError("simulated spawn failure")

        env = _env(tmp_path, monkeypatch)
        cfg = load_local_model_config(env.cfg_path)
        rt = ModelRuntime(cfg, process_factory=factory)
        try:
            with pytest.raises(ModelFailure) as caught:
                rt.chat("s", "u", 8)
            assert caught.value.code == "MODEL_UNAVAILABLE"
            assert rt.state == "failed"
            assert rt.last_failure_phase == "start"
            argv = captured["argv"]
            assert argv[0] == sys.executable
            assert "127.0.0.1" in argv
            assert str(env.weights) in argv
            assert not any("{host}" in arg or "{port}" in arg or "{weights}" in arg
                           for arg in argv)
            flags = captured["kwargs"]["creationflags"]
            assert flags & subprocess.CREATE_NEW_PROCESS_GROUP
            assert flags & config._NO_WINDOW
            assert captured["kwargs"]["stdin"] == subprocess.DEVNULL
            assert captured["kwargs"]["stdout"] == subprocess.DEVNULL
            assert captured["kwargs"]["stderr"] == subprocess.DEVNULL
        finally:
            rt.close()

    def test_never_ready_child_times_out_to_unavailable(self, tmp_path, monkeypatch):
        command = [sys.executable, "-c", "import time; time.sleep(60)",
                   "{host}", "{port}", "{weights}"]
        env = _env(tmp_path, monkeypatch, command=command,
                   runtime={"startup_timeout_s": 1})
        cfg = load_local_model_config(env.cfg_path)
        rt = ModelRuntime(cfg)
        try:
            started = time.monotonic()
            with pytest.raises(ModelFailure) as caught:
                rt.chat("s", "u", 8)
            elapsed = time.monotonic() - started
            assert caught.value.code == "MODEL_UNAVAILABLE"
            assert "ready" in caught.value.detail.lower()
            assert 0.8 <= elapsed < 8.0
            assert rt.state == "failed"
            assert rt.last_failure_phase == "start"
            assert rt.request_sent is False
            assert rt.startup_s >= 0.8
            child = rt.pid
            rt.close()
            assert _wait_until(lambda: not _pid_alive(child), timeout=10)
        finally:
            rt.close()

    def test_child_exiting_before_ready_is_unavailable(self, tmp_path, monkeypatch):
        command = [sys.executable, "-c", "import sys; sys.exit(3)",
                   "{host}", "{port}", "{weights}"]
        env = _env(tmp_path, monkeypatch, command=command)
        cfg = load_local_model_config(env.cfg_path)
        rt = ModelRuntime(cfg)
        try:
            with pytest.raises(ModelFailure) as caught:
                rt.chat("s", "u", 8)
            assert caught.value.code == "MODEL_UNAVAILABLE"
            assert rt.state == "failed"
            assert rt.last_failure_phase == "start"
        finally:
            rt.close()

    def test_bind_scope_probe_accepts_a_zero_bind_and_kills_the_child(
            self, make_runtime):
        ipv4 = _machine_ipv4()
        if ipv4 is None:
            pytest.skip("no non-loopback IPv4 address to probe")
        rt, env = make_runtime(mode="bind_all")
        with pytest.raises(ModelFailure) as caught:
            rt.chat("s", "u", 8)
        assert caught.value.code == "MODEL_UNAVAILABLE"
        assert "loopback" in caught.value.detail.lower()
        assert rt.state == "failed"
        assert rt.last_failure_phase == "start"
        child = rt.pid
        assert _wait_until(lambda: not _pid_alive(child), timeout=10)

    def test_bind_scope_probe_refused_passes_and_accepted_kills(
            self, make_runtime):
        seen = []

        def refused(port):
            seen.append(port)
            return False

        rt, _env_ = make_runtime(bind_probe=refused)
        content = rt.chat("s", "u", 8)
        assert "rows" in content
        assert seen == [rt.port]
        rt.close()

        def accepted(port):
            return True

        rt2, _env2 = make_runtime(bind_probe=accepted)
        with pytest.raises(ModelFailure) as caught:
            rt2.chat("s", "u", 8)
        assert caught.value.code == "MODEL_UNAVAILABLE"
        assert "loopback" in caught.value.detail.lower()
        child = rt2.pid
        assert _wait_until(lambda: not _pid_alive(child), timeout=10)

    def test_proxy_environment_is_ignored(self, make_runtime, monkeypatch):
        trap = _ProxyTrap()
        try:
            for name in ("HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy",
                         "HTTPS_PROXY", "https_proxy"):
                monkeypatch.setenv(name, f"http://127.0.0.1:{trap.port}")
            monkeypatch.delenv("NO_PROXY", raising=False)
            monkeypatch.delenv("no_proxy", raising=False)
            rt, env = make_runtime()
            content = rt.chat("s", "u", 8)
            assert "rows" in content
            time.sleep(0.2)
            assert trap.accepted == 0
            # The transport is http.client to 127.0.0.1; the prompt never
            # reached the proxy.
            chats = [e for e in _log_events(env.log) if e["event"] == "chat"]
            assert len(chats) == 1
        finally:
            trap.close()

    def test_redirect_response_is_not_followed(self, make_runtime):
        rt, env = make_runtime(mode="redirect")
        with pytest.raises(ModelFailure) as caught:
            rt.chat("s", "u", 8)
        assert caught.value.code == "MODEL_UNAVAILABLE"
        assert "302" in caught.value.detail
        events = _log_events(env.log)
        assert not [e for e in events if e["event"] == "redirect_target"]
        assert rt.state == "failed"
        rt.close()

    def test_http_413_maps_to_unresolved_and_keeps_the_child(self, make_runtime):
        rt, env = make_runtime(mode="http_413")
        with pytest.raises(ModelFailure) as caught:
            rt.chat("s", "u", 8)
        assert caught.value.code == "MODEL_UNRESOLVED"
        assert "413" in caught.value.detail
        assert rt.state == "ready"
        assert rt.request_sent is True
        assert rt.chat_s is not None and rt.chat_s > 0
        # No HTTP body and no prompt/reply text in the detail.
        assert "fake-body-marker" not in caught.value.detail
        assert "system prompt" not in caught.value.detail
        child = rt.pid
        assert _pid_alive(child)
        rt.close()
        assert _wait_until(lambda: not _pid_alive(child), timeout=10)

    def test_http_400_maps_to_unresolved_after_the_json_mode_retry(
            self, make_runtime):
        rt, env = make_runtime(mode="http_400")
        with pytest.raises(ModelFailure) as caught:
            rt.chat("s", "u", 8)
        assert caught.value.code == "MODEL_UNRESOLVED"
        assert rt.constrained is False
        events = [e for e in _log_events(env.log) if e["event"] == "chat"]
        assert [e["response_format"] for e in events] == [True, False]
        # With json_mode off there is no retry: one 400 -> unresolved.
        rt2, env2 = make_runtime(
            mode="http_400", runtime={"json_mode": False},
            log_name="fake2.log")
        with pytest.raises(ModelFailure) as caught2:
            rt2.chat("s", "u", 8)
        assert caught2.value.code == "MODEL_UNRESOLVED"
        events2 = [e for e in _log_events(env2.log) if e["event"] == "chat"]
        assert [e["response_format"] for e in events2] == [False]

    def test_http_500_maps_to_unavailable_without_the_body(self, make_runtime):
        rt, _env_ = make_runtime(mode="http_500")
        with pytest.raises(ModelFailure) as caught:
            rt.chat("s", "u", 8)
        assert caught.value.code == "MODEL_UNAVAILABLE"
        assert "500" in caught.value.detail
        assert "fake-body-marker" not in caught.value.detail
        assert "fake-body-marker" not in str(caught.value)
        assert rt.state == "failed"
        child = rt.pid
        assert _wait_until(lambda: not _pid_alive(child), timeout=10)

    def test_json_mode_400_is_retried_once_without_and_records_unconstrained(
            self, make_runtime):
        rt, env = make_runtime(mode="json_400")
        content = rt.chat("s", "u", 8)
        assert "rows" in content
        assert rt.constrained is False
        assert rt.state == "ready"
        events = [e for e in _log_events(env.log) if e["event"] == "chat"]
        assert [e["response_format"] for e in events] == [True, False]
        rt.close()

    def test_json_mode_false_sends_no_response_format(self, make_runtime):
        rt, env = make_runtime(runtime={"json_mode": False})
        assert "rows" in rt.chat("s", "u", 8)
        assert rt.constrained is False
        events = [e for e in _log_events(env.log) if e["event"] == "chat"]
        assert [e["response_format"] for e in events] == [False]
        rt.close()

    def test_request_timeout_kills_the_child_and_raises_timeout(self, make_runtime):
        rt, env = make_runtime(
            mode="slow", command_extra=["--delay", "5"],
            runtime={"request_timeout_s": 1})
        started = time.monotonic()
        with pytest.raises(ModelFailure) as caught:
            rt.chat("s", "u", 8)
        elapsed = time.monotonic() - started
        assert caught.value.code == "MODEL_TIMEOUT"
        assert 0.8 <= elapsed < 5.0
        assert rt.state == "failed"
        assert rt.last_failure_phase == "request"
        assert rt.request_sent is True
        assert rt.chat_s is not None and rt.chat_s >= 0.8
        child = rt.pid
        assert _wait_until(lambda: not _pid_alive(child), timeout=10)
        # The one request timer is the only deadline: no separate doc timer.
        assert rt.config.request_timeout_s == 1

    def test_restart_after_a_crash_uses_a_fresh_child_and_port(self, make_runtime):
        rt, env = make_runtime(mode="crash_once")
        with pytest.raises(ModelFailure) as caught:
            rt.chat("s", "u", 8)
        assert caught.value.code == "MODEL_UNAVAILABLE"
        assert rt.state == "failed"
        assert rt.last_failure_phase == "request"
        first_pid = rt.pid
        first_port = rt.port
        assert _wait_until(lambda: not _pid_alive(first_pid), timeout=10)

        content = rt.chat("s", "u", 8)
        assert "rows" in content
        assert rt.state == "ready"
        assert rt.pid != first_pid
        assert rt.port != first_port
        assert _pid_alive(rt.pid)
        # The second child answers; the first crashed before replying.
        events = [e for e in _log_events(env.log) if e["event"] == "chat"]
        assert len(events) == 2
        rt.close()

    def test_two_different_runtimes_are_independent(self, tmp_path, monkeypatch):
        # Two runtimes are two children: ModelRowSource's two-start-failure
        # disable is the only cross-file state, not the runtime itself.
        env = _env(tmp_path, monkeypatch, log_name="two.log")
        cfg = load_local_model_config(env.cfg_path)
        rt1 = ModelRuntime(cfg)
        rt2 = ModelRuntime(cfg)
        try:
            rt1.chat("s", "u", 8)
            rt2.chat("s", "u", 8)
            assert rt1.pid != rt2.pid
            assert rt1.port != rt2.port
        finally:
            rt1.close()
            rt2.close()
        assert rt1.state == "stopped"
        assert rt2.state == "stopped"

    def test_cancel_kills_the_child_within_the_poll_and_raises_cancelled(
            self, make_runtime):
        cancelled = [False]
        rt, _env_ = make_runtime(
            mode="slow", command_extra=["--delay", "5"],
            runtime={"request_timeout_s": 10},
            cancel=lambda: cancelled[0])
        timer = threading.Timer(0.3, lambda: cancelled.__setitem__(0, True))
        timer.start()
        started = time.monotonic()
        try:
            with pytest.raises(ModelFailure) as caught:
                rt.chat("s", "u", 8)
            elapsed = time.monotonic() - started
        finally:
            timer.cancel()
        assert caught.value.code == "MODEL_CANCELLED"
        assert 0.25 <= elapsed < 0.2 + 2.0
        assert rt.state == "failed"
        assert rt.last_failure_phase == "cancel"
        assert rt.request_sent is True
        child = rt.pid
        assert _wait_until(lambda: not _pid_alive(child), timeout=10)

    def test_memory_ceiling_breach_is_sampled_and_kills_with_memory(
            self, make_runtime):
        low = (100.0, 60.0, 40.0)
        high = (9100.0, 6100.0, 3000.0)
        readings = {"count": 0}

        def reader(pid):
            readings["count"] += 1
            # Healthy during the quick startup, over the ceiling once the
            # slow request is in flight.
            return low if readings["count"] <= 2 else high

        rt, _env_ = make_runtime(
            mode="slow", command_extra=["--delay", "5"],
            runtime={"request_timeout_s": 10}, rss_reader=reader)
        started = time.monotonic()
        with pytest.raises(ModelFailure) as caught:
            rt.chat("s", "u", 8)
        elapsed = time.monotonic() - started
        assert caught.value.code == "MODEL_MEMORY"
        assert elapsed < 3.0
        assert rt.state == "failed"
        assert rt.last_failure_phase == "request"
        # The breach sample is included in the reported peak.
        assert rt.peak_total_mb == 9100.0
        assert rt.peak_commit_mb == 6100.0
        assert rt.peak_working_set_mb == 3000.0
        assert rt.samples >= 3
        child = rt.pid
        assert _wait_until(lambda: not _pid_alive(child), timeout=10)

    def test_memory_ceiling_breach_during_load_is_memory(self, make_runtime):
        rt, _env_ = make_runtime(
            mode="slow", command_extra=["--delay", "5"],
            runtime={"request_timeout_s": 10},
            rss_reader=lambda pid: (10000.0, 7000.0, 3000.0))
        with pytest.raises(ModelFailure) as caught:
            rt.chat("s", "u", 8)
        assert caught.value.code == "MODEL_MEMORY"
        assert rt.state == "failed"
        assert rt.last_failure_phase in ("start", "request")
        assert rt.peak_total_mb == 10000.0
        child = rt.pid
        assert _wait_until(lambda: not _pid_alive(child), timeout=10)

    def test_sampler_reports_peak_growth_over_a_request(self, make_runtime):
        readings = [
            (100.0, 60.0, 40.0), (130.0, 80.0, 50.0), (160.0, 90.0, 70.0),
            (120.0, 70.0, 50.0),
        ]
        state = {"index": 0}

        def reader(pid):
            index = min(state["index"], len(readings) - 1)
            state["index"] += 1
            return readings[index]

        rt, _env_ = make_runtime(
            mode="slow", command_extra=["--delay", "1"],
            runtime={"request_timeout_s": 10}, rss_reader=reader)
        content = rt.chat("s", "u", 8)
        assert "rows" in content
        assert rt.peak_total_mb == 160.0
        assert rt.peak_commit_mb == 90.0
        assert rt.peak_working_set_mb == 70.0
        assert rt.samples >= 3
        rt.close()

    def test_unmeasurable_tree_is_unavailable(self, make_runtime):
        rt, _env_ = make_runtime(
            mode="slow", command_extra=["--delay", "5"],
            runtime={"request_timeout_s": 10}, rss_reader=lambda pid: None)
        with pytest.raises(ModelFailure) as caught:
            rt.chat("s", "u", 8)
        assert caught.value.code == "MODEL_UNAVAILABLE"
        assert "memory" in caught.value.detail.lower()
        assert rt.state == "failed"
        child = rt.pid
        assert _wait_until(lambda: not _pid_alive(child), timeout=10)

    def test_job_object_has_kill_on_close_and_the_memory_limit(self, make_runtime):
        rt, _env_ = make_runtime(runtime={"memory_ceiling_mb": 4096})
        rt.chat("s", "u", 8)
        assert rt.job is not None
        assert rt.job_flags & model_runtime._JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        assert rt.job_flags & model_runtime._JOB_OBJECT_LIMIT_JOB_MEMORY
        assert rt.job_memory_limit_bytes == 4096 * MIB
        assert rt.job_process_limit_bytes == 4096 * MIB
        rt.close()

    def test_atexit_is_registered_while_a_child_is_live(self, make_runtime):
        rt, _env_ = make_runtime()
        assert rt.atexit_registered is True
        rt.chat("s", "u", 8)
        assert rt.atexit_registered is True
        rt.close()
        assert rt.atexit_registered is False

    def test_non_windows_fallback_has_no_job_object_or_sampler(
            self, make_runtime):
        rt, env = make_runtime(platform="linux", runtime={"memory_ceiling_mb": 512})
        content = rt.chat("s", "u", 8)
        assert "rows" in content
        assert rt.job is None
        assert rt.sampler is None
        assert rt.samples == 0
        assert rt.peak_total_mb is None
        assert rt.peak_commit_mb is None
        assert rt.peak_working_set_mb is None
        child = rt.pid
        assert _pid_alive(child)
        rt.close()  # terminate()/atexit only
        assert _wait_until(lambda: not _pid_alive(child), timeout=10)
        assert rt.atexit_registered is False

    def test_parent_kill_takes_the_child_down_via_the_job_object(
            self, tmp_path, monkeypatch):
        env = _env(tmp_path, monkeypatch)
        child_pid_file = tmp_path / "child.pid"
        script = (
            "import sys, time\n"
            f"sys.path.insert(0, {str(REPO_ROOT)!r})\n"
            "import config\n"
            f"config.PROJECT_ROOT = {str(env.fake_root)!r}\n"
            "import model_runtime\n"
            f"cfg = model_runtime.load_local_model_config({str(env.cfg_path)!r})\n"
            "assert cfg is not None\n"
            "rt = model_runtime.ModelRuntime(cfg)\n"
            "rt.start()\n"
            f"open({str(child_pid_file)!r}, 'w').write(str(rt.pid))\n"
            "time.sleep(120)\n"
        )
        parent = subprocess.Popen(
            [sys.executable, "-c", script], cwd=str(REPO_ROOT),
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        try:
            assert _wait_until(
                lambda: child_pid_file.exists()
                and child_pid_file.read_text(encoding="utf-8").strip(),
                timeout=30), parent.stderr.read().decode("utf-8", "replace")
            child_pid = int(child_pid_file.read_text(encoding="utf-8").strip())
            assert _pid_alive(child_pid)
            # Kill the parent abruptly (no finally/atexit runs): the Job
            # Object's kill-on-close must take the child down.
            parent.kill()
            parent.wait(timeout=15)
            assert _wait_until(lambda: not _pid_alive(child_pid), timeout=15)
        finally:
            if parent.poll() is None:
                parent.kill()
            try:
                parent.wait(timeout=10)
            except Exception:
                pass
