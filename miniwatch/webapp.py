"""웹 서버: JSON API + 정적 대시보드. 표준 라이브러리(http.server)만 사용한다.

[이 파일이 하는 일] 저장된 데이터를 브라우저/외부 도구가 볼 수 있게 HTTP 로 제공한다.
[입력] HTTP GET 요청 (/, /healthz, /api/latest, /api/series, /api/alerts, /api/assets, /api/inspections, /api/sla, /metrics)
[출력] HTML 1개(static/index.html) 또는 JSON
[연결되는 파일] storage.py(데이터 조회), static/index.html(화면), __main__.py(서버 기동)

보안 설계
---------
- 기본 바인딩은 127.0.0.1 (로컬 전용). 외부 공개는 사용자가 명시적으로 --host 를 바꿔야 한다.
- 읽기 전용 API 만 제공한다 (쓰기/명령 실행 기능 없음).
- 정적 파일은 화이트리스트 한 개(index.html)만 제공 → 경로 조작(../) 공격 면적이 없다.
- XSS 의 주된 방어는 프런트가 서버 값을 textContent 로만 넣는 것이다(static/index.html).
- 응답 헤더 CSP 는 "외부 출처 자원 차단" 용도의 보조 장치다. 단일 파일 구조 때문에 인라인 script/style 을
  허용('unsafe-inline')했으므로, 인라인 스크립트 주입까지 막아 주는 강한 CSP 는 아니다(한계).
- nosniff 는 브라우저가 Content-Type 을 무시하고 내용을 추측해 실행하는 것을 막는다.

용어 풀이
---------
- HTTP 요청/응답: 브라우저가 "이 주소(경로)를 달라"고 요청(GET)하면 서버가 "상태코드 + 헤더 + 본문"으로 답한다.
- API: 프로그램끼리 주고받는 약속된 주소 모음. 여기서는 /api/... 주소가 JSON 데이터를 돌려준다.
- 바인딩(bind): 서버가 특정 IP·포트에서 접속을 기다리도록 자리 잡는 것.
- XSS(크로스사이트 스크립팅): 공격자가 넣은 <script> 같은 코드가 다른 사람의 브라우저에서 실행되는 공격.
- CSP(Content-Security-Policy): 브라우저에게 "이 출처의 코드/자원만 허용하라"고 알려 주는 응답 헤더(보조 방어선).
"""
# 타입 힌트를 문자열처럼 미뤄 해석(순환 참조 방지, 최신 표기 허용).
from __future__ import annotations

import base64  # Basic 인증 헤더("Authorization: Basic <base64>")의 값을 원래 "아이디:비밀번호" 로 되돌리는 데 쓴다.
import hmac  # compare_digest: 비밀번호를 "걸린 시간이 같은" 방식으로 비교해, 응답 시간으로 비밀번호를 추측하는 공격(타이밍 공격)을 막는다.
import re  # Prometheus 지표 이름에서 허용되지 않는 문자를 바꿀 때 쓴다.
import json  # 파이썬 dict/list 를 JSON 문자열로 바꿔(dumps) API 응답 본문을 만든다.
import math  # NaN·무한대 요청값을 거부해 잘못된 시계열 조회 시간을 막는다.
# BaseHTTPRequestHandler = 요청 한 건을 처리하는 클래스의 부모(do_GET 등을 우리가 채운다).
# ThreadingHTTPServer    = 요청마다 별도 스레드를 만들어 동시에 여러 접속을 처리하는 서버(한 요청이 느려도 다른 요청이 안 막힘).
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading  # 동시 연결 수를 세는 세마포어에 쓴다.
from pathlib import Path  # 파일 경로를 문자열 대신 객체로 다루는 모듈. OS 마다 다른 경로 구분자(\ /)를 알아서 처리한다.
from urllib.parse import parse_qs, urlparse  # URL 을 경로/쿼리로 쪼개고, "?a=1&b=2" 를 dict 로 바꾸는 도구

from .storage import Storage  # 데이터를 읽어 올 저장소

