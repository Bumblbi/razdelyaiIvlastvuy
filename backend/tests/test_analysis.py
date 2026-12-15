import base64
import itertools

import pytest
from pydantic import ValidationError

from app.aes import encrypt_block
from app.analysis import AnalysisInput, examples, group_ranges, solve


@pytest.mark.parametrize("bits", [8, 12, 16, 128])
@pytest.mark.parametrize("groups", [2, 4, 8])
def test_partitions_and_costs(bits, groups):
    ranges = group_ranges(bits, groups)
    total = 2**bits
    assert len(ranges) == groups
    assert ranges[0][0] == 0 and ranges[-1][1] == total
    assert all(end - start == total // groups for start, end in ranges)
    assert all(a[1] == b[0] for a, b in itertools.pairwise(ranges))
    fields = {}
    if bits != 128:
        fields = {
            "mode": "practical",
            "unknown_bits": bits,
            "key_template": "0" * 32,
            "plaintext": "A" * 32,
            "ciphertext": "B" * 32,
        }
    data = AnalysisInput(groups=groups, rounds=9, **fields)
    solution = solve(data, "completed" if bits == 128 else "pending")
    assert solution.complexity.model_dump() == {
        "total_keys": str(total),
        "keys_per_group": str(total // groups),
        "full_complexity": str(9 * total),
        "group_complexity": str(9 * total // groups),
        "ideal_speedup": groups,
        "actual_speedup": None,
    }
    assert [s.number for s in solution.steps] == list(range(1, 9))
    for group, (start, end) in zip(solution.progress.groups, ranges, strict=True):
        assert group.start == str(start) and group.end_exclusive == str(end)


def test_theory_is_not_a_search():
    data = AnalysisInput()
    assert (data.mode, data.groups, data.rounds, data.encoding) == ("theoretical", 4, 4, "HEX")
    solution = solve(data, "completed")
    assert solution.result.model_dump() == {
        "executed": False,
        "checked_keys": None,
        "execution_time_ms": None,
        "candidates": [],
    }
    assert solution.progress.percent is None
    assert all(group.status is None for group in solution.progress.groups)
    assert solve(AnalysisInput(ciphertext="ab" * 16), "completed").complexity == solution.complexity


@pytest.mark.parametrize(
    "field,value",
    [
        ("rounds", 0),
        ("rounds", 10),
        ("rounds", True),
        ("groups", 3),
        ("groups", 4.0),
        ("algorithm", "AES-256"),
        ("encoding", "ASCII"),
        ("mode", "other"),
        ("unknown_bits", 12),
        ("plaintext", "A" * 32),
        ("key_template", "B" * 32),
        ("ciphertext", "G" * 32),
        ("ciphertext", "AB" * 15),
        ("ciphertext", "AB" * 17),
    ],
)
def test_bad_theory_field(field, value):
    with pytest.raises(ValidationError) as error:
        AnalysisInput(**{field: value})
    assert error.value.errors()[0]["loc"] == (field,)


def test_practical_required_fields():
    with pytest.raises(ValidationError) as error:
        AnalysisInput(mode="practical")
    assert {e["loc"] for e in error.value.errors()} == {
        ("key_template",),
        ("plaintext",),
        ("ciphertext",),
    }


@pytest.mark.parametrize(
    "bits,template",
    [
        (7, "0" * 32),
        (20, "0" * 32),
        (12, "0" * 30 + "??"),
        (8, "?" * 32),
        (16, "a" * 31 + "1"),
        (8, "0" * 31),
        (8, "z" + "0" * 31),
    ],
)
def test_bad_practical_template(bits, template):
    with pytest.raises(ValidationError):
        AnalysisInput(
            mode="practical",
            unknown_bits=bits,
            key_template=template,
            plaintext="00" * 16,
            ciphertext="00" * 16,
        )


def test_base64_and_template_normalization():
    raw = bytes(range(16))
    encoded = base64.b64encode(raw).decode()
    data = AnalysisInput(
        mode="practical",
        encoding="Base64",
        key_template="a" * 30 + "??",
        plaintext=encoded,
        ciphertext=encoded,
    )
    assert data.decode_block(data.plaintext) == raw
    assert data.key_template == "A" * 30 + "00"
    assert data.unknown_bits == 8
    assert AnalysisInput.model_validate_json(data.model_dump_json()) == data
    for bad in [encoded[:-2], encoded + " ", "!" * 24, "A" * 24, "A" * 20]:
        with pytest.raises(ValidationError):
            AnalysisInput(encoding="Base64", ciphertext=bad)


def test_example_and_observed_metrics():
    theory, practical = examples()
    assert theory == AnalysisInput()
    key = bytes(range(16))
    assert practical.key_template == key[:-1].hex().upper() + "00"
    block = practical.decode_block(practical.plaintext)
    assert encrypt_block(block, key, practical.rounds) == practical.decode_block(
        practical.ciphertext
    )
    matches = [key.hex().upper(), practical.key_template[:-2] + "FF"]
    solution = solve(practical, "completed", [64] * 4, matches, 5.2)
    assert solution.result.executed
    assert solution.result.execution_time_ms == 5.2
    assert solution.complexity.actual_speedup is None
    assert solution.progress.percent == 100
    assert solution.result.checked_keys == 256
    assert [g.matched for g in solution.progress.groups] == [True, False, False, True]
    assert all(key in solution.steps[5].result for key in matches)


@pytest.mark.parametrize("status", ["running", "cancelled", "timeout", "failed"])
def test_partial_is_not_no_match(status):
    practical = examples()[1]
    solution = solve(practical, status, [64, 32, 0, 0])
    assert solution.progress.checked_keys == 96
    assert solution.progress.percent == 37.5
    assert solution.progress.groups[0].status == "completed"
    assert solution.progress.groups[1].status == status
    message = "Ключ не найден в заданном пространстве поиска"
    assert message not in solution.steps[5].result
    assert solve(practical, "completed", [64] * 4).steps[5].result == message
