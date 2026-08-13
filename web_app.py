import json
import math
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


HOST = "127.0.0.1"
PORT = int(os.environ.get("APIMAP_PORT", "8000"))
NOMINATIM_URL = os.environ.get(
    "NOMINATIM_URL", "https://nominatim.openstreetmap.org/search"
)
USER_AGENT = "APIMAP-Local-Web/1.0 (local development app)"
_request_lock = threading.Lock()
_last_request = 0.0
_cache = {}


def search_places(query):
    global _last_request
    key = query.strip().casefold()
    if key in _cache:
        return _cache[key]

    with _request_lock:
        wait = 1.0 - (time.monotonic() - _last_request)
        if wait > 0:
            time.sleep(wait)
        params = urllib.parse.urlencode(
            {"q": query, "format": "jsonv2", "limit": 5, "accept-language": "ko"}
        )
        request = urllib.request.Request(
            f"{NOMINATIM_URL}?{params}", headers={"User-Agent": USER_AGENT}
        )
        try:
            with urllib.request.urlopen(request, timeout=12) as response:
                payload = json.loads(response.read().decode("utf-8"))
        finally:
            _last_request = time.monotonic()

    result = [
        {
            "name": item["display_name"],
            "lat": float(item["lat"]),
            "lon": float(item["lon"]),
        }
        for item in payload
    ]
    _cache[key] = result
    return result


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/":
            self.send_file("index.html", "text/html; charset=utf-8")
            return
        if parsed.path == "/api/search":
            query = urllib.parse.parse_qs(parsed.query).get("q", [""])[0].strip()
            if not query:
                self.send_json({"error": "장소명을 입력해 주세요."}, 400)
                return
            try:
                self.send_json({"places": search_places(query)})
            except urllib.error.HTTPError as exc:
                self.send_json({"error": f"검색 서버 응답 오류 ({exc.code})"}, 502)
            except urllib.error.URLError:
                self.send_json({"error": "검색 서버에 연결할 수 없습니다."}, 502)
            except Exception as exc:
                self.send_json({"error": f"장소 조회에 실패했습니다: {exc}"}, 500)
            return
        self.send_error(404)

    def send_file(self, name, content_type):
        path = os.path.join(os.path.dirname(__file__), name)
        with open(path, "rb") as file:
            data = file.read()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def send_json(self, payload, status=200):
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, fmt, *args):
        print(f"[{self.log_date_time_string()}] {fmt % args}")


if __name__ == "__main__":
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"APIMAP local site: http://{HOST}:{PORT}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.server_close()
