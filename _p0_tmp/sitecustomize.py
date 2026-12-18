# Scratch helper for running pytest inside the DSH Windows workspace sandbox.
#
# Python 3.14 on Windows applies the mode passed to os.mkdir() as an explicit
# DACL.  pytest's tmp_path and tempfile.TemporaryDirectory both create their
# directories with mode 0o700, and the resulting DACL denies the sandboxed
# (AppContainer) test process access to its own temp directories.  This module
# is loaded through PYTHONPATH only for the test runs in this task; it drops
# the mode so temp directories inherit the normal workspace permissions.  It
# changes nothing about test logic or the repository under test.
import os as _os

_real_mkdir = _os.mkdir


def _sandbox_mkdir(path, mode=0o777, *, dir_fd=None):
    if dir_fd is None:
        return _real_mkdir(path)
    return _real_mkdir(path, dir_fd=dir_fd)


_os.mkdir = _sandbox_mkdir
