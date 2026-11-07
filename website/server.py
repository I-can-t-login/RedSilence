"""Serve the Red Silence website and bridge it to the team's environment.

Standard library only: no pip install needed. Started by "Start Website.bat".

    python server.py [--port 8765] [--open]

Routes
    GET    /                         the website (web/)
    GET    /api/status               is an environment connected? which methods and scenarios?
    GET    /api/results              results/results.json, if it exists
    POST   /api/sessions             {"method", "seed", "scenario"} -> {"id", "world", "frame"}
    POST   /api/sessions/<id>/step   {"n"} -> {"frame"}
    POST   /api/sessions/<id>/control {"cmd": {...}} -> {"ok": true}
    DELETE /api/sessions/<id>
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
import traceback
import uuid
import webbrowser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent
WEB = ROOT / "web"
RESULTS = ROOT / "results" / "results.json"
sys.path.insert(0, str(ROOT))

from bridge import load_adapter  # noqa: E402

ADAPTER, ADAPTER_MSG = load_adapter()
SESSIONS: dict[str, dict] = {}
SESSIONS_LOCK = threading.Lock()
MAX_SESSIONS = 16
TYPES = {".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".svg": "image/svg+xml", ".html": "text/html"}


def connected() -> bool:
    try:
        return ADAPTER is not None and bool(ADAPTER.ready())
    except Exception:  # an adapter that crashes in ready() is simply not connected
        return False


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(WEB), **kwargs)

    def log_request(self, code="-", size="-"):  # keep the console readable: only failed requests
        try:
            c = int(code)
        except (TypeError, ValueError):
            c = 0
        if c >= 400 and not self.path.startswith("/api/results") and "favicon" not in self.path:
            sys.stderr.write(f"  {self.command} {self.path} -> {c}\n")

    def log_message(self, fmt, *args):
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def guess_type(self, path):
        return TYPES.get(Path(str(path)).suffix.lower()) or super().guess_type(path)

    # ---------- helpers ----------
    def _json(self, code: int, obj) -> None:
        body = json.dumps(obj, separators=(",", ":"), default=_jsonable).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _body(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        if not n:
            return {}
        return json.loads(self.rfile.read(n).decode("utf-8"))

    def _session(self, sid: str) -> dict | None:
        with SESSIONS_LOCK:
            return SESSIONS.get(sid)

    # ---------- routes ----------
    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/api/status":
            return self._json(200, status())
        if path == "/api/results":
            if RESULTS.exists():
                try:
                    return self._json(200, json.loads(RESULTS.read_text(encoding="utf-8")))
                except Exception as e:
                    return self._json(500, {"error": f"results/results.json is not valid JSON: {e}"})
            return self._json(200, {"none": True, "message": "no results/results.json yet"})
        if path.startswith("/api/"):
            return self._json(404, {"error": "unknown route"})
        return super().do_GET()

    def do_POST(self):
        parts = urlparse(self.path).path.strip("/").split("/")
        try:
            body = self._body()
        except Exception:
            return self._json(400, {"error": "request body must be JSON"})
        try:
            if parts == ["api", "sessions"]:
                return self._json(200, create_session(body))
            if len(parts) == 4 and parts[:2] == ["api", "sessions"]:
                s = self._session(parts[2])
                if not s:
                    return self._json(404, {"error": "unknown session; press Reset"})
                with s["lock"]:
                    if parts[3] == "step":
                        n = max(1, min(200, int(body.get("n", 1))))
                        return self._json(200, {"frame": s["session"].step(n)})
                    if parts[3] == "control":
                        frame = s["session"].control(body.get("cmd") or {})
                        return self._json(200, {"ok": True, "frame": frame} if frame else {"ok": True})
            return self._json(404, {"error": "unknown route"})
        except NotImplementedError as e:
            return self._json(501, {"error": f"not implemented in bridge/team_env.py: {e}"})
        except Exception as e:
            traceback.print_exc()
            return self._json(500, {"error": f"{type(e).__name__}: {e}"})

    def do_DELETE(self):
        parts = urlparse(self.path).path.strip("/").split("/")
        if len(parts) == 3 and parts[:2] == ["api", "sessions"]:
            with SESSIONS_LOCK:
                s = SESSIONS.pop(parts[2], None)
            if s:
                try:
                    s["session"].close()
                except Exception:
                    traceback.print_exc()
            return self._json(200, {"ok": True})
        return self._json(404, {"error": "unknown route"})


def status() -> dict:
    if not connected():
        return {"connected": False, "name": getattr(ADAPTER, "name", None), "message": ADAPTER_MSG or "The environment adapter reports it is not ready yet."}
    out = {
        "connected": True,
        "name": ADAPTER.name,
        "methods": list(ADAPTER.methods()),
        "scenarios": list(ADAPTER.scenarios()),
    }
    if hasattr(ADAPTER, "controls"):  # optional: the environment's own failure buttons
        out["controls"] = list(ADAPTER.controls())
    return out


def create_session(body: dict) -> dict:
    if not connected():
        raise RuntimeError("no environment connected")
    method = str(body.get("method", "OURS"))
    seed = int(body.get("seed", 1))
    scenario = str(body.get("scenario", "normal"))
    session = ADAPTER.create(method, seed, scenario)
    sid = uuid.uuid4().hex[:12]
    with SESSIONS_LOCK:
        while len(SESSIONS) >= MAX_SESSIONS:  # drop the oldest if a browser forgot to close
            old_id, old = next(iter(SESSIONS.items()))
            SESSIONS.pop(old_id)
            try:
                old["session"].close()
            except Exception:
                pass
        SESSIONS[sid] = {"session": session, "lock": threading.Lock()}
    return {"id": sid, "world": session.world(), "frame": session.frame()}


def _jsonable(o):
    """Let adapters return numpy arrays, numpy numbers, tuples and sets without thinking about it."""
    for attr in ("tolist", "item"):
        if hasattr(o, attr):
            return getattr(o, attr)()
    if isinstance(o, (set, frozenset, tuple)):
        return list(o)
    raise TypeError(f"cannot send {type(o).__name__} to the website")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--open", action="store_true", help="open the browser once the server is up")
    args = ap.parse_args()

    server = None
    for port in range(args.port, args.port + 20):
        try:
            server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
            break
        except OSError:
            continue
    if server is None:
        sys.exit(f"No free port between {args.port} and {args.port + 19}.")
    url = f"http://localhost:{server.server_port}/"
    print("=" * 60)
    print(f"  Red Silence is running at {url}")
    print(f"  Environment: {'connected (' + ADAPTER.name + ')' if connected() else 'not connected'}")
    if not connected() and ADAPTER_MSG:
        print(f"  ({ADAPTER_MSG})")
    print("  Close this window or press Ctrl+C to stop.")
    print("=" * 60)
    if args.open:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
