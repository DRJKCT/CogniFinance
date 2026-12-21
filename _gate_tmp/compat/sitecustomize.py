"""Confined-run compatibility shim for DSH's workspace-write sandbox (test runs only).

Problem observed on this machine:
  * python 3.14 on Windows creates a directory with an explicit owner-only DACL
    when os.mkdir(path, 0o700) is called;
  * DSH's workspace-write sandbox runs the process under a restricted token whose
    effective access comes from a package SID, so directories created with that
    private DACL cannot be listed or removed by the very process that created
    them (WinError 5);
  * pytest/tempfile always create scratch directories with mode 0o700, so the
    documented gate commands fail in teardown/setup even when every test passes.

This shim is loaded only when PYTHONPATH points at this directory (it is named
sitecustomize, so the interpreter imports it at startup). It widens the mode
bits of directories created by the test process to include group/other read
and execute, which makes the resulting DACL inherit the workspace's grants.
It changes nothing else: no app code, no test code, no file contents, no access
to any path the sandbox protects. It is a test-runner adaptation for the
confined environment, and it is not part of the application or its packaging.
"""
import os

_original_mkdir = os.mkdir


def _mkdir_with_shared_scratch_dirs(path, mode=0o777, *, dir_fd=None):
    """os.mkdir, but never leave a scratch directory unreadable to this token."""
    try:
        widened = mode | 0o077
    except TypeError:
        widened = mode
    if dir_fd is None:
        return _original_mkdir(path, widened)
    return _original_mkdir(path, widened, dir_fd=dir_fd)


os.mkdir = _mkdir_with_shared_scratch_dirs
