# Artifact Bench

A small, local-first workbench for the things AI agents make: interactive HTML, Markdown drafts, and plain-text outputs. Publish from a browser, terminal, or MCP client. Review an immutable version, leave notes on a named section, and restore any earlier version without deleting history. No account, hosted database, or model provider is required.

Inspired by [Dropshelf](https://github.com/dropshelf/dropshelf) and the idea of treating an artifact as a reviewable workspace item instead of a chat attachment. This project is an independent implementation.

## Run locally

Requires Python 3.11 or newer. From the repository root:

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -e .
artifact-bench publish examples/launch-readiness.html --title "Launch readiness"
artifact-bench serve
```

On Windows PowerShell use `py -3 -m venv .venv` and activate with ` .\.venv\Scripts\Activate.ps1`, or run the installed commands directly from `.venv\Scripts`.

Open **http://127.0.0.1:8765**. On the example, select **Run preview** and tick a milestone. Use **New artifact** to paste source, **Revise source** to publish a new version, and **Make active** on an older version to restore it. Review notes belong to a version and can be resolved or reopened. Markdown is shown as source in this release. Content can be downloaded without opening it as an active page.

```sh
artifact-bench publish examples/launch-readiness.html --title "Launch readiness" --slug launch-readiness
artifact-bench list
artifact-bench notes launch-readiness
```

Publishing to the same slug creates the next version. If you omit the slug, it is derived from the title. Publishing is local; it does not deploy the artifact or share it with someone else.

## Connect a local MCP client

```sh
python -m pip install -e '.[mcp]'
```

Use a stdio MCP server with the executable from your environment. A typical client configuration (adjust the executable to your checkout) is:

```json
{
  "mcpServers": {
    "artifact-bench": {
      "command": "/absolute/path/to/artifact-bench/.venv/bin/artifact-bench-mcp",
      "env": { "ARTIFACT_BENCH_DB": "/absolute/path/to/bench.sqlite3" }
    }
  }
}
```

Set the same `ARTIFACT_BENCH_DB` in the terminal running the web app to share state. Without it, both use `~/.artifact-bench/bench.sqlite3`. The SQLite file and its WAL/SHM files are not tracked. For a consistent backup, stop the local processes first or use SQLite’s backup support.

Tools: `list_artifacts`, `publish_artifact`, `read_artifact`, `read_feedback`. Example prompt: “Publish this self-contained launch dashboard to Artifact Bench under slug launch-readiness.” MCP uses the official Python SDK and stdio. There is no remote MCP endpoint.

## Trust and scope

- Single-user and loopback only: the web server binds to `127.0.0.1`, checks the exact Host, and requires the same origin for writes. It does not authenticate local programs. Do not expose it through a reverse proxy or tunnel.
- HTML preview is opt-in. It runs in a browser sandbox without same-origin access, top navigation, forms, or popups. The preview CSP permits inline scripts/styles and data images/fonts, and blocks fetch and external subresources. This is not a full network boundary or a resource quota: browser navigation and CPU abuse are possible. Only run HTML from sources you trust. Keep secrets out of artifact content.
- There is no telemetry, SSO, team sharing, live connector data, upload storage, or hosted deployment. HTML should be self-contained and is limited to 1 MB. Review notes use a section label, not DOM pins.

## Tests

```sh
python -m pip install -e '.[mcp]'
python -m unittest discover -s tests -v
```

MIT licensed.
