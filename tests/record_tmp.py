# ruff: noqa
# fmt: off
"""Temporary, never part of a pull request: re-record the cassettes for the new block requests.

New sequence requests are answered from tests/new_blocks.json (real answers of a SeqRepo REST service).
What isn't in there yet is put together from the bases in the old cassettes, and listed at the end.
"""
import base64, http.server, io, json, re, sys, tarfile, threading
from pathlib import Path
from urllib.parse import unquote

import pytest
from vcr.cassette import Cassette
from vcr.serializers import yamlserializer

HERE = Path(__file__).parent
FILE = HERE / "new_blocks.json"
BLOCKS = json.loads(FILE.read_text()) if FILE.exists() else {}
KNOWN, USED, MISSING, META = {}, {}, {}, {}
SPAN = re.compile(r"/sequence/([^?]+)\?start=(\d+)&end=(\d+)$")

for f in sorted(HERE.rglob("cassettes/*.yaml")):
    for i in yamlserializer.deserialize(f.read_text()).get("interactions", []):
        m = SPAN.search(unquote(i["request"]["uri"]))
        if "/metadata/" in i["request"]["uri"]:
            path, body = unquote(i["request"]["uri"]).split("localhost:5000")[-1], i["response"]["body"]["string"]
            assert META.setdefault(path, body) == body, path      # the same answer in every cassette
        if m:
            KNOWN.setdefault(m[1], {}).update(zip(range(int(m[2]), int(m[3])), i["response"]["body"]["string"]))


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        path = unquote(self.path); m = SPAN.search(path); status = 200
        if path in META: body = META[path]
        elif not m:
            MISSING[path] = "NOT A SEQUENCE"; status, body = 404, "unknown"
        else:
            key = f"{m[1]}?start={m[2]}&end={m[3]}"
            if key in BLOCKS: body = BLOCKS[key]
            else: MISSING[key] = ""; body = "".join(KNOWN.get(m[1], {}).get(i, "?") for i in range(int(m[2]), int(m[3])))
        self.send_response(status); self.send_header("Content-Type", "text/plain; charset=utf-8"); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body.encode())
    def log_message(self, *a): pass


def note(self, request): USED.setdefault(str(self._path), dict()).setdefault(request.uri, None)

_play = Cassette.play_response
def play_response(self, request): r = _play(self, request); note(self, request); return r
Cassette.play_response = play_response
_name = "_append_filtered_request" if hasattr(Cassette, "_append_filtered_request") else "append"
_app = getattr(Cassette, _name)
def append(self, request, response):
    if self.rewound: note(self, request)      # not while the file is being loaded
    return _app(self, request, response)
setattr(Cassette, _name, append)


def pytest_sessionstart(session):
    if sys.version_info[:2] != (3, 12): pytest.exit("only Python 3.12 records", 0)
    session.config.option.vcr_record = "new_episodes"
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 5000), Handler); threading.Thread(target=server.serve_forever, daemon=True).start()


@pytest.fixture(autouse=True)
def empty_caches():
    """Every cassette holds all that its test needs, also when the test runs alone"""
    from ga4gh.vrs import dataproxy as d
    d._SeqRepoDataProxyBase.get_metadata.cache_clear(); d._SeqRepoDataProxyBase.get_sequence.cache_clear(); d._DataProxy.translate_sequence_identifier.cache_clear()


def pytest_terminal_summary(terminalreporter):
    w = terminalreporter.write_line; buf = io.BytesIO(); changed = 0
    for k, v in MISSING.items(): w(f"MISSING {k} {v}")
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for path, uris in sorted(USED.items()):
            p = Path(path); d = yamlserializer.deserialize(p.read_text()); by = {}
            for i in d["interactions"]: by.setdefault(i["request"]["uri"], i)
            new = {**d, "interactions": [by[u] for u in uris]}
            p.write_text(yamlserializer.serialize(new)); tar.add(p, arcname=str(p.relative_to(HERE.parent))); changed += 1
            w(f"CASSETTE {p.name}: {len(d['interactions'])} in the file, {len(uris)} used")
    data = base64.b64encode(buf.getvalue()).decode()
    for n in range(0, len(data), 900): w(f"DATA {n // 900:05d} {data[n:n + 900]}")
    w(f"END {changed} cassettes, {len(data)} characters, {len(MISSING)} missing")