# __file__ = 이 파이썬 파일의 경로. .parent = 폴더. 거기에 "/" 연산자로 하위 경로를 이어 붙인다(Path 의 문법).
# 실행 위치(현재 폴더)와 상관없이 항상 miniwatch/static/index.html 을 정확히 찾기 위해 __file__ 기준으로 만든다.
_INDEX = Path(__file__).parent / "static" / "index.html"


STALE_SEC = 300   # 이보다 오래된 최신값은 "수집 중단"으로 보고 /metrics 에서 뺀다(기본 수집 주기 10초의 30배)


def _prometheus_text(latest: list[dict]) -> str:
    """최신 지표를 Prometheus 텍스트 형식(exposition format 0.0.4)으로 바꾼다. 예: miniwatch_cpu_percent{target="local"} 12.5

    지표 이름은 영문·숫자·밑줄만 남기고(그 외는 _), 라벨 값의 \\ " 줄바꿈은 형식 규칙대로 이스케이프한다.
    Prometheus 서버와 연동해 본 것은 아니며, 형식만 따랐다.
    """
    groups: dict[str, list[dict]] = {}
    for m in latest:
        groups.setdefault("miniwatch_" + re.sub(r"[^a-zA-Z0-9_]", "_", m["name"]), []).append(m)
    lines: list[str] = []
    for name in sorted(groups):
        lines.append(f"# TYPE {name} gauge")
        for m in groups[name]:
            label = m["target"].replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
            lines.append(f'{name}{{target="{label}"}} {float(m["value"])!r}')
    return "\n".join(lines) + "\n"


