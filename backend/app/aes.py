"""Учебный AES-128 для одного блока. Не использовать для защиты данных."""

from operator import itemgetter
from struct import Struct

# FIPS 197, таблица SubBytes. В состоянии каждый столбец занимает четыре байта.
_SBOX = bytes.fromhex(
    "637c777bf26b6fc53001672bfed7ab76"
    "ca82c97dfa5947f0add4a2af9ca472c0"
    "b7fd9326363ff7cc34a5e5f171d83115"
    "04c723c31896059a071280e2eb27b275"
    "09832c1a1b6e5aa0523bd6b329e32f84"
    "53d100ed20fcb15b6acbbe394a4c58cf"
    "d0efaafb434d338545f9027f503c9fa8"
    "51a3408f929d38f5bcb6da2110fff3d2"
    "cd0c13ec5f974417c4a77e3d645d1973"
    "60814fdc222a908846eeb814de5e0bdb"
    "e0323a0a4906245cc2d3ac629195e479"
    "e7c8376d8dd54ea96c56f4ea657aae08"
    "ba78252e1ca6b4c6e8dd741f4bbd8b8a"
    "703eb5664803f60e613557b986c11d9e"
    "e1f8981169d98e949b1e87e9ce5528df"
    "8ca1890dbfe6426841992d0fb054bb16"
)
_INV_SBOX = bytes(_SBOX.index(i) for i in range(256))
_SHIFT_ROWS = itemgetter(0, 5, 10, 15, 4, 9, 14, 3, 8, 13, 2, 7, 12, 1, 6, 11)
_INV_SHIFT_ROWS = itemgetter(0, 13, 10, 7, 4, 1, 14, 11, 8, 5, 2, 15, 12, 9, 6, 3)
_XTIME = bytes((x << 1) ^ (0x11B if x >= 128 else 0) for x in range(256))
_WORDS = Struct(">4I")


def _expand_key(key: bytes, rounds: int) -> list[bytes]:
    if len(key) != 16:
        raise ValueError("Ключ AES-128 должен содержать 16 байт.")
    if type(rounds) is not int or not 1 <= rounds <= 10:
        raise ValueError("Число раундов должно быть целым от 1 до 10.")
    keys = [key]
    a, b, c, d = _WORDS.unpack(key)
    rcon = 1
    for _ in range(rounds):
        last = d.to_bytes(4, "big")
        rotated = last[1:] + last[:1]
        a ^= int.from_bytes(rotated.translate(_SBOX), "big") ^ (rcon << 24)
        b ^= a
        c ^= b
        d ^= c
        keys.append(_WORDS.pack(a, b, c, d))
        rcon = _XTIME[rcon]
    return keys


def _add_round_key(state: bytes, key: bytes) -> bytes:
    return (int.from_bytes(state, "big") ^ int.from_bytes(key, "big")).to_bytes(16, "big")


def _mix_columns(state: bytes, *, inverse: bool = False) -> bytes:
    out = bytearray(16)
    for i in range(0, 16, 4):
        a, b, c, d = state[i : i + 4]
        if inverse:
            # M⁻¹ = M · M². В M² смешиваются только противоположные строки.
            u = _XTIME[_XTIME[a ^ c]]
            v = _XTIME[_XTIME[b ^ d]]
            a, b, c, d = a ^ u, b ^ v, c ^ u, d ^ v
        total = a ^ b ^ c ^ d
        out[i] = a ^ total ^ _XTIME[a ^ b]
        out[i + 1] = b ^ total ^ _XTIME[b ^ c]
        out[i + 2] = c ^ total ^ _XTIME[c ^ d]
        out[i + 3] = d ^ total ^ _XTIME[d ^ a]
    return bytes(out)


def encrypt_block(block: bytes, key: bytes, rounds: int) -> bytes:
    if len(block) != 16:
        raise ValueError("Блок AES должен содержать 16 байт.")
    keys = _expand_key(key, rounds)
    state = _add_round_key(block, keys[0])
    for i in range(1, rounds + 1):
        state = bytes(_SHIFT_ROWS(state.translate(_SBOX)))
        if i != rounds:
            state = _mix_columns(state)
        state = _add_round_key(state, keys[i])
    return state


def decrypt_block(block: bytes, key: bytes, rounds: int) -> bytes:
    if len(block) != 16:
        raise ValueError("Блок AES должен содержать 16 байт.")
    keys = _expand_key(key, rounds)
    state = block
    for i in range(rounds, 0, -1):
        state = _add_round_key(state, keys[i])
        if i != rounds:
            state = _mix_columns(state, inverse=True)
        state = bytes(_INV_SHIFT_ROWS(state)).translate(_INV_SBOX)
    return _add_round_key(state, keys[0])
