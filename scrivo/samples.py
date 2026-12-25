"""Private beta only: keep the user's own dictations to improve the model.

Off until switched on. Each take is one file, sealed with a key from this Mac's
Keychain. Nothing leaves the Mac until the user presses Send, and the readable
copy made for that exists only in memory.
"""
from __future__ import annotations

import base64
import ctypes
import io
import json
import os
import re
import struct
import subprocess
import time
import uuid
import wave
import zipfile
from pathlib import Path
from threading import RLock

import numpy as np

from scrivo import APP_NAME

FOLDER = Path(os.path.expanduser(f"~/Library/Application Support/{APP_NAME}/Samples"))
RATE = 16000
MAX_BYTES = 500 * 1024 ** 2   # about four and a half hours; then stop, never drop old ones
MAX_SECONDS = 180
_NEVER = {"com.apple.Passwords", "com.apple.keychainaccess", "com.1password.1password",
          "com.agilebits.onepassword7", "com.bitwarden.desktop", "org.keepassxc.keepassxc",
          "com.apple.systempreferences", "com.apple.SecurityAgent"}
_ID = re.compile(r"[0-9]{13}-[0-9a-f]{8}\Z")
_TAILSCALE = ("/Applications/Tailscale.app/Contents/MacOS/Tailscale",
              "/opt/homebrew/bin/tailscale", "/usr/local/bin/tailscale")


def secure_input() -> bool:
    """Whether any app is reading a password right now. Assume so if unknown."""
    try:
        carbon = ctypes.CDLL("/System/Library/Frameworks/Carbon.framework/Carbon")
        carbon.IsSecureEventInputEnabled.restype = ctypes.c_bool
        return bool(carbon.IsSecureEventInputEnabled())
    except Exception:
        return True


def allowed(prefs, app) -> bool:
    return bool(prefs.samples_enabled and not prefs.samples_paused and app
                and app not in _NEVER and app not in prefs.samples_excluded)


def _key(create):
    from scrivo.private_dictionary import _keychain_key
    return _keychain_key(create, item="dictation-samples")


class SampleStore:
    def __init__(self, folder=FOLDER, key_source=_key):
        self._folder, self._key_source = Path(folder), key_source
        self._box = None
        self._lock = RLock()

    def _cipher(self, create=False):
        if self._box is None:
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM
            self._box = AESGCM(base64.urlsafe_b64decode(self._key_source(create)))
        return self._box

    def _path(self, sample_id):
        if not _ID.match(sample_id):
            raise ValueError("Unknown sample")
        return self._folder / (sample_id + ".sample")

    def _files(self):
        return sorted(p for p in self._folder.glob("*.sample") if _ID.match(p.stem))

    def size(self):
        return sum(p.stat().st_size for p in self._files())

    def _seal(self, data, tag):
        nonce = os.urandom(12)
        return nonce + self._cipher(True).encrypt(nonce, data, tag)

    def _write(self, sample_id, meta, sealed_audio):
        head = self._seal(json.dumps(meta, ensure_ascii=False).encode(), b"m" + sample_id.encode())
        path = self._path(sample_id)
        temp = path.with_suffix(".tmp")
        fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(struct.pack(">I", len(head)) + head + sealed_audio)
        os.replace(temp, path)

    def add(self, audio, text, app, model=""):
        """Keep one 16 kHz float take. Returns its id, or None if it can't be kept."""
        audio = np.asarray(audio)
        if not text or not 0 < len(audio) <= MAX_SECONDS * RATE:
            return None
        pcm = (np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes()
        with self._lock:
            self._folder.mkdir(parents=True, exist_ok=True, mode=0o700)
            if self.size() + len(pcm) > MAX_BYTES:
                return None
            sample_id = f"{int(time.time() * 1000):013d}-{uuid.uuid4().hex[:8]}"
            meta = dict(text=text, heard=text, app=app, model=model, time=time.time(),
                        seconds=round(len(audio) / RATE, 2), checked=False, sent=False)
            self._write(sample_id, meta, self._seal(pcm, b"a" + sample_id.encode()))
            return sample_id

    def _open(self, sample_id, audio=False):
        with open(self._path(sample_id), "rb") as f:
            head = f.read(struct.unpack(">I", f.read(4))[0])
            body = f.read() if audio else b""
        meta = json.loads(self._cipher().decrypt(head[:12], head[12:], b"m" + sample_id.encode()))
        return meta, body

    def list(self):
        """Newest first. A file that can't be opened is skipped, never deleted."""
        out = []
        with self._lock:
            for path in reversed(self._files()):
                try:
                    out.append(dict(self._open(path.stem)[0], id=path.stem))
                except Exception:
                    continue
        return out

    def wav(self, sample_id) -> bytes:
        with self._lock:
            _, body = self._open(sample_id, audio=True)
            pcm = self._cipher().decrypt(body[:12], body[12:], b"a" + sample_id.encode())
        out = io.BytesIO()
        with wave.open(out, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(RATE)
            w.writeframes(pcm)
        return out.getvalue()

    def update(self, sample_id, **changes):
        with self._lock:
            meta, body = self._open(sample_id, audio=True)
            self._write(sample_id, {**meta, **changes}, body)

    def delete(self, sample_id):
        with self._lock:
            self._path(sample_id).unlink(missing_ok=True)

    def delete_all(self):
        with self._lock:
            for path in self._files():
                path.unlink(missing_ok=True)

    def bundle(self, samples) -> bytes:
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("samples.json", json.dumps(samples, ensure_ascii=False, indent=1))
            for s in samples:
                z.writestr(s["id"] + ".wav", self.wav(s["id"]))
        return out.getvalue()


# --- Sending, over the user's own Tailscale network ---

def _tailscale(*args, data=None, timeout=20):
    tool = next((p for p in _TAILSCALE if os.path.exists(p)), None)
    if tool is None:
        raise OSError("Tailscale is not installed")
    result = subprocess.run([tool, *args], input=data, capture_output=True, timeout=timeout,
                            env={**os.environ, "TAILSCALE_BE_CLI": "1"})
    if result.returncode:
        raise OSError("Tailscale could not finish")
    return result.stdout


def destinations():
    """(name, address) of the user's own Macs and PCs that are online now."""
    status = json.loads(_tailscale("status", "--json"))
    me = (status.get("Self") or {}).get("UserID")
    return sorted((p.get("HostName") or p["TailscaleIPs"][0], p["TailscaleIPs"][0])
                  for p in (status.get("Peer") or {}).values()
                  if p.get("Online") and p.get("UserID") == me and p.get("TailscaleIPs")
                  and p.get("OS") not in ("iOS", "android", "tvOS"))


def send(store, samples, address):
    """Send the takes, then mark them. Raises OSError and marks nothing on failure."""
    data = store.bundle(samples)
    name = time.strftime("Scrivo-samples-%Y%m%d-%H%M%S.zip")
    try:
        _tailscale("file", "cp", "--name", name, "-", address + ":", data=data, timeout=600)
    except subprocess.TimeoutExpired:
        raise OSError("Sending took too long") from None
    for s in samples:
        store.update(s["id"], sent=True)
    return name
