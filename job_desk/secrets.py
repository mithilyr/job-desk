"""Passwords and API keys go in the system's own store (Windows Credential Manager, macOS Keychain,
Secret Service on Linux). They are never written to the database, a file or a log."""

import keyring
import keyring.errors

SERVICE = "job-desk"
_session: dict[str, str] = {}  # used only when the computer has no credential store


def put(name: str, value: str) -> bool:
    """Returns False when it could only be kept until the app closes."""
    _session[name] = value
    try:
        keyring.set_password(SERVICE, name, value)
        return True
    except keyring.errors.KeyringError:
        return False


def get(name: str) -> str | None:
    if name in _session:
        return _session[name]
    try:
        return keyring.get_password(SERVICE, name)
    except keyring.errors.KeyringError:
        return None


def delete(name: str):
    _session.pop(name, None)
    try:
        keyring.delete_password(SERVICE, name)
    except keyring.errors.KeyringError:
        pass
