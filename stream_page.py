"""The counter as a web page, for an OBS Browser source (clear background).

Served only to this PC (127.0.0.1). The page asks for /state twice a second, so it keeps
its last number if the counter closes and picks up again when it is reopened.
"""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Wukong Death Counter</title>
<style>
  html, body { margin: 0; height: 100%; background: transparent; overflow: hidden; }
  svg { display: block; width: 100vw; height: 100vh; }
  text {
    font-family: "Palatino Linotype", Palatino, serif; font-weight: bold;
    text-anchor: middle; dominant-baseline: central; white-space: pre;
    fill: #C9A45C; stroke: #0B0806; stroke-width: 2.4px; stroke-linejoin: round; paint-order: stroke;
  }
  line { stroke: #C9A45C; stroke-width: 1px; }
  .small { font-size: 11px; }
  #total { font-size: 62px; fill: #F2C14E; stroke-width: 5px; transform-origin: 115px 66px; }
  #total.died { animation: died .6s linear; }
  @keyframes died { from { fill: #E0452B; transform: scale(1.22); } }
</style>
</head>
<body>
<svg viewBox="0 0 230 156" id="counter" visibility="hidden">
  <line x1="23" y1="20" x2="65" y2="20"/>
  <line x1="165" y1="20" x2="207" y2="20"/>
  <text x="115" y="20" style="font-size:12px">D E A T H S</text>
  <text x="115" y="66" id="total"></text>
  <text x="115" y="118" class="small" id="session"></text>
  <text x="115" y="140" class="small" id="chapter"></text>
</svg>
<script>
  const el = id => document.getElementById(id);
  let last = null;
  async function update() {
    try {
      const s = await (await fetch("/state", {cache: "no-store"})).json();
      el("total").textContent = s.total;
      el("session").textContent = "S E S S I O N   " + s.session;
      el("chapter").textContent = s.chapter ? "C H A P T E R  " + s.chapter + "   " + s.chapter_deaths : "";
      el("counter").setAttribute("visibility", "visible");
      if (last !== null && s.total > last) {
        el("total").classList.remove("died");
        void el("total").getBoundingClientRect();   // restart the animation
        el("total").classList.add("died");
      }
      last = s.total;
    } catch (e) { /* counter closed: keep the last number and try again */ }
    setTimeout(update, 500);
  }
  update();
</script>
</body>
</html>
"""


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    # On Windows, address reuse would let two programs share the port without an error.
    allow_reuse_address = False
    allow_reuse_port = False

    def handle_error(self, request, client_address):
        pass                    # a page closed mid-request; the exe has no console to print to


class StreamPage:
    """Serves the page. Set `state` (a dict) whenever the numbers change."""

    def __init__(self, port):
        self.state = {}
        page = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                path = self.path.split("?")[0]
                if path == "/":
                    body, kind = PAGE.encode("utf-8"), "text/html; charset=utf-8"
                elif path == "/state" and page.state:
                    body, kind = json.dumps(page.state).encode("utf-8"), "application/json"
                else:
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        self.server = _Server(("127.0.0.1", port), Handler)     # OSError if the port is taken
        self.url = f"http://127.0.0.1:{port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