def make_handler(storage: Storage, auth: str | None = None):
    """Storage 를 주입한 요청 처리 클래스를 만든다. auth="아이디:비밀번호" 를 주면 /healthz 외 모든 경로에 Basic 인증을 요구한다.

    (기본값 None = 인증 없음. 기본이 127.0.0.1 전용이라 그대로 두어도 같은 PC 에서만 접속된다.)

     (전역 변수 없이 테스트에서 임시 DB 를 쓰기 위함)

    "주입(injection)" = 클래스가 쓸 부품(storage)을 밖에서 넘겨주는 방식. 함수 안에서 클래스를 정의(클로저)하면
    Handler 가 바깥 함수의 storage 변수를 그대로 기억해서 쓸 수 있다.
    http.server 는 요청마다 Handler 객체를 새로 만들기 때문에, 이렇게 해야 storage 를 넘겨줄 방법이 생긴다.
    """
    class Handler(BaseHTTPRequestHandler):
        """HTTP 요청 한 건을 처리하는 클래스. GET 요청만 지원하고 모든 API 는 읽기 전용이다."""
        # 소켓 대기 한도(초). 요청을 보내다 멈춘 연결이 스레드를 영원히 붙잡는 것을 막는다(slowloris 완화).
        # 연결 수 자체를 제한하지는 않는다 → 외부에 공개하려면 리버스 프록시 등 앞단의 보호가 필요하다.
        timeout = 10
        _head = False   # HEAD 요청이면 True: 헤더(Content-Length 포함)는 GET 과 똑같이 보내고 본문만 생략한다(RFC 9110)

        def _send(self, code: int, body: bytes, ctype: str) -> None:
            """공통 응답 보내기. code=상태코드, body=본문(bytes), ctype=본문 종류(Content-Type). 보안 헤더를 항상 붙인다."""
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))  # 본문 길이(바이트): 브라우저가 어디까지 읽을지 알려 줌
            # nosniff: 브라우저가 Content-Type 을 무시하고 내용을 "추측"해 스크립트로 실행하는 것을 금지한다.
            self.send_header("X-Content-Type-Options", "nosniff")
            # CSP 풀이: default-src 'self' = 기본적으로 같은 출처(이 서버)의 자원만 허용(외부 스크립트/이미지 차단).
            # style/script 'unsafe-inline' = index.html 안의 <style>/<script> 를 쓰기 위한 예외(파일 분리 없이 단일 파일로 두려는 선택).
            self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'")
            # no-store: 브라우저가 응답을 저장하지 않게 해 항상 최신 모니터링 값을 보게 한다.
            self.send_header("Cache-Control", "no-store")
            self.end_headers()  # 헤더 끝(빈 줄)을 알리고 이후부터 본문
            if not self._head:
                self.wfile.write(body)

        def _json(self, obj, code: int = 200) -> None:
            """파이썬 객체를 JSON 으로 응답한다. 상태코드 기본 200(성공). charset=utf-8 로 한글이 깨지지 않게 한다."""
            self._send(code, json.dumps(obj).encode(), "application/json; charset=utf-8")

        def _authorized(self) -> bool:
            """auth 가 설정돼 있으면 요청의 Authorization 헤더가 "Basic base64(아이디:비밀번호)" 와 일치하는지 검사한다."""
            if auth is None:
                return True   # 인증을 켜지 않은 기본 상태
            header = self.headers.get("Authorization", "")
            if header[:6].lower() != "basic ":   # 인증 방식 이름은 대소문자를 구분하지 않는다(RFC 7235)
                return False
            try:
                given = base64.b64decode(header[6:], validate=True).decode("utf-8")
            except (ValueError, UnicodeDecodeError):   # base64 가 아니거나 UTF-8 이 아닌 값 = 잘못된 헤더
                return False
            # == 대신 compare_digest: 문자열이 다른 위치에서 비교를 일찍 끝내지 않아 응답 시간으로 정답을 추측할 수 없다.
            return hmac.compare_digest(given.encode("utf-8"), auth.encode("utf-8"))

        def do_GET(self):  # noqa: N802 (http.server 규약상 이름 고정)
            """GET 요청이 올 때 자동 호출된다(메서드 이름이 do_GET 이어야 http.server 가 찾는다). 경로에 따라 분기한다."""
            url = urlparse(self.path)
            # /healthz 는 인증에서 제외한다: 쿠버네티스 probe·로드밸런서는 비밀번호를 모르고, 이 경로는 {"status":"ok"} 외에 아무 정보도 주지 않는다.
            if url.path != "/healthz" and not self._authorized():
                body = b'{"error": "unauthorized"}'
                self.send_response(401)   # 401 = 인증 필요. WWW-Authenticate 가 있어야 브라우저가 로그인 창을 띄운다.
                self.send_header("WWW-Authenticate", 'Basic realm="mini-watchall"')
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                if not self._head:
                    self.wfile.write(body)
                return  # self.path 예: "/api/series?target=local&name=cpu_percent"
            q = parse_qs(url.query)  # 쿼리스트링을 {"target": ["local"], ...} 로. 값이 "리스트"인 점에 주의(같은 키 반복 허용)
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
            elif url.path == "/api/sla":
                try:
                    hours = float(q.get("hours", ["24"])[0])
                    if not math.isfinite(hours) or hours <= 0:
                        raise ValueError("hours 는 0보다 큰 유한한 숫자여야 합니다")
                except ValueError:
                    return self._json({"error": "hours 는 0보다 큰 유한한 숫자"}, 400)
                self._json(storage.availability(min(hours, 168)))   # 최대 7일(기본 보관 기간)
            elif url.path == "/metrics":
                # 수집이 멈춘 지 오래된 값(5분 초과)은 내보내지 않는다 → 마지막 up=1 이 계속 정상처럼 보이는 것을 막는다.
                fresh = [m for m in storage.latest() if m["age_sec"] <= STALE_SEC]
                self._send(200, _prometheus_text(fresh).encode("utf-8"), "text/plain; version=0.0.4; charset=utf-8")
            elif url.path == "/api/series":
                try:
                    target = q["target"][0]  # 첫 번째 값만 사용. 키가 없으면 KeyError
                    name = q["name"][0]
                    requested_minutes = float(q.get("minutes", ["30"])[0])
                    # 1440 = 24시간 × 60분. 지나치게 큰 조회가 DB 를 오래 훑지 않게 상한을 둔다.
                    # NaN/무한대/0/음수는 유효한 시간 범위가 아니므로 SQL 조회 전에 거부한다.
                    if not math.isfinite(requested_minutes) or requested_minutes <= 0:
                        raise ValueError("minutes 는 0보다 큰 유한한 숫자여야 합니다")
                    minutes = min(requested_minutes, 1440)
                except (KeyError, ValueError):
                    # 잘못된 파라미터를 DB 계층에 넘기지 않고 400 으로 돌려준다.
                    return self._json({"error": "target, name 필수 / minutes 는 0보다 큰 유한한 숫자"}, 400)
                self._json(storage.series(target, name, minutes))
            else:
                # 404 = Not Found. 허용 목록에 없는 모든 경로(예: "/../../etc/passwd")는 파일을 열지 않고 그냥 404 로 답한다.
                self._json({"error": "not found"}, 404)

        def do_HEAD(self):  # noqa: N802
            """HEAD = GET 과 같은 응답에서 본문만 뺀 것. 상태 확인용 프로브·모니터링 도구가 쓴다. 인증·경로 처리는 GET 과 완전히 같다."""
            self._head = True
            self.do_GET()

        def log_message(self, fmt, *args):  # 접속 로그 소음 제거
            pass  # 기본 동작은 요청마다 콘솔에 한 줄씩 출력. 대시보드가 5초마다 호출하므로 비워서 끈다.

    return Handler


