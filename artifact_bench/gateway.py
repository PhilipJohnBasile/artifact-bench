"""Opt-in publish-only connector for tool-capable AI apps."""
import argparse
from collections import deque
from functools import partial
import hmac
import json
import os
import re
from time import monotonic
from typing import Literal
from .store import Invalid, QuotaReached, Shelf
from .web import valid_token

MAX_REQUEST = 6_100_000

def create_gateway(shelf, token, allowed_hosts, limit=60):
    from mcp.server.fastmcp import FastMCP
    from mcp.server.transport_security import TransportSecuritySettings
    from starlette.concurrency import run_in_threadpool
    from starlette.responses import JSONResponse
    from starlette.routing import Route

    if not valid_token(token):
        raise Invalid("ARTIFACT_BENCH_GATEWAY_TOKEN must be 32 to 256 URL-safe characters.")
    if not allowed_hosts or any(not re.fullmatch(r"[a-zA-Z0-9.-]+(?::[0-9]{1,5})?", host) for host in allowed_hosts):
        raise Invalid("Pass explicit gateway hosts, without scheme, path or wildcard.")

    mcp = FastMCP("Artifact Bench Publisher", stateless_http=True, json_response=True,
                  max_request_body_size=MAX_REQUEST,
                  transport_security=TransportSecuritySettings(allowed_hosts=list(allowed_hosts), allowed_origins=[]))

    @mcp.tool()
    async def create_artifact(title: str, kind: Literal["html", "markdown", "text"],
                              content: str, request_id: str) -> dict:
        """Create a new artifact after user approval. Reuse request_id only when retrying the identical submission."""
        return await run_in_threadpool(shelf.publish_remote, title, kind, content, request_id)

    app = mcp.streamable_http_app()

    async def publish(request):
        if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
            return JSONResponse({"error": "Send application/json."}, 415)
        try:
            data = await request.json()
            if not isinstance(data, dict) or set(data) != {"title", "kind", "content", "request_id"}:
                raise Invalid("Send title, kind, content, and request_id only.")
            result = await run_in_threadpool(partial(shelf.publish_remote, **data))
            return JSONResponse(result, 200 if result["replayed"] else 201)
        except QuotaReached as exc:
            return JSONResponse({"error": str(exc)}, 429)
        except (Invalid, ValueError, RecursionError) as exc:
            return JSONResponse({"error": str(exc)}, 400)

    async def schema(_request):
        properties = {"title":{"type":"string","minLength":1,"maxLength":120},
            "kind":{"type":"string","enum":["html","markdown","text"]},
            "content":{"type":"string","description":"Self-contained UTF-8 source, max 1 MB"},
            "request_id":{"type":"string","pattern":"^[a-zA-Z0-9_-]{8,120}$",
                          "description":"Reuse the same ID only to retry an identical request."}}
        return JSONResponse({
            "openapi":"3.1.0","info":{"title":"Artifact Bench publish-only gateway","version":"1.0.0"},
            "components":{"securitySchemes":{"publisherToken":{"type":"http","scheme":"bearer"}}},
            "security":[{"publisherToken":[]}],
            "paths":{"/v1/artifacts":{"post":{"operationId":"createArtifact",
                "requestBody":{"required":True,"content":{"application/json":{"schema":{"type":"object",
                    "additionalProperties":False,"required":list(properties),"properties":properties}}}},
                "responses":{"201":{"description":"Artifact created"},"200":{"description":"Identical retry"},
                             "400":{"description":"Invalid request"},"401":{"description":"Token required"},
                             "429":{"description":"Write rate limited"}}}}}
        })

    app.router.routes.extend([Route("/v1/artifacts", publish, methods=["POST"]), Route("/openapi.json", schema)])
    recent = deque()
    secret = ("Bearer " + token).encode("ascii")

    async def gate(scope, receive, send):
        if scope["type"] != "http":
            return await app(scope, receive, send)
        path = scope["path"]
        if path not in {"/v1/artifacts", "/openapi.json", "/mcp"}:
            return await JSONResponse({"error": "Not found."}, 404)(scope, receive, send)
        headers = {}
        for key, value in scope["headers"]:
            headers.setdefault(key, []).append(value)
        if headers.get(b"host", []) not in ([h.encode("ascii")] for h in allowed_hosts):
            return await JSONResponse({"error": "Invalid host."}, 403)(scope, receive, send)
        if b"origin" in headers or b"sec-fetch-site" in headers:
            return await JSONResponse({"error": "Use a tool connector, not a browser origin."}, 403)(scope, receive, send)
        if path == "/openapi.json" and scope["method"] == "GET":
            return await app(scope, receive, send)
        provided = headers.get(b"authorization", [])
        if len(provided) != 1 or not hmac.compare_digest(provided[0], secret):
            return await JSONResponse({"error": "A valid publisher token is required."}, 401,
                                      headers={"WWW-Authenticate":"Bearer"})(scope, receive, send)
        at = monotonic()
        while recent and recent[0] <= at - 60:
            recent.popleft()
        if len(recent) >= limit:
            return await JSONResponse({"error": "Too many requests; try again later."}, 429,
                                      headers={"Retry-After":"60"})(scope, receive, send)
        recent.append(at)
        if scope["method"] != "POST":
            return await app(scope, receive, send)
        body = bytearray()
        while True:
            event = await receive()
            if event["type"] == "http.disconnect":
                return
            body.extend(event.get("body", b""))
            if len(body) > MAX_REQUEST:
                return await JSONResponse({"error": "Request body too large."}, 413)(scope, receive, send)
            if not event.get("more_body"):
                break
        delivered = False
        async def next_message():
            nonlocal delivered
            if not delivered:
                delivered = True
                return {"type":"http.request","body":bytes(body),"more_body":False}
            return await receive()
        return await app(scope, next_message, send)

    return gate

def main():
    import uvicorn
    parser = argparse.ArgumentParser(prog="artifact-bench-gateway")
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--host-header", action="append", default=[],
                        help="Additional exact Host header accepted through your HTTPS proxy")
    args = parser.parse_args()
    hosts = [f"127.0.0.1:{args.port}", *args.host_header]
    try:
        server = create_gateway(Shelf(), os.environ.get("ARTIFACT_BENCH_GATEWAY_TOKEN"), hosts)
    except Invalid as exc:
        parser.exit(1, f"artifact-bench-gateway: {exc}\n")
    uvicorn.run(server, host="127.0.0.1", port=args.port, proxy_headers=False,
                access_log=False, limit_concurrency=16)

if __name__ == "__main__":
    main()
