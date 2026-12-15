import pytest

from app.aes import decrypt_block, encrypt_block


# FIPS 197 (2001), C.1. Для сокращённого AES берём s_row XOR k_sch
# указанного раунда, так как последний раунд всегда пропускает MixColumns.
@pytest.mark.parametrize(
    ("rounds", "expected"),
    [
        (1, "b5f99471dbcf93fe17d6cfa06c61a619"),
        (2, "112cd562f390ce6a66520f457751389f"),
        (3, "8d2656262eb632cc3b3ec75fc430b16c"),
        (4, "6a9a894caa06dd37f05a3061a6fe9f3a"),
        (5, "0a993eb8502aa4cdcfdfa67a69b64f89"),
        (6, "b6e3b9ede3d146f398a2c823ede4c224"),
        (7, "a0a162568be9688d0f93276311bc956a"),
        (8, "795fa5f512e0dacf6dbeea9358a87e47"),
        (9, "0040a2709b25cddd862819921f3de761"),
        (10, "69c4e0d86a7b0430d8cdb78070b4c55a"),
    ],
)
def test_fips_197(rounds, expected):
    block = bytes.fromhex("00112233445566778899aabbccddeeff")
    key = bytes(range(16))
    ciphertext = bytes.fromhex(expected)
    assert encrypt_block(block, key, rounds) == ciphertext
    assert decrypt_block(ciphertext, key, rounds) == block


def test_nist_sp_800_38a_f1():
    key = bytes.fromhex("2b7e151628aed2a6abf7158809cf4f3c")
    block = bytes.fromhex("6bc1bee22e409f96e93d7e117393172a")
    ciphertext = bytes.fromhex("3ad77bb40d7a3660a89ecaf32466ef97")
    assert encrypt_block(block, key, 10) == ciphertext
    assert decrypt_block(ciphertext, key, 10) == block


@pytest.mark.parametrize("operation", [encrypt_block, decrypt_block])
@pytest.mark.parametrize(
    ("block_size", "key_size", "rounds"),
    [(15, 16, 4), (17, 16, 4), (16, 15, 4), (16, 17, 4), (16, 16, 0), (16, 16, 11)],
)
def test_invalid_arguments(operation, block_size, key_size, rounds):
    with pytest.raises(ValueError):
        operation(bytes(block_size), bytes(key_size), rounds)
