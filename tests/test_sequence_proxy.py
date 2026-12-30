import pytest

from ga4gh.vrs import models, normalize
from ga4gh.vrs.dataproxy import SequenceProxy, _DataProxy

REFGET_ACCESSION = "SQ." + "A" * 32
ALIAS = f"ga4gh:{REFGET_ACCESSION}"


class _InMemoryDataProxy(_DataProxy):
    """Data proxy for a single sequence, noting what is read from it"""

    def __init__(self, sequence: str) -> None:
        self.sequence = sequence
        self.reads: list[tuple[int | None, int | None]] = []

    def get_sequence(
        self, identifier: str, start: int | None = None, end: int | None = None
    ) -> str:
        assert identifier == ALIAS
        self.reads.append((start, end))
        return self.sequence[start:end]

    def get_metadata(self, identifier: str) -> dict:
        assert identifier == ALIAS
        return {"length": len(self.sequence), "aliases": [identifier]}


@pytest.fixture
def dp() -> _InMemoryDataProxy:
    return _InMemoryDataProxy("ACGTTGCA" * 500)


def test_residues_are_read_in_blocks(dp: _InMemoryDataProxy) -> None:
    ref_seq = SequenceProxy(dp, ALIAS)

    # Walk to the left end and then to the right end, as normalization can
    left = [ref_seq[i] for i in range(1499, -1, -1)]
    right = [ref_seq[i] for i in range(1500, 4000)]

    assert "".join(left[::-1] + right) == dp.sequence
    assert dp.reads == [
        (1024, 2048),
        (0, 1024),
        (1024, 2048),
        (2048, 3072),
        (3072, 4000),
    ]


@pytest.mark.parametrize(
    ("key", "expected", "read"),
    [
        # Within the last block
        (1024, "A", None),
        (2047, "A", None),
        (slice(1024, 2048), "ACGTTGCA" * 128, None),
        (slice(1500, 1500), "", None),
        # Anything else is read as it is
        (slice(1023, 1025), "AA", (1023, 1025)),
        (slice(2046, 2050), "CAAC", (2046, 2050)),
        (slice(None, 3), "ACG", (None, 3)),
        (slice(3998, None), "CA", (3998, None)),
        (slice(2000, 1500), "", (2000, 1500)),
        (4000, "", (4000, 4001)),
        (-1, "", (-1, 0)),
    ],
)
def test_keys_after_reading_a_block(
    dp: _InMemoryDataProxy,
    key: int | slice,
    expected: str,
    read: tuple[int | None, int | None] | None,
) -> None:
    ref_seq = SequenceProxy(dp, ALIAS)
    assert ref_seq[1200] == "A"
    dp.reads.clear()

    assert ref_seq[key] == expected
    assert dp.reads == ([read] if read else [])


def test_slice_past_the_end_of_the_sequence(dp: _InMemoryDataProxy) -> None:
    ref_seq = SequenceProxy(dp, ALIAS)
    assert ref_seq[3999] == "A"
    assert ref_seq[3998:4010] == "CA"
    assert dp.reads == [(3072, 4000), (3998, 4010)]


def test_slice_with_step(dp: _InMemoryDataProxy) -> None:
    ref_seq = SequenceProxy(dp, ALIAS)
    assert ref_seq[1200] == "A"
    with pytest.raises(ValueError, match="Only contiguous sequence slices"):
        ref_seq[1200:1210:2]


def test_normalize_in_long_repeat() -> None:
    """A deleted unit can be shifted along all 1,000 units of the repeat"""
    dp = _InMemoryDataProxy("T" + "CAG" * 1000 + "T")
    allele = models.Allele(
        location=models.SequenceLocation(
            sequenceReference=models.SequenceReference(
                refgetAccession=REFGET_ACCESSION
            ),
            start=1501,
            end=1504,
        ),
        state=models.LiteralSequenceExpression(sequence=""),
    )

    normalized = normalize(allele, dp)

    assert (normalized.location.start, normalized.location.end) == (1, 3001)
    assert (normalized.state.length, normalized.state.repeatSubunitLength) == (2997, 3)
    assert len(dp.reads) < 20
