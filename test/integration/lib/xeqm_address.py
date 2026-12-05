"""Split an XEQM (CryptoNote) address into its public keys.

An address is Monero-style base58 of: varint network prefix | public spend key (32 bytes) |
public view key (32 bytes) | 4-byte checksum. Base58 is applied per 8-byte block (11 chars);
the last, shorter block uses the size table below. Public keys are not secret.
"""

_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
_BLOCK_SIZES = [0, 2, 3, 5, 6, 7, 9, 10, 11]   # encoded chars for 0..8 bytes


def _decode_block(chunk: str) -> bytes:
    n = 0
    for ch in chunk:
        n = n * 58 + _ALPHABET.index(ch)
    size = _BLOCK_SIZES.index(len(chunk))
    return n.to_bytes(size, "big")


def b58decode(s: str) -> bytes:
    full, rest = divmod(len(s), 11)
    out = b"".join(_decode_block(s[i * 11:(i + 1) * 11]) for i in range(full))
    if rest:
        out += _decode_block(s[full * 11:])
    return out


def public_keys(address: str):
    """(prefix, public spend key hex, public view key hex) of an XEQM address."""
    raw = b58decode(address.strip())
    prefix, shift, i = 0, 0, 0
    while True:                      # varint network prefix
        b = raw[i]; i += 1
        prefix |= (b & 0x7F) << shift
        shift += 7
        if not b & 0x80:
            break
    if len(raw) - i != 68:
        raise ValueError(f"unexpected address length ({len(raw)} bytes)")
    return prefix, raw[i:i + 32].hex(), raw[i + 32:i + 64].hex()
