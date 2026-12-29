"""Build the braznarkel.com Worker from index.html: python3 build-worker.py OUT_DIR

Writes OUT_DIR/worker.js (the page inside a tiny Worker, with security headers) and OUT_DIR/metadata.json.
Publish both with the Cloudflare API: PUT /accounts/{account}/workers/scripts/braznarkel as multipart
(metadata.json as "metadata", worker.js as type application/javascript+module). The page has no outside
pieces, so the CSP allows only its own inline style and script and data: images.
"""
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
TEMPLATE = """const PAGE = %s;
const HEADERS = {
  "content-type": "text/html; charset=utf-8",
  "cache-control": "public, max-age=300",
  "content-security-policy": "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
  "x-content-type-options": "nosniff",
  "referrer-policy": "strict-origin-when-cross-origin",
  "strict-transport-security": "max-age=31536000"
};
export default {
  async fetch(request) {
    const url = new URL(request.url);
    if (request.method !== "GET" && request.method !== "HEAD") return new Response("Method not allowed", { status: 405, headers: { allow: "GET, HEAD" } });
    if (url.pathname === "/" || url.pathname === "/index.html") return new Response(request.method === "HEAD" ? null : PAGE, { headers: HEADERS });
    return new Response("Not found", { status: 404, headers: { "content-type": "text/plain; charset=utf-8" } });
  }
};
"""

out = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else HERE / "dist")
out.mkdir(parents=True, exist_ok=True)
(out / "worker.js").write_text(TEMPLATE % json.dumps((HERE / "index.html").read_text()))
(out / "metadata.json").write_text(json.dumps({"main_module": "worker.js", "compatibility_date": "2026-12-01"}))
print(f"Wrote {out / 'worker.js'} and {out / 'metadata.json'}")
