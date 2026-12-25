"""Authenticated storage for approved vocabulary, replacements and snippets.

Only ciphertext goes to user defaults and their JSON backup. No external service,
password on the command line or plaintext fallback. A different installation
cannot silently replace a locked key or overwrite an unreadable dictionary.
"""
from __future__ import annotations

import json
from threading import RLock

from scrivo import APP_BUNDLE_IDENTIFIER, APP_NAME


def _keychain_key(create: bool, *, domain=APP_BUNDLE_IDENTIFIER, item="personal-dictionary"):
    # Loading Security and cryptography is unnecessary for a stock installation.
    import Security as sec
    from Foundation import NSData
    from cryptography.fernet import Fernet

    query = {
        sec.kSecClass: sec.kSecClassGenericPassword,
        sec.kSecAttrService: domain + "." + item,
        sec.kSecAttrAccount: "storage-v1",
    }
    status, data = sec.SecItemCopyMatching({
        **query,
        sec.kSecReturnData: True,
        sec.kSecMatchLimit: sec.kSecMatchLimitOne,
        sec.kSecUseAuthenticationUI: sec.kSecUseAuthenticationUIFail,
    }, None)
    if status == sec.errSecSuccess and data is not None:
        return bytes(data)
    if status == sec.errSecItemNotFound and create:
        key = Fernet.generate_key()
        result = sec.SecItemAdd({
            **query,
            sec.kSecAttrLabel: APP_NAME,
            sec.kSecValueData: NSData.dataWithBytes_length_(key, len(key)),
        }, None)
        status = result[0] if isinstance(result, tuple) else result
        if status == sec.errSecSuccess:
            return key
        if status == sec.errSecDuplicateItem:
            return _keychain_key(False, domain=domain, item=item)
    raise OSError("The personal dictionary is unavailable")


class PrivateDictionary:
    """One in-memory cache per Preferences object. Edits replace the snapshot."""
    def __init__(self, key_source=None):
        self._key_source = key_source or _keychain_key
        self._cipher = None
        self._entries = []
        self._stored = ""
        self.lock = RLock()

    def _fernet(self, create):
        if self._cipher is None:
            from cryptography.fernet import Fernet
            self._cipher = Fernet(self._key_source(create))
        return self._cipher

    def read(self, token):
        with self.lock:
            if self._stored != token:
                try:
                    records = json.loads(self._fernet(False).decrypt(token.encode("ascii"))) if token else []
                    if not isinstance(records, list) or not all(isinstance(e, dict) for e in records):
                        raise ValueError
                except Exception:
                    raise OSError("Cannot open the personal dictionary") from None
                self._entries = records
                self._stored = token
            return [dict(e, apps=dict(e.get("apps", {}))) for e in self._entries]

    def encrypt(self, value, *, create):
        with self.lock:
            try:
                payload = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
                return self._fernet(create).encrypt(payload.encode("utf-8")).decode("ascii")
            except Exception:
                raise OSError("Cannot save") from None

    def decrypt(self, token):
        with self.lock:
            try:
                return json.loads(self._fernet(False).decrypt(token.encode("ascii"))) if token else None
            except Exception:
                return None

    def encode(self, records, previous):
        with self.lock:
            if previous:
                self.read(previous)  # A failed read must never turn into a destructive reset.
            try:
                payload = json.dumps(records, ensure_ascii=False, allow_nan=False,
                                     separators=(",", ":")).encode("utf-8")
                return self._fernet(not previous).encrypt(payload).decode("ascii")
            except Exception:
                raise OSError("Cannot save the personal dictionary") from None