class LimitedServer(ThreadingHTTPServer):
    """동시에 처리하는 연결 수에 상한을 둔 서버. 상한을 넘는 접속은 스레드를 만들지 않고 503 으로 바로 거절한다.

    이유: ThreadingHTTPServer 는 연결마다 스레드를 만들므로, 응답 없이 연결만 많이 여는 접속(느린 접속 공격)이
    스레드를 무한히 쌓을 수 있다. 소켓 타임아웃(Handler.timeout)과 이 상한을 함께 쓴다.
    """

    def __init__(self, addr, handler, max_connections: int = 64):
        """max_connections: 동시에 열어 둘 수 있는 연결 수(1 이상)."""
        if not isinstance(max_connections, int) or max_connections < 1:
            raise ValueError("max_connections 는 1 이상의 정수여야 합니다.")
        self._slots = threading.BoundedSemaphore(max_connections)
        super().__init__(addr, handler)

    def process_request(self, request, client_address):
        """빈 자리가 있으면 평소처럼 스레드로 처리하고, 없으면 503 을 보내고 연결을 닫는다."""
        if not self._slots.acquire(blocking=False):
            try:
                request.settimeout(0.2)   # 접수 루프를 오래 붙잡지 않도록 짧게
                request.sendall(b"HTTP/1.0 503 Service Unavailable\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
                # 클라이언트가 보낸 요청을 읽지 않은 채 닫으면 운영체제가 연결을 리셋(RST)해서 503 응답이 상대에게 닿지 못할 수 있다.
                # 그래서 닫기 전에 도착한 요청을 잠깐 읽어 버린다(감사 후 테스트가 간헐적으로 실패해서 발견).
                request.recv(65536)
            except OSError:
                pass
            self.shutdown_request(request)
            return
        super().process_request(request, client_address)

    def process_request_thread(self, request, client_address):
        """요청 처리가 끝나면(오류가 나도) 자리를 반환한다."""
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._slots.release()


def create_server(  # port=0 을 주면 OS 가 빈 포트를 배정한다(테스트용)
    storage: Storage, host: str = "127.0.0.1", port: int = 8000, auth: str | None = None,
    max_connections: int = 64) -> ThreadingHTTPServer:
    """웹 서버 객체를 만든다(아직 시작 전). 시작은 호출한 쪽에서 serve_forever() 로 한다.

    host: 접속을 받을 주소(기본 127.0.0.1 = 이 PC 에서만 접속 가능). port: 포트 번호(기본 8000).
    auth: "아이디:비밀번호"(선택). 주면 Basic 인증을 켠다. 주의: Basic 은 암호화가 아니라 base64 "인코딩"일 뿐이라 HTTP 에서는 평문과 같다.
          반드시 HTTPS(리버스 프록시·Ingress 의 TLS) 뒤에서만 외부에 노출해야 한다.
    """
    return LimitedServer((host, port), make_handler(storage, auth), max_connections)
