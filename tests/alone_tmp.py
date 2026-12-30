# ruff: noqa
# fmt: off
"""Temporary, never part of a pull request: empty the caches before every test, as if each test ran alone."""
import pytest


@pytest.fixture(autouse=True)
def empty_caches():
    from ga4gh.vrs import dataproxy as d
    d._SeqRepoDataProxyBase.get_metadata.cache_clear(); d._SeqRepoDataProxyBase.get_sequence.cache_clear(); d._DataProxy.translate_sequence_identifier.cache_clear()


def pytest_terminal_summary(terminalreporter):
    import sys, traceback, timing_tmp
    if sys.version_info[:2] != (3, 12): return
    try: timing_tmp.report(terminalreporter.write_line)
    except Exception: terminalreporter.write_line("TIMING FAILED " + traceback.format_exc())
