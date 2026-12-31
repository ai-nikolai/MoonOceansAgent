"""Secret storage for connector values.

Connector values are kept out of ``config.json`` where an OS store is
available:

* macOS - the login Keychain, through ``/usr/bin/security``. Writes go through
  ``security -i`` on stdin so the value never appears in ``argv`` (and so never
  in ``ps``); reads come back on stdout.
* Linux - ``secret-tool`` (libsecret) when it is installed.
* Otherwise - no store: the value stays in the 0600 config file, exactly as
  before, and :func:`backend` says so.

Everything here is best effort and never raises: a missing store degrades to
the file-backed behaviour rather than breaking the connectors feature.
"""
from __future__ import annotations

import shutil
import subprocess

SERVICE = "io.github.ai-nikolai.moonoceans.connector"


def _security():
    return shutil.which("security")


def _secret_tool():
    return shutil.which("secret-tool")


def backend():
    """'keychain', 'secret-tool' or 'file' (the last is the old behaviour)."""
    if _security():
        return "keychain"
    if _secret_tool():
        return "secret-tool"
    return "file"


def store(account, value):
    """Store ``value`` under ``account``; True when an OS store took it."""
    account, value = str(account or ""), str(value or "")
    if not account or not value:
        return False
    if _security():
        # ``security -i`` reads commands from stdin, so the value is not in argv.
        line = (f"add-generic-password -U -a {account} -s {SERVICE} "
                f"-w {_quote(value)}\n")
        try:
            done = subprocess.run([_security(), "-i"], input=line,
                                  capture_output=True, text=True, timeout=15)
            return done.returncode == 0
        except (OSError, subprocess.SubprocessError):
            return False
    if _secret_tool():
        try:
            done = subprocess.run(
                [_secret_tool(), "store", "--label", f"MoonOceans {account}",
                 "service", SERVICE, "account", account],
                input=value, capture_output=True, text=True, timeout=15)
            return done.returncode == 0
        except (OSError, subprocess.SubprocessError):
            return False
    return False


def load(account):
    """The stored value for ``account``, or '' when there is none."""
    account = str(account or "")
    if not account:
        return ""
    if _security():
        try:
            done = subprocess.run(
                [_security(), "find-generic-password", "-a", account,
                 "-s", SERVICE, "-w"],
                capture_output=True, text=True, timeout=15)
            if done.returncode == 0:
                return done.stdout.strip()
        except (OSError, subprocess.SubprocessError):
            pass
    if _secret_tool():
        try:
            done = subprocess.run(
                [_secret_tool(), "lookup", "service", SERVICE,
                 "account", account],
                capture_output=True, text=True, timeout=15)
            if done.returncode == 0:
                return done.stdout.strip()
        except (OSError, subprocess.SubprocessError):
            pass
    return ""


def delete(account):
    """Remove the stored value for ``account`` (no error when absent)."""
    account = str(account or "")
    if not account:
        return
    if _security():
        try:
            subprocess.run([_security(), "delete-generic-password", "-a", account,
                            "-s", SERVICE], capture_output=True, timeout=15)
        except (OSError, subprocess.SubprocessError):
            pass
    if _secret_tool():
        try:
            subprocess.run([_secret_tool(), "clear", "service", SERVICE,
                            "account", account], capture_output=True, timeout=15)
        except (OSError, subprocess.SubprocessError):
            pass


def _quote(value):
    """Shell-quote a value for the ``security -i`` command line."""
    return "'" + value.replace("'", "'\\''") + "'"
