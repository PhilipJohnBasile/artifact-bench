# Gallery note-count performance

The gallery used a correlated `COUNT(*)` for every artifact, but `notes.slug`
had no index. SQLite would scan the full notes table separately for each
card. The new partial index covers only open notes, is created on startup
for existing shelves, and updates automatically when notes are resolved or
reopened. The query and response format are unchanged.

## Reproduce

From the repo root with the project installed:

```sh
python checks/gallery_benchmark.py
```

The script uses temporary synthetic SQLite data only. For each dataset it
alternates between without and with the index in an A/B/B/A sequence, checks
that the HTTP response is byte-identical, and prints warm median and p95 for
both the SQL-backed list and the full loopback HTTP response. It does not
alter your configured database. Before the paginated gallery shipped, one controlled Linux comparison of the same full gallery with and without the index showed that 100 artifacts with 3,000
notes took about 16–17 ms before vs 1.7 ms after over HTTP; 250 artifacts with
10,000 notes took about 120–123 ms before vs 2.0–2.1 ms after. A 10-artifact
shelf was approximately unchanged. Values vary by machine and workload.
This measures gallery response time only, not browser render or model generation.
