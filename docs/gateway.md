# Publish from a hosted AI app

Artifact Bench ships two processes. Keep the **bench UI private**. Only the optional **publisher gateway** should sit behind your HTTPS reverse proxy. This is not a shared dashboard or a hosted service operated by the project.

| Interface | Intended user | Capabilities |
| --- | --- | --- |
| Bench UI, stdio MCP | You and your trusted local tools | Publish revisions, browse artifacts, read review notes. |
| Local REST API | Trusted local scripts or tool runners | Publish revisions, list artifacts, read source. |
| Publisher gateway REST or Streamable HTTP MCP | An AI app to which you explicitly give a publishing token | Create a new artifact or retry the exact same request. Cannot list content, read notes, revise, restore, or delete. |
| File or paste import | Any app with text/file output | Bring the result into the local UI manually, without granting access. |

## Start the two processes

1. Install with `python -m pip install -e '.[mcp]'`.
2. Point both processes at the same private `ARTIFACT_BENCH_DB`. Run `artifact-bench serve` on the same machine for reviewing. It binds to port 8765 on loopback.
3. Generate an independent gateway token locally with `python -c "import secrets; print(secrets.token_urlsafe(32))"`. Inject it as `ARTIFACT_BENCH_GATEWAY_TOKEN` into the gateway service and only into the intended AI app's secret configuration. Do **not** put it in a prompt, file, repository, or artifact. This is not the Local REST token.
4. Run `artifact-bench-gateway --host-header artifacts.example.com` using the real hostname. It listens on loopback port 8766 and accepts only the configured Host. Keep forwarded-header trust off. Do not expose either local port on a public interface.
5. Use HTTPS and proxy only the gateway paths. For example, with a real DNS name:

```caddy
artifacts.example.com {
    @publisher path /mcp /v1/artifacts /openapi.json
    handle @publisher {
        reverse_proxy 127.0.0.1:8766
    }
    handle {
        respond 404
    }
}
```

Keep HTTP access logs and connector logging from retaining the authorization header or submitted content. Apply reverse proxy request timeouts and edge rate limits as needed. Run as an unprivileged service user with only the required database access. The Python gateway also limits authenticated request bursts per process, limits request size, and caps new remote artifacts at 200 per UTC day; keep an external disk quota and monitor storage for any public endpoint. To revoke access, replace the gateway token and restart it.

## Connect the AI app

- **Remote MCP clients with a custom Bearer header:** connect to `https://artifacts.example.com/mcp` using Streamable HTTP and that header. The only exposed tool is `create_artifact`.
- **HTTP/OpenAPI tool runners:** import `https://artifacts.example.com/openapi.json`, set the server URL to your HTTPS gateway, and attach the Bearer token via the tool's secret settings. The app posts to `/v1/artifacts`.
- **OAuth-only, browser-only, or connector-disabled clients:** this gateway does not implement an OAuth authorization server or accept cross-origin browser calls. Use file/paste import, or an already-authorized local tool runner that supports MCP, CLI, or REST. This is not a claim of native support for every client.

Send JSON fields `title`, `kind` (`html`, `markdown`, or `text`), `content`, and `request_id`. Generate a new ID for each new artifact. Retry with exactly the same ID and payload if the outcome is uncertain. The gateway returns the same receipt on an identical retry and rejects changed content under that ID. It chooses a fresh slug, so a remote publisher cannot replace an existing local artifact. The user sees the result in their private library; there is no public preview URL.

## Before sharing a gateway

- A bogus token must get 401; the published schema should show no shelf data.
- MCP `tools/list` should disclose only the create tool.
- An authorized create should show up under a fresh slug in the private bench.
- An identical retry creates no extra artifact. A different payload with the same request ID is rejected.
- Confirm that the dashboard and standalone preview are not served by the HTTPS host.
- Review generated code before running a preview. Incoming HTML is stored as data and its execution is opt-in.
