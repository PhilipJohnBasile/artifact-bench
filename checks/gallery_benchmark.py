from http.client import HTTPConnection
from pathlib import Path
from statistics import median, quantiles
from tempfile import TemporaryDirectory
from threading import Thread
from time import perf_counter_ns
from artifact_bench.store import Shelf
from artifact_bench.web import BenchServer

def get_page(port):
    with_ = HTTPConnection("127.0.0.1", port, timeout=15)
    try:
        with_.request("GET", "/")
        response = with_.getresponse()
        body = response.read()
        assert response.status == 200
        return body
    finally:
        with_.close()

def times(fn,n):
    fn()
    values = []
    for _ in range(n):
        start = perf_counter_ns()
        fn()
        values.append((perf_counter_ns()-start)/1e6)
    return median(values), quantiles(values,n=100,method="inclusive")[94]

def scenario(n, notes):
    with TemporaryDirectory() as d:
        shelf = Shelf(Path(d)/"tests.sqlite3")
        with shelf.db() as db:
            keys = [f"artifact-{i}" for i in range(n)]
            db.executemany("INSERT INTO artifacts VALUES (?, ?, 1, '2026-12-19')", [(k,k) for k in keys])
            db.executemany("INSERT INTO versions VALUES (?, 1, 'html', ?, '2026-12-19')",
                           [(k,"<p>Demo artifact</p>") for k in keys])
            db.executemany("INSERT INTO notes (slug, version, anchor, body, created, resolved) VALUES (?,1,'chart','review note','2026-12-19',?)",
                           [(k, j%2) for k in keys for j in range(notes)])
        with BenchServer(0,shelf) as web:
            t=Thread(target=web.serve_forever,daemon=True);t.start()
            try:
                reference=get_page(web.server_port)
                results = []
                for target in (False, True, True, False):
                    with shelf.db() as db:
                        db.execute("DROP INDEX IF EXISTS notes_open_by_artifact")
                        if target:
                            db.execute("CREATE INDEX notes_open_by_artifact ON notes(slug) WHERE resolved=0")
                    assert get_page(web.server_port) == reference
                    results.append((times(shelf.list, 12), times(lambda:get_page(web.server_port),12)))
                print(n, n*notes, "before query and HTTP median/p95", results[0], results[3],
                      "after",results[1],results[2],flush=True)
                with shelf.db() as db:
                    print("unindexed plan", [r[-1] for r in db.execute(
                        "EXPLAIN QUERY PLAN SELECT COUNT(*) FROM notes WHERE slug=? AND resolved=0", ("artifact-0",))],flush=True)
                    db.execute("CREATE INDEX notes_open_by_artifact ON notes(slug) WHERE resolved=0")
                    print("indexed plan", [r[-1] for r in db.execute(
                        "EXPLAIN QUERY PLAN SELECT COUNT(*) FROM notes WHERE slug=? AND resolved=0", ("artifact-0",))],flush=True)
            finally:
                web.shutdown();t.join()

for n,m in [(10,10),(100,30),(250,40)]:
    scenario(n,m)
