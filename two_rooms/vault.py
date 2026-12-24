"""The records file: unreadable on disk, opened in memory with the owner's passphrase."""

import json
import os
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

MAGIC = b"TWOROOMS1"  # file format marker
SALT, NONCE = 16, 12
SHORTEST_PASSPHRASE = 12


class VaultError(ValueError):
    """Wrong passphrase or damaged file."""


def _key(passphrase: str, salt: bytes) -> bytes:
    return Scrypt(salt=salt, length=32, n=2**15, r=8, p=1).derive(passphrase.encode())


def seal(records: list[dict[str, str]], passphrase: str, path: Path) -> None:
    if len(passphrase) < SHORTEST_PASSPHRASE:
        raise VaultError(f"use a passphrase of at least {SHORTEST_PASSPHRASE} characters")
    salt, nonce = os.urandom(SALT), os.urandom(NONCE)
    body = AESGCM(_key(passphrase, salt)).encrypt(nonce, json.dumps(records).encode(), MAGIC)
    fresh = path.with_suffix(".new")
    fresh.write_bytes(MAGIC + salt + nonce + body)
    fresh.replace(path)


def unseal(passphrase: str, path: Path) -> list[dict[str, str]]:
    raw = path.read_bytes()
    if not raw.startswith(MAGIC):
        raise VaultError("this is not a records file")
    raw = raw[len(MAGIC):]
    salt, nonce, body = raw[:SALT], raw[SALT:SALT + NONCE], raw[SALT + NONCE:]
    try:
        records: list[dict[str, str]] = json.loads(AESGCM(_key(passphrase, salt)).decrypt(nonce, body, MAGIC))
    except InvalidTag as error:
        raise VaultError("wrong passphrase, or the file was changed") from error
    return records
