"""웹 서버: JSON API + 정적 대시보드. 표준 라이브러리(http.server)만 사용한다.

[이 파일이 하는 일] 저장된 데이터를 브라우저/외부 도구가 볼 수 있게 HTTP 로 제공한다.
[입력] HTTP GET 요청 (/, /healthz, /api/latest, /api/series, /api/alerts)
[출력] HTML 1개(static/index.html) 또는 JSON
[연결되는 파일] storage.py(데이터 조회), static/index.html(화면), __main__.py(서버 기동)

보안 설계
---------
- 기본 바인딩은 127.0.0.1 (로컬 전용). 외부 공개는 사용자가 명시적으로 --host 를 바꿔야 한다.
- 읽기 전용 API 만 제공한다 (쓰기/명령 실행 기능 없음).
- 정적 파일은 화이트리스트 한 개(index.html)만 제공 → 경로 조작(../) 공격 면적이 없다.
- 응답 헤더에 CSP/nosniff 를 붙여 XSS 피해를 줄이고, 프런트는 textContent 로만 값을 넣는다.
"""
from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .storage import Storage

_INDEX = Path(__file__).parent / "static" / "index.html"


def make_handler(storage: Storage):
    """Storage 를 주입한 요청 처리 클래스를 만든다. (전역 변수 없이 테스트에서 임시 DB 를 쓰기 위함)"""
    class Handler(BaseHTTPRequestHandler):
        def _send(self, code: int, body: bytes, ctype: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj, code: int = 200) -> None:
            self._send(code, json.dumps(obj).encode(), "application/json; charset=utf-8")

        def do_GET(self):  # noqa: N802 (http.server 규약상 이름 고정)
            url = urlparse(self.path)
            q = parse_qs(url.query)
            if url.path in ("/", "/index.html"):
                self._send(200, _INDEX.read_bytes(), "text/html; charset=utf-8")
            elif url.path == "/healthz":  # 이 앱 자체의 헬스체크 (자기 자신도 모니터링 대상이 될 수 있음)
                self._json({"status": "ok"})
            elif url.path == "/api/latest":
                self._json(storage.latest())
            elif url.path == "/api/alerts":
                self._json(storage.recent_alerts())
            elif url.path == "/api/assets":
                self._json(storage.assets())
            elif url.path == "/api/inspections":
                self._json(storage.recent_inspections())
            elif url.path == "/api/series":
                try:
                    target = q["target"][0]
                    name = q["name"][0]
                    minutes = min(float(q.get("minutes", ["30"])[0]), 1440)  # 최대 24시간으로 제한
                except (KeyError, ValueError):
                    return self._json({"error": "target, name 필수 / minutes 는 숫자"}, 400)
                self._json(storage.series(target, name, minutes))
            else:
                self._json({"error": "not found"}, 404)

        def log_message(self, fmt, *args):  # 접속 로그 소음 제거
            pass

    return Handler


def create_server(  # port=0 을 주면 OS 가 빈 포트를 배정한다(테스트용)
    storage: Storage, host: str = "127.0.0.1", port: int = 8000) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), make_handler(storage))
