# ruff: noqa
# fmt: off
"""Temporary, never part of a pull request: empty the caches before every test, as if each test ran alone."""
import pytest


@pytest.fixture(autouse=True)
def empty_caches():
    from ga4gh.vrs import dataproxy as d
    d._SeqRepoDataProxyBase.get_metadata.cache_clear(); d._SeqRepoDataProxyBase.get_sequence.cache_clear(); d._DataProxy.translate_sequence_identifier.cache_clear()
