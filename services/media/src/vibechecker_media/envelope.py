from __future__ import annotations

import base64
import os
from typing import Literal, TypedDict

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

Purpose = Literal["transcript", "transcription-request", "study-render"]


class Envelope(TypedDict):
    v: Literal[1]
    wrapped: str
    ciphertext: str


def _cipher(key: bytes) -> AESGCM:
    if len(key) != 32:
        raise ValueError("invalid media key")
    return AESGCM(key)


def _seal(data: bytes, key: bytes, context: bytes) -> str:
    # The web envelope packs nonce, tag and ciphertext in that order.
    nonce = os.urandom(12)
    packed = _cipher(key).encrypt(nonce, data, context)
    return base64.b64encode(nonce + packed[-16:] + packed[:-16]).decode("ascii")


def _open(encoded: str, key: bytes, context: bytes) -> bytes:
    packed = base64.b64decode(encoded, validate=True)
    if len(packed) < 28:
        raise ValueError("invalid media envelope")
    return _cipher(key).decrypt(packed[:12], packed[28:] + packed[12:28], context)


def seal_media(data: bytes, key: bytes, owner: str, job: str, purpose: Purpose) -> Envelope:
    secret = os.urandom(32)
    context = f"{purpose}/{owner}/{job}".encode()
    return {
        "v": 1,
        "wrapped": _seal(secret, key, b"key/" + context),
        "ciphertext": _seal(data, secret, context),
    }


def open_media(envelope: Envelope, key: bytes, owner: str, job: str, purpose: Purpose) -> bytes:
    try:
        if envelope["v"] != 1:
            raise ValueError
        context = f"{purpose}/{owner}/{job}".encode()
        secret = _open(envelope["wrapped"], key, b"key/" + context)
        return _open(envelope["ciphertext"], secret, context)
    except (InvalidTag, KeyError, TypeError, ValueError):
        raise ValueError("invalid media envelope") from None
