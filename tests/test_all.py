"""자동 테스트. [입력] 없음(자체 임시 서버/DB 사용) [출력] unittest 결과
[연결] miniwatch 의 alerts/collectors/storage/webapp 전부. 포트는 OS 배정으로 충돌을 피하고,
임시 DB 는 테스트 후 삭제되어 실제 miniwatch.db 에 영향이 없다.
실행: python -m unittest discover -s tests -v

- 알림 엔진: 연속 위반 / 중복 억제 / 복구 / 대상 필터
- 수집기: 실제 로컬 TCP·HTTP 서버를 띄워 UP/DOWN 을 진짜로 확인 (모킹 최소화)
- 통합: 서비스 중단 → FIRING → 재기동 → RESOLVED 전체 흐름
- 웹 API: 저장된 데이터가 JSON 으로 나오는지

[unittest 읽는 법]
- unittest = 파이썬 내장 테스트 도구. unittest.TestCase 를 상속한 클래스 안에서 이름이 test 로 시작하는
  메서드가 각각 "테스트 1개"로 자동 실행된다(한글 이름도 가능해서 무엇을 검증하는지 읽기 쉽다).
- assertEqual(실제, 기대) 는 두 값이 같아야 통과, assertRaises 는 "예외가 나야" 통과한다.
- 모킹(mocking) = 진짜 대상 대신 가짜 대상을 끼워 넣는 기법. 여기서는 가능한 한 진짜 소켓/서버를 쓴다
  (가짜는 실제와 다르게 동작해 버그를 놓칠 수 있기 때문).
"""
import http.server  # 수집기 HTTP 테스트에서 "응답 코드를 마음대로 정하는" 가짜 웹 서버를 만들 때 사용
import json  # API 응답(JSON 텍스트)을 파이썬 객체로 읽을 때 사용
import math  # 설정 검증 테스트에서 NaN/무한대를 만들 때 사용
import os  # 임시 폴더 안의 DB 파일 경로를 만들 때(os.path.join) 사용
import socket  # TCP 포트를 직접 열고 닫아 UP/DOWN 상태를 재현하려고 사용
import tempfile  # 테스트가 끝나면 자동 삭제되는 임시 폴더 생성(실제 DB 보호)
import time  # 가용률 테스트에서 표본 시각을 만들 때 사용
import threading  # 서버를 백그라운드 스레드로 돌리면서 테스트 코드가 계속 진행되도록 사용
import unittest  # 파이썬 내장 테스트 프레임워크
import urllib.error  # 서버가 4xx/5xx 로 답할 때 발생하는 HTTPError 를 잡아 상태코드를 확인하려고 사용
import urllib.request  # 테스트용 HTTP 클라이언트(우리 API 에 요청을 보냄)

from miniwatch.alerts import AlertEngine, Event, Rule, send_webhook  # 테스트 대상: 알림 엔진과 규칙
from miniwatch.collectors import Sample, check_http, check_tcp, collect_server, list_assets  # 테스트 대상: 수집기들
from miniwatch.__main__ import runtime_settings  # 실행 주기·보관기간 입력 검증
from miniwatch.storage import Storage  # 테스트 대상: DB 저장소
from miniwatch.webapp import create_server  # 테스트 대상: 웹 서버


def free_port() -> int:
    """OS 가 비어 있는 포트를 골라 주게 하여 테스트 간 포트 충돌을 피한다.

    포트 번호 0 으로 bind 하면 "아무거나 비어 있는 포트를 줘" 라는 뜻이다. 배정된 번호는 getsockname()[1] 로 얻는다.
    주의: 소켓을 닫은 뒤 그 번호를 쓰므로 "닫힌 포트"를 만들어야 하는 테스트(서비스 중단 재현)에 쓰기 좋다.
    """
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class AlertEngineTest(unittest.TestCase):
    """알림 엔진(alerts.py)의 상태 기계(OK → FIRING → RESOLVED)가 규칙대로 동작하는지 검증한다."""

    def setUp(self):
        """각 테스트 직전에 새 엔진을 만들어, 테스트끼리 상태(연속 횟수·FIRING 집합)가 섞이지 않게 한다."""
        # setUp = 각 테스트 메서드가 실행되기 "직전마다" 호출된다. 테스트끼리 상태가 섞이지 않도록 엔진을 새로 만든다.
        # 규칙: CPU 가 80 초과인 상태가 3번 연속이면 발생.
        self.engine = AlertEngine([Rule("high-cpu", "cpu_percent", ">", 80, for_count=3)])

    def feed(self, v):
        """CPU 값 v 를 가진 측정값 1건을 엔진에 넣고 결과 이벤트를 돌려주는 도우미(수집 주기 1회를 흉내)."""
        return self.engine.evaluate([Sample("local", "cpu_percent", v)])

    def test_연속_3회_미만이면_발생하지_않는다(self):
        """위반이 2번 이어지다 정상 값이 끼면 연속 횟수가 0 으로 돌아가 FIRING 이 나오지 않는지 검증한다(알림 피로 방지 규칙)."""
        self.assertEqual(self.feed(90), [])
        self.assertEqual(self.feed(90), [])
        self.assertEqual(self.feed(10), [])      # 끊기면 카운트 초기화
        self.assertEqual(self.feed(90), [])
        self.assertEqual(self.feed(90), [])

    def test_발생은_한번만_복구는_한번만(self):
        """3번 연속 위반 시 FIRING 1번, 계속 위반해도 중복 알림 없음, 정상 복귀 시 RESOLVED 1번만 나오는지 검증한다(상태 기계의 핵심)."""
        self.feed(90)
        self.feed(90)
        ev = self.feed(90)
        # [e.state for e in ev] = 이벤트 목록에서 state 값만 뽑아 리스트로 만드는 컴프리헨션
        self.assertEqual([e.state for e in ev], ["FIRING"])
        self.assertEqual(self.feed(95), [])      # 계속 위반해도 중복 알림 없음
        ev = self.feed(10)
        self.assertEqual([e.state for e in ev], ["RESOLVED"])
        self.assertEqual(self.feed(10), [])

    def test_대상_접두사_필터(self):
        """target_prefix 가 있는 규칙은 그 접두사로 시작하는 대상에만 적용되는지 검증한다."""
        # target_prefix="tcp:" 이면 이름이 "tcp:" 로 시작하는 대상에만 적용되어, "http:x" 의 up=0 은 무시되어야 한다.
        eng = AlertEngine([Rule("tcp-down", "up", "==", 0, for_count=1, target_prefix="tcp:")])
        ev = eng.evaluate([Sample("http:x", "up", 0), Sample("tcp:a:1", "up", 0)])
        self.assertEqual([e.target for e in ev], ["tcp:a:1"])

    def test_지표가_사라지면_유령_알림을_해제한다(self):
        """대상이 다운돼 latency 지표가 없어져도 slow 알림이 FIRING 으로 남으면 안 된다."""
        eng = AlertEngine([Rule("slow", "latency_ms", ">", 500, for_count=1)])  # 500ms 초과가 1번만 나와도 발생
        t = "tcp:a:1"
        self.assertEqual([e.state for e in eng.evaluate([Sample(t, "up", 1), Sample(t, "latency_ms", 900)])], ["FIRING"])
        ev = eng.evaluate([Sample(t, "up", 0)])          # 다운: latency 없음
        self.assertEqual([e.state for e in ev], ["RESOLVED"])
        self.assertEqual(eng.evaluate([Sample(t, "up", 0)]), [])   # 중복 해제 없음

    def test_지표가_사라지면_연속_카운트도_끊긴다(self):
        """위반 2번 → 지표 소실 → 위반 1번 은 '3번 연속'이 아니므로 FIRING 이 나오면 안 된다."""
        eng = AlertEngine([Rule("slow", "latency_ms", ">", 500, for_count=3)])
        t = "tcp:a:1"
        slow = [Sample(t, "up", 1), Sample(t, "latency_ms", 900)]
        down = [Sample(t, "up", 0)]  # 대상은 확인됐지만 latency_ms 는 없음
        self.assertEqual(eng.evaluate(slow), [])
        self.assertEqual(eng.evaluate(slow), [])
        self.assertEqual(eng.evaluate(down), [])
        self.assertEqual(eng.evaluate(slow), [])   # 카운트가 0 에서 다시 시작 → 아직 1번째
        self.assertEqual(eng.evaluate(slow), [])
        self.assertEqual([e.state for e in eng.evaluate(slow)], ["FIRING"])   # 새로 3번 연속

    def test_허용되지_않은_연산자는_거부(self):
        """허용 목록(>, >=, <, <=, ==) 밖의 연산자는 엔진을 만드는 순간 ValueError 로 거부되는지 검증한다(eval 을 쓰지 않는 보안 설계)."""
        # with self.assertRaises(예외): 블록 안에서 그 예외가 발생해야 통과. 보안상 "__import__" 같은 문자열 연산자를 막는지 확인.
        with self.assertRaises(ValueError):
            AlertEngine([Rule("x", "up", "__import__", 0)])


class WebhookTest(unittest.TestCase):
    """send_webhook 이 실제 로컬 서버로 JSON 을 보내는지, 위험한 스킴은 보내지 않는지 검증한다."""

    def test_웹훅_전송과_스킴_거부(self):
        """로컬 가짜 서버로 웹훅 JSON 이 실제로 전송되는지, file:// 같은 스킴은 보내지 않는지, 연결 실패가 예외로 번지지 않는지 검증한다."""
        got = []   # 가짜 수신 서버가 받은 본문을 모아 둔다

        class H(http.server.BaseHTTPRequestHandler):
            """테스트용 가짜 웹 서버의 요청 처리기(필요한 응답만 흉내 낸다)."""
            def do_POST(self):
                """웹훅 POST 본문(JSON)을 읽어 got 목록에 저장하고 200 으로 응답한다."""
                got.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                self.send_response(200)
                self.end_headers()

            def log_message(self, *a):
                """접속 로그를 출력하지 않는다(테스트 출력이 지저분해지는 것을 막는다)."""
                pass

        srv = http.server.HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        ev = Event("service-down", "tcp:a:1", "FIRING", "critical", "테스트 메시지")
        try:
            send_webhook(f"http://127.0.0.1:{srv.server_port}/hook", ev)
        finally:
            srv.shutdown()
            srv.server_close()
        self.assertEqual(len(got), 1)
        self.assertIn("[FIRING] service-down", got[0]["text"])
        # 위험한 스킴은 네트워크/파일 접근 자체를 시도하지 않아야 한다: urlopen 이 호출되면 실패하도록 감시한다.
        from unittest import mock
        with mock.patch("urllib.request.urlopen", side_effect=AssertionError("file:// 로 요청이 나갔다")) as m:
            send_webhook("file:///etc/passwd", ev)
            send_webhook("ftp://example.com/x", ev)
            m.assert_not_called()
        # 연결 불가 주소여도 예외가 밖으로 새지 않아야 한다(수집 루프 보호)
        send_webhook(f"http://127.0.0.1:{free_port()}/x", ev, timeout=1)


class CollectorTest(unittest.TestCase):
    """수집기(collectors.py)가 실제 소켓/서버를 대상으로 올바른 측정값을 내는지 검증한다."""

    def test_서버_지표는_0에서_100_사이(self):
        """CPU·메모리·디스크 사용률이 항상 0~100(%) 범위인지 검증한다."""
        for s in [x for x in collect_server() if x.name.endswith("_percent")]:   # uptime_sec 는 초 단위라 제외
            # 비교 연산을 연달아 쓰는 "0 <= x <= 100" 은 파이썬의 범위 검사 문법. 두 번째 인자 s 는 실패 시 출력할 메시지.
            self.assertTrue(0 <= s.value <= 100, s)

    def test_tcp_열림과_닫힘(self):
        """실제로 포트를 열었을 때 up=1(+지연 기록), 닫았을 때 up=0 이 나오는지 검증한다."""
        srv = socket.socket()
        srv.bind(("127.0.0.1", 0))  # 포트 0 = OS 가 빈 포트 배정
        srv.listen()  # 접속을 받는 상태 = 포트가 "열림"
        port = srv.getsockname()[1]
        # {s.name: s.value for s in ...} = 딕셔너리 컴프리헨션. 측정값 목록을 {"up": 1.0, "latency_ms": ...} 로 바꿔 찾기 쉽게 한다.
        up = {s.name: s.value for s in check_tcp("127.0.0.1", port)}
        self.assertEqual(up["up"], 1.0)
        self.assertIn("latency_ms", up)
        srv.close()  # 포트 닫기 → 이제 연결이 거부되어야 한다
        down = {s.name: s.value for s in check_tcp("127.0.0.1", port, timeout=1)}
        self.assertEqual(down["up"], 0.0)

    def test_http_상태코드(self):
        """가짜 웹 서버가 200 과 500 을 돌려줄 때 up 과 http_status 값이 규칙대로 기록되는지 검증한다."""
        # 테스트 안에서 바로 정의한 가짜 서버: 경로가 /ok 면 200, 그 외(/boom 등)는 500(서버 오류)으로 응답한다.
        class H(http.server.BaseHTTPRequestHandler):
            """테스트용 가짜 웹 서버의 요청 처리기(필요한 응답만 흉내 낸다)."""
            def do_GET(self):
                """경로가 /ok 면 200, 그 외(/boom 등)는 500 으로 응답한다."""
                self.send_response(200 if self.path == "/ok" else 500)
                self.end_headers()

            def log_message(self, *a):
                """접속 로그를 출력하지 않는다(테스트 출력이 지저분해지는 것을 막는다)."""
                pass

        srv = http.server.HTTPServer(("127.0.0.1", 0), H)
        # 서버는 별도 스레드에서 돌려야 한다(serve_forever 는 끝나지 않으므로 메인 스레드는 요청을 보내야 함).
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{srv.server_port}"
        try:
            ok = {s.name: s.value for s in check_http(base + "/ok")}
            bad = {s.name: s.value for s in check_http(base + "/boom")}
        finally:
            # try/finally: 테스트가 실패해도 서버를 반드시 정리해 다른 테스트에 영향이 없게 한다.
            srv.shutdown()
            srv.server_close()
        self.assertEqual(ok["up"], 1.0)
        # 500 은 "응답은 받았지만 기대(200)와 달라" up=0 이고, 상태코드 500 은 기록되어야 한다.
        self.assertEqual((bad["up"], bad["http_status"]), (0.0, 500.0))

    def test_http_이외_스킴은_거부(self):
        """file:// 주소는 요청하지 않고 up=0 으로 처리하는지 검증한다(내부 파일 읽기 시도 차단)."""
        # file:// 스킴은 서버 내부 파일을 읽는 데 악용될 수 있어, 호출하지 않고 up=0 으로 처리되어야 한다(보안).
        self.assertEqual({s.name: s.value for s in check_http("file:///etc/passwd")}["up"], 0.0)


class AssetTest(unittest.TestCase):
    """설정에서 감시 대상(자산) 목록이 올바른 이름 규칙으로 만들어지는지 검증한다."""

    def test_설정에서_자산_목록_생성(self):
        """config 로부터 (target, kind, 설명) 목록이 만들어지고 target 이름 규칙(local, tcp:호스트:포트, dns:도메인)이 맞는지 검증한다."""
        cfg = {"checks": [{"type": "tcp", "host": "h", "port": 1}, {"type": "dns", "host": "d"}]}
        # server 항목이 없으면 기본값(True)이라 "local" 이 맨 앞에 들어간다. a[0] 은 각 자산의 target(첫 번째 칸).
        self.assertEqual([a[0] for a in list_assets(cfg)], ["local", "tcp:h:1", "dns:d"])


class StorageTest(unittest.TestCase):
    """보관기간 삭제(purge_older_than)가 오래된 측정값만 지우는지 검증한다."""

    def test_오래된_측정값만_삭제(self):
        """보관기간(7일)보다 오래된 측정값만 삭제되고 최근 값은 남는지 검증한다."""
        import time
        with tempfile.TemporaryDirectory() as d:
            st = Storage(os.path.join(d, "t.db"))
            now = time.time()
            st.save_samples([Sample("local", "cpu_percent", 1)], ts=now - 10 * 86400)  # 10일 전
            st.save_samples([Sample("local", "cpu_percent", 2)], ts=now)               # 방금
            self.assertEqual(st.purge_older_than(7), 1)   # 7일 보관 → 10일 전 1건 삭제
            self.assertEqual([r["value"] for r in st.series("local", "cpu_percent", 60)], [2.0])


class IntegrationTest(unittest.TestCase):
    """수집기 + 알림 엔진을 함께 돌려 "장애 발생 → 복구" 전체 흐름이 이어지는지 검증한다(통합 테스트)."""

    def test_서비스_중단과_복구_흐름(self):
        """포트 닫힘 2회 연속 → FIRING → 다시 열림 → RESOLVED"""
        engine = AlertEngine([Rule("service-down", "up", "==", 0, for_count=2, severity="critical")])
        port = free_port()  # 아무도 듣지 않는 포트 = 서비스가 죽은 상태

        def tick():
            """수집 주기 1회: TCP 점검 → 알림 평가. timeout=1 은 닫힌 포트에서 테스트가 오래 걸리지 않게 하려는 값."""
            return engine.evaluate(check_tcp("127.0.0.1", port, timeout=1))

        self.assertEqual(tick(), [])                         # 1회 → 보류
        ev = tick()                                           # 2회 연속 → FIRING
        self.assertEqual([e.state for e in ev], ["FIRING"])
        srv = socket.socket()  # 같은 포트를 다시 열어 "서비스 재기동"을 재현
        srv.bind(("127.0.0.1", port))
        srv.listen()
        try:
            ev = tick()
            self.assertEqual([e.state for e in ev], ["RESOLVED"])
        finally:
            srv.close()


class WebApiTest(unittest.TestCase):
    """저장소 + 웹 서버를 실제로 띄워 JSON API 와 오류 처리(400/404)를 검증한다."""

    def test_api_응답(self):
        """임시 DB 와 실제 웹 서버를 띄워 각 API 의 JSON 응답, 400/404 오류 처리, 대시보드 HTML 제공을 검증한다."""
        # TemporaryDirectory: with 블록이 끝나면 폴더와 그 안의 DB 파일을 자동 삭제한다(실제 miniwatch.db 보호).
        with tempfile.TemporaryDirectory() as d:
            st = Storage(os.path.join(d, "t.db"))
            st.save_samples([Sample("local", "cpu_percent", 12.5)])
            st.save_alert("r", "local", "FIRING", "warning", "msg")
            server = create_server(st, "127.0.0.1", 0)  # 포트 0 = OS 가 빈 포트 배정(충돌 방지)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            base = f"http://127.0.0.1:{server.server_address[1]}"
            try:
                def get(p):
                    """경로 p 로 GET 요청을 보내고 응답 JSON 을 파이썬 객체로 돌려주는 도우미."""
                    # with 블록을 나가면 정상 응답 스트림을 닫아, 테스트 실행 중 소켓/파일 핸들이 쌓이지 않게 한다.
                    with urllib.request.urlopen(base + p) as response:
                        return json.load(response)

                self.assertEqual(get("/api/latest")[0]["value"], 12.5)
                self.assertEqual(get("/api/alerts")[0]["state"], "FIRING")
                self.assertEqual(len(get("/api/series?target=local&name=cpu_percent")), 1)
                # 시간 범위는 양의 유한 숫자만 허용한다. 잘못된 값은 SQL 조회까지 전달하지 않는다.
                for invalid_minutes in ("0", "-1", "nan", "inf"):
                    with self.subTest(minutes=invalid_minutes):
                        with self.assertRaises(urllib.error.HTTPError) as invalid:
                            urllib.request.urlopen(
                                base + f"/api/series?target=local&name=cpu_percent&minutes={invalid_minutes}"
                            )
                        self.assertEqual(invalid.exception.code, 400)
                        invalid.exception.close()
                st.sync_assets([("local", "server", "x")])
                st.sync_assets([("local", "server", "y")])   # 재등록해도 중복되지 않고 설명만 갱신
                st.save_inspections("r1", [("Python 버전", "PASS", "3.14")])
                self.assertEqual([a["description"] for a in get("/api/assets")], ["y"])
                self.assertEqual(get("/api/inspections")[0]["level"], "PASS")
                # 400 = 잘못된 요청. 필수 쿼리(target, name)가 빠졌으니 서버가 거부해야 한다.
                with self.assertRaises(urllib.error.HTTPError) as cm:
                    urllib.request.urlopen(base + "/api/series")   # 필수 파라미터 누락
                self.assertEqual(cm.exception.code, 400)
                cm.exception.close()  # HTTPError 도 응답 스트림이므로 검증 후 명시적으로 닫는다.
                # 경로 조작(path traversal, ../ 로 상위 폴더 파일을 읽으려는 공격)은 404 로 막혀야 한다.
                with self.assertRaises(urllib.error.HTTPError) as cm:
                    urllib.request.urlopen(base + "/../../etc/passwd")
                self.assertEqual(cm.exception.code, 404)
                cm.exception.close()
                with urllib.request.urlopen(base + "/") as response:
                    html = response.read()
                self.assertIn(b"mini-watchall", html)
                # 스크립트 블록 안(주석 포함)에 닫는 태그가 또 있으면 브라우저가 스크립트를 중간에 끝내 화면이 비게 된다.
                self.assertEqual(html.lower().count(b"</script>"), 1)
            finally:
                server.shutdown()
                server.server_close()


class WebApiAndRuntimeTest(unittest.TestCase):
    """웹 API 경계와 실행 설정을 함께 확인해 잘못된 입력이 운영 오류로 이어지지 않게 한다."""

    def test_기본값과_양수_설정(self):
        self.assertEqual(runtime_settings({}), (10.0, 7.0))
        self.assertEqual(runtime_settings({"interval_sec": "2.5", "retention_days": 30}), (2.5, 30.0))

    def test_잘못된_설정값_거부(self):
        for key in ("interval_sec", "retention_days"):
            for value in (0, -1, True, "invalid", math.nan, math.inf):
                with self.subTest(key=key, value=value):
                    with self.assertRaises(ValueError):
                        runtime_settings({key: value})

    def test_최상위_값은_객체여야_함(self):
        with self.assertRaises(ValueError):
            runtime_settings([])

    def test_basic_인증(self):
        """auth 를 켜면 /healthz 외 경로는 인증이 없거나 틀리면 401, 맞으면 200 이고, 끄면(기본) 인증 없이 열리는지 검증한다."""
        import base64   # 테스트용 Authorization 헤더 값을 만들 때만 필요(이 테스트 안에서만 사용)

        def basic(cred):
            """"아이디:비밀번호" 를 Basic 인증 헤더 값("Basic xxxx")으로 바꾼다."""
            return "Basic " + base64.b64encode(cred.encode()).decode()

        with tempfile.TemporaryDirectory() as d:
            st = Storage(os.path.join(d, "t.db"))
            server = create_server(st, "127.0.0.1", 0, auth="admin:s3cret")
            threading.Thread(target=server.serve_forever, daemon=True).start()
            base = f"http://127.0.0.1:{server.server_address[1]}"
            try:
                def status(path, header=None):
                    """경로 path 에 (선택적으로 Authorization 헤더를 붙여) GET 요청을 보내고 상태코드를 돌려준다."""
                    req = urllib.request.Request(base + path)
                    if header:
                        req.add_header("Authorization", header)
                    try:
                        # 성공 응답도 with 블록 종료 시 연결 스트림을 닫아 다음 테스트에 핸들이 남지 않게 한다.
                        with urllib.request.urlopen(req) as response:
                            return response.status
                    except urllib.error.HTTPError as e:
                        try:
                            return e.code
                        finally:
                            e.close()  # 401 응답도 예외 객체에 본문 스트림을 들고 있어 닫아 준다.

                self.assertEqual(status("/healthz"), 200)                          # probe 용: 인증 없이 열림
                self.assertEqual(status("/api/latest"), 401)                       # 헤더 없음
                self.assertEqual(status("/api/latest", basic("admin:wrong")), 401)  # 비밀번호 틀림
                self.assertEqual(status("/api/latest", "Basic !!!not-base64"), 401)  # 형식이 깨진 헤더도 오류 없이 401
                self.assertEqual(status("/api/latest", "Bearer abc"), 401)          # 다른 방식 헤더
                self.assertEqual(status("/api/latest", basic("admin:s3cret")), 200)  # 정답
                self.assertEqual(status("/", basic("admin:s3cret")), 200)           # 대시보드 HTML 도 보호됨
                self.assertEqual(status("/"), 401)
                # 로그인 창을 띄우는 WWW-Authenticate 헤더가 있어야 브라우저가 아이디·비밀번호를 물어본다.
                try:
                    urllib.request.urlopen(base + "/")
                except urllib.error.HTTPError as e:
                    try:
                        self.assertIn("Basic", e.headers.get("WWW-Authenticate", ""))
                    finally:
                        e.close()
            finally:
                server.shutdown()
                server.server_close()


# 이 파일을 직접 실행(python tests/test_all.py)했을 때 테스트를 시작한다.
if __name__ == "__main__":
    unittest.main()


class 이상탐지테스트(unittest.TestCase):
    """통계 기반 이상 탐지(anomaly.py) 검증. 머신러닝이 아니라 이동 윈도우 z-score 임을 전제로 한다."""

    def test_충분히_쌓이기_전에는_값을_내지_않는다(self):
        from miniwatch.anomaly import AnomalyDetector
        d = AnomalyDetector(["cpu_percent"], window=10, min_samples=5)
        for _ in range(5):  # 5번째 관측까지는 과거 값이 5개 미만이라 결과 없음
            self.assertEqual(d.observe([Sample("local", "cpu_percent", 10)]), [])
        self.assertEqual(len(d.observe([Sample("local", "cpu_percent", 10)])), 1)  # 6번째부터 판단

    def test_평소와_다른_급등만_큰_z값을_가진다(self):
        from miniwatch.anomaly import AnomalyDetector
        d = AnomalyDetector(["cpu_percent"], window=30, min_samples=10)
        for v in [10, 11, 9, 10, 12, 8, 10, 11, 9, 10]:
            d.observe([Sample("local", "cpu_percent", v)])
        calm = d.observe([Sample("local", "cpu_percent", 11)])[0]
        spike = d.observe([Sample("local", "cpu_percent", 90)])[0]
        self.assertEqual(spike.name, "cpu_percent_zscore")
        self.assertLess(calm.value, 2)
        self.assertGreater(spike.value, 10)

    def test_대상과_지표별로_따로_기억하고_다른_지표는_무시한다(self):
        from miniwatch.anomaly import AnomalyDetector
        d = AnomalyDetector(["latency_ms"], window=10, min_samples=3)
        for _ in range(3):
            d.observe([Sample("a", "latency_ms", 5), Sample("b", "latency_ms", 500), Sample("a", "up", 1)])
        out = {s.target: s.value for s in d.observe([Sample("a", "latency_ms", 5), Sample("b", "latency_ms", 500)])}
        self.assertEqual(out, {"a": 0.0, "b": 0.0})  # b 의 500 은 b 에게는 평소 값이다

    def test_잘못된_설정은_시작_전에_거부한다(self):
        from miniwatch.anomaly import AnomalyDetector, detector_from_config
        for kw in ({"window": 2}, {"window": 10, "min_samples": 11}, {"min_std": 0}, {"min_std": float("nan")}, {"freeze_z": 0}):
            with self.assertRaises(ValueError):
                AnomalyDetector(["x"], **kw)
        with self.assertRaises(ValueError):
            detector_from_config({"anomaly": {"metrics": []}})
        self.assertIsNone(detector_from_config({}))
        self.assertIsNone(detector_from_config({"anomaly": {"enabled": False, "metrics": ["x"]}}))

    def test_급등이_이어지면_기존_알림_엔진이_FIRING_한다(self):
        from miniwatch.anomaly import AnomalyDetector
        d = AnomalyDetector(["cpu_percent"], window=30, min_samples=5)
        eng = AlertEngine([Rule("cpu-anomaly", "cpu_percent_zscore", ">", 4, for_count=2)])
        for v in [10, 11, 9, 10, 10]:
            eng.evaluate(d.observe([Sample("local", "cpu_percent", v)]))
        events = []
        for _ in range(2):  # 급등 2번 연속 → for_count=2 충족
            smp = [Sample("local", "cpu_percent", 95)]
            events += eng.evaluate(smp + d.observe(smp))
        self.assertEqual([e.state for e in events], ["FIRING"])


class 감사후_보강테스트(unittest.TestCase):
    """외부 감사(독립 검토 + 반박 검증)에서 확정된 문제의 수정과, 그때 추가한 기능을 검증한다."""

    # ---- 설정 검증 (수집 스레드가 조용히 죽던 문제) ----
    def test_잘못된_설정은_시작_전에_거부한다(self):
        from miniwatch.__main__ import validate_config
        bad = [
            {"anomaly": {"enabled": True, "metrics": ["cpu_percent"], "window": 1}},          # 윈도우가 너무 작음
            {"rules": [{"name": "r", "metric": "m", "op": "!=", "threshold": 1}]},           # 허용되지 않은 연산자
            {"rules": [{"name": "r", "metric": "m", "op": ">", "threshold": 1, "foo": 1}]},  # 알 수 없는 키 → TypeError
            {"rules": [{"name": "r", "metric": "m", "op": ">", "threshold": 1, "for_count": "3"}]},
            {"rules": [{"name": "r", "metric": "m", "op": ">", "threshold": 1, "for_count": 0}]},
            {"checks": [{"type": "ftp"}]},
            {"checks": [{"host": "x"}]},                                                      # type 누락
            {"checks": [{"type": "tcp", "host": "x", "port": 70000}]},
            {"checks": [{"type": "tcp", "host": "x", "port": 80, "timeout": -1}]},
            {"checks": [{"type": "log", "path": "a.log", "pattern": "("}]},                   # 깨진 정규식
            {"checks": [{"type": "process"}]},
        ]
        for cfg in bad:
            with self.subTest(cfg=cfg):
                with self.assertRaises((ValueError, TypeError)):
                    validate_config(cfg)
        with open(os.path.join(os.path.dirname(__file__), "..", "config.json"), encoding="utf-8") as f:
            validate_config(json.load(f))   # 저장소의 기본 설정은 통과해야 한다

    def test_점검_하나가_실패해도_나머지_결과는_남는다(self):
        from miniwatch.collectors import run_checks
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        s.listen()
        port = s.getsockname()[1]
        try:
            cfg = {"server": {"enabled": False}, "checks": [{"type": "ftp"}, {"type": "tcp", "host": "127.0.0.1", "port": port}]}
            with self.assertLogs("miniwatch.collectors", level="ERROR"):
                samples = run_checks(cfg)
            self.assertEqual({(x.target, x.name): x.value for x in samples}[(f"tcp:127.0.0.1:{port}", "up")], 1.0)
        finally:
            s.close()

    # ---- 이상 탐지 NaN ----
    def test_NaN_은_이상_탐지_기준을_오염시키지_않는다(self):
        from miniwatch.anomaly import AnomalyDetector
        d = AnomalyDetector(["cpu"], window=20, min_samples=5)
        for v in [10, 11, 9, 10, 10, 10]:
            d.observe([Sample("t", "cpu", v)])
        self.assertEqual(d.observe([Sample("t", "cpu", float("nan"))]), [])
        out = d.observe([Sample("t", "cpu", 10)])
        self.assertEqual(len(out), 1)
        self.assertFalse(math.isnan(out[0].value))

    # ---- 프로세스 감시 ----
    def test_프로세스_감시(self):
        import psutil
        from miniwatch.collectors import check_process
        mine = psutil.Process().name()
        got = {x.name: x.value for x in check_process(mine)}
        self.assertEqual(got["up"], 1.0)
        self.assertGreaterEqual(got["proc_count"], 1.0)
        gone = {x.name: x.value for x in check_process("no-such-process-xyz")}
        self.assertEqual((gone["up"], gone["proc_count"]), (0.0, 0.0))

    # ---- 로그 감시 ----
    def test_로그_감시(self):
        from miniwatch import collectors
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "app.log")
            with open(path, "w", encoding="utf-8") as f:
                f.write("ERROR 과거 오류\n")
            val = lambda: {x.name: x.value for x in collectors.check_log(path, "ERROR")}  # noqa: E731
            self.assertEqual(val(), {"log_readable": 1.0, "log_matches": 0.0})      # 첫 주기: 과거는 건너뜀
            with open(path, "a", encoding="utf-8") as f:
                f.write("INFO ok\nERROR 새 오류 1\nERROR 새 오류 2\nERROR 줄바꿈 아직 없음")
            self.assertEqual(val()["log_matches"], 2.0)                             # 미완성 마지막 줄은 보류
            with open(path, "a", encoding="utf-8") as f:
                f.write("\n")
            self.assertEqual(val()["log_matches"], 1.0)                             # 완성되면 정확히 한 번만
            self.assertEqual(val()["log_matches"], 0.0)
            with open(path, "w", encoding="utf-8") as f:                            # 회전(파일이 작아짐)
                f.write("ERROR 회전 후\n")
            self.assertEqual(val()["log_matches"], 1.0)
            os.remove(path)
            self.assertEqual(val(), {"log_readable": 0.0})                          # 파일 없음
            collectors._LOG_OFFSETS.pop(path, None)

    def test_프로세스와_로그가_자산에_등록된다(self):
        cfg = {"server": {"enabled": False}, "checks": [{"type": "process", "name": "nginx"},
                                                          {"type": "log", "path": "/var/log/a.log", "pattern": "ERR"}]}
        self.assertEqual([a[0] for a in list_assets(cfg)], ["proc:nginx", "log:/var/log/a.log"])

    # ---- 가용률(SLA) ----
    def test_가용률_계산(self):
        now = time.time()
        with tempfile.TemporaryDirectory() as d:
            st = Storage(os.path.join(d, "t.db"))
            # 10초 간격 10개: 정상 4, 다운 3(장애 1회), 정상 3 → 가용률 70%, 다운 구간 30초
            for i, v in enumerate([1, 1, 1, 1, 0, 0, 0, 1, 1, 1]):
                st.save_samples([Sample("tcp:a", "up", v)], ts=now - 100 + i * 10)
            st.save_samples([Sample("tcp:b", "up", 1)], ts=now - 5)
            st.save_samples([Sample("tcp:a", "latency_ms", 5)], ts=now - 5)   # up 가 아닌 지표는 무시
            a, b = st.availability(1)
            self.assertEqual((a["target"], a["samples"], a["down_samples"], a["incidents"]), ("tcp:a", 10, 3, 1))
            self.assertEqual(a["availability_pct"], 70.0)
            self.assertEqual(a["downtime_sec"], 30.0)
            self.assertEqual(a["mttr_sec"], 30.0)
            self.assertEqual((b["availability_pct"], b["incidents"], b["mttr_sec"]), (100.0, 0, None))
            self.assertEqual(st.availability(0.0001), [])                        # 범위 밖이면 비어 있음

    # ---- API: /api/sla, /metrics ----
    def test_sla_와_metrics_API(self):
        with tempfile.TemporaryDirectory() as d:
            st = Storage(os.path.join(d, "t.db"))
            st.save_samples([Sample("tcp:a", "up", 1), Sample('we"ird\\x', "cpu.percent", 2.5)])
            server = create_server(st, "127.0.0.1", 0)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            base = f"http://127.0.0.1:{server.server_address[1]}"
            try:
                with urllib.request.urlopen(base + "/api/sla?hours=1") as r:
                    self.assertEqual(json.load(r)[0]["availability_pct"], 100.0)
                for bad in ("0", "-1", "nan", "inf", "abc"):
                    with self.subTest(hours=bad):
                        with self.assertRaises(urllib.error.HTTPError) as e:
                            urllib.request.urlopen(base + f"/api/sla?hours={bad}")
                        self.assertEqual(e.exception.code, 400)
                        e.exception.close()
                with urllib.request.urlopen(base + "/metrics") as r:
                    self.assertTrue(r.headers["Content-Type"].startswith("text/plain"))
                    text = r.read().decode("utf-8")
                self.assertIn("# TYPE miniwatch_up gauge", text)
                self.assertIn('miniwatch_up{target="tcp:a"} 1.0', text)
                self.assertIn('miniwatch_cpu_percent{target="we\\"ird\\\\x"} 2.5', text)   # 지표 이름·라벨 이스케이프
            finally:
                server.shutdown()
                server.server_close()

    def test_metrics_도_인증_대상이다(self):
        with tempfile.TemporaryDirectory() as d:
            server = create_server(Storage(os.path.join(d, "t.db")), "127.0.0.1", 0, "u:p")
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                for path in ("/metrics", "/api/sla"):
                    with self.assertRaises(urllib.error.HTTPError) as e:
                        urllib.request.urlopen(f"http://127.0.0.1:{server.server_address[1]}{path}")
                    self.assertEqual(e.exception.code, 401)
                    e.exception.close()
            finally:
                server.shutdown()
                server.server_close()

    # ---- 셸 스크립트 인젝션 ----
    def test_server_check_는_인자로_명령을_실행하지_않는다(self):
        import shutil
        import subprocess
        bash = shutil.which("bash")
        if bash is None or "system32" in bash.lower():
            self.skipTest("사용할 수 있는 bash 가 없음")
        root = os.path.join(os.path.dirname(__file__), "..")
        with tempfile.TemporaryDirectory() as d:
            marker = os.path.join(d, "pwned")
            payload = f"127.0.0.1;touch {marker.replace(chr(92), '/')};#:80"
            subprocess.run([bash, os.path.join(root, "scripts", "linux", "server_check.sh"), "-p", payload],
                           capture_output=True, timeout=60, cwd=d)
            self.assertFalse(os.path.exists(marker), "주입된 명령이 실행되었다")


class 재검토_회귀테스트(unittest.TestCase):
    """두 번째 독립 검토(새로 받은 저장소를 직접 실행)에서 재현된 문제들이 다시 생기지 않는지 확인한다."""

    def test_http_비정상_응답도_up0으로_기록(self):
        """HTTP 가 아닌 응답(BadStatusLine)과 공백이 든 URL 도 예외 대신 up=0 이어야 한다(예전엔 표본이 통째로 사라졌다)."""
        srv = socket.socket(); srv.bind(("127.0.0.1", 0)); srv.listen(1)
        port = srv.getsockname()[1]

        def serve():
            c, _ = srv.accept(); c.recv(1024); c.sendall(b"garbage not http\r\n\r\n"); c.close()
        threading.Thread(target=serve, daemon=True).start()
        try:
            self.assertEqual({x.name: x.value for x in check_http(f"http://127.0.0.1:{port}/")}["up"], 0.0)
        finally:
            srv.close()
        self.assertEqual({x.name: x.value for x in check_http("http://127.0.0.1/a b")}["up"], 0.0)

    def test_tcp_잘못된_호스트명도_up0(self):
        """63자를 넘는 도메인 라벨은 UnicodeError 를 일으키지만 up=0 으로 기록되어야 한다."""
        self.assertEqual({x.name: x.value for x in check_tcp("a" * 70 + ".com", 80)}["up"], 0.0)

    def test_설정검증_추가_거부(self):
        """숫자 url/name/pattern, 무한대 expect_status, 같은 로그 파일 중복, 규칙 이름 중복, 잘못된 anomaly 형식을 시작 전에 거부한다."""
        from miniwatch.__main__ import validate_config
        bad = [
            {"checks": [{"type": "http", "url": 5}]},
            {"checks": [{"type": "process", "name": 5}]},
            {"checks": [{"type": "log", "path": "x.log", "pattern": 5}]},
            {"checks": [{"type": "http", "url": "http://a", "expect_status": float("inf")}]},
            {"checks": [{"type": "log", "path": "x.log", "pattern": "A"}, {"type": "log", "path": "x.log", "pattern": "B"}]},
            {"rules": [{"name": "r", "metric": "a", "op": ">", "threshold": 1}, {"name": "r", "metric": "b", "op": ">", "threshold": 1}]},
            {"rules": [{"name": "r", "metric": "a", "op": ">", "threshold": 1, "target_prefix": None}]},
            {"anomaly": "x"},
            {"anomaly": {"enabled": "false", "metrics": ["a"]}},
        ]
        for cfg in bad:
            with self.assertRaises((ValueError, TypeError), msg=str(cfg)):
                validate_config({"checks": [], "rules": [], **cfg} if "checks" not in cfg and "rules" not in cfg else cfg)

    def test_로그_교체와_재생성(self):
        """새 파일이 이전 위치보다 커도(회전) 처음부터 읽고, 사라졌다 다시 생긴 파일도 처음부터 읽으며, 잘못된 정규식은 위치를 옮기지 않는다."""
        from miniwatch import collectors
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "a.log")
            with open(path, "w") as f:
                f.write("a\n")
            collectors._LOG_OFFSETS.pop(path, None)
            collectors.check_log(path, "ERR")                      # 첫 주기: 과거 건너뜀
            os.replace(path, path + ".1")                          # 회전: 파일 교체
            with open(path, "w") as f:
                f.write("ERR 1\nERR 2\nERR 3\n")                  # 이전 위치(2)보다 큼
            self.assertEqual({x.name: x.value for x in collectors.check_log(path, "ERR")}["log_matches"], 3.0)
            os.remove(path)
            self.assertEqual({x.name: x.value for x in collectors.check_log(path, "ERR")}["log_readable"], 0.0)
            with open(path, "w") as f:
                f.write("ERR new\n")
            self.assertEqual({x.name: x.value for x in collectors.check_log(path, "ERR")}["log_matches"], 1.0)
            before = collectors._LOG_OFFSETS[path]
            with open(path, "a") as f:
                f.write("x\n")
            with self.assertRaises(Exception):
                collectors.check_log(path, "(")
            self.assertEqual(collectors._LOG_OFFSETS[path], before)

    def test_저장소_NaN_무한대_건너뛰고_보관정리(self):
        """NaN 이 섞여도 나머지 값은 저장되고 무한대는 저장되지 않으며, 보관기간이 지난 알림·점검 이력도 지워진다."""
        with tempfile.TemporaryDirectory() as d:
            st = Storage(os.path.join(d, "t.db"))
            st.save_samples([Sample("t", "a", math.nan), Sample("t", "b", 1.0), Sample("t", "c", math.inf)])
            self.assertEqual([m["name"] for m in st.latest()], ["b"])
            self.assertIn("age_sec", st.latest()[0])
            old = time.time() - 10 * 86400
            st.save_alert("r", "t", "FIRING", "info", "m", ts=old)
            st.save_inspections("run", [("i", "PASS", "d")], ts=old)
            st.purge_older_than(7)
            self.assertEqual(st.recent_alerts(), [])
            self.assertEqual(st.recent_inspections(), [])

    def test_가용률_진행중_장애는_복구시간에서_제외(self):
        """지금도 다운인 장애는 평균 복구 시간에 섞이지 않고, 다운타임은 지금까지로 센다."""
        with tempfile.TemporaryDirectory() as d:
            st = Storage(os.path.join(d, "t.db"))
            now = time.time()
            for i, v in enumerate([1, 0, 0, 1, 1, 0, 0]):   # 장애 2회: 앞의 것은 복구됨, 뒤의 것은 진행 중
                st.save_samples([Sample("x", "up", float(v))], ts=now - 70 + i * 10)
            r = st.availability(1)[0]
            self.assertEqual(r["incidents"], 2)
            self.assertEqual(r["mttr_sec"], 20.0)                # 복구된 장애 1건(20초)만
            self.assertGreater(r["downtime_sec"], 20.0)          # 진행 중인 장애가 더해졌다

    def test_웹_타임아웃_기본인증_대소문자(self):
        """핸들러에 소켓 타임아웃이 있고, 'basic'(소문자) 인증 방식도 받아들이며, 수집이 멈춘 값은 /metrics 에서 빠진다."""
        import base64
        with tempfile.TemporaryDirectory() as d:
            st = Storage(os.path.join(d, "t.db"))
            st.save_samples([Sample("old", "up", 1.0)], ts=time.time() - 3600)
            st.save_samples([Sample("new", "up", 1.0)])
            srv = create_server(st, port=0, auth="u:p")
            self.assertEqual(srv.RequestHandlerClass.timeout, 10)
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            try:
                url = f"http://127.0.0.1:{srv.server_address[1]}/metrics"
                tok = base64.b64encode(b"u:p").decode()
                req = urllib.request.Request(url, headers={"Authorization": "basic " + tok})
                text = urllib.request.urlopen(req, timeout=5).read().decode()
                self.assertIn('target="new"', text)
                self.assertNotIn('target="old"', text)
            finally:
                srv.shutdown(); srv.server_close()

    def test_알림저장_실패해도_나머지_이벤트_처리(self):
        """알림 한 건의 저장이 실패해도 수집 루프가 다음 이벤트·웹훅을 계속 처리한다(상태가 이미 바뀌어 다시 나오지 않으므로)."""
        from unittest import mock
        from miniwatch import __main__ as M
        calls = []

        class Boom(Storage):
            def save_alert(self, rule, *a, **k):
                calls.append(rule)
                if rule == "r1":
                    raise RuntimeError("db locked")
                super().save_alert(rule, *a, **k)

        with tempfile.TemporaryDirectory() as d:
            st = Boom(os.path.join(d, "t.db"))
            cfg = {"server": {"enabled": False}, "checks": [], "interval_sec": 1,
                   "rules": [{"name": "r1", "metric": "x", "op": ">", "threshold": 0, "for_count": 1},
                             {"name": "r2", "metric": "x", "op": ">", "threshold": 0, "for_count": 1}]}
            stop = threading.Event()
            fake = [Sample("t", "x", 5.0)]
            with mock.patch.object(M, "run_checks", side_effect=lambda c: (stop.set(), fake)[1]):
                M.collect_loop(cfg, st, stop)
            self.assertEqual(calls, ["r1", "r2"])
            self.assertEqual([a["rule"] for a in st.recent_alerts()], ["r2"])

    def test_서버점검_p_콜론없는_값은_형식오류(self):
        """-p 8000 처럼 콜론이 없는 값은 8000:8000 으로 잘못 해석하지 않고 형식 오류(FAIL)로 알린다."""
        import shutil
        import subprocess
        bash = shutil.which("bash")
        if bash is None or "system32" in bash.lower():
            self.skipTest("사용할 수 있는 bash 가 없음")
        root = os.path.join(os.path.dirname(__file__), "..")
        r = subprocess.run([bash, os.path.join(root, "scripts", "linux", "server_check.sh"), "-p", "8000"],
                           capture_output=True, timeout=60, encoding="utf-8", errors="replace")
        self.assertIn("형식 오류", r.stdout)

    def test_HEAD_요청은_헤더만_응답(self):
        """HEAD 는 GET 과 같은 상태코드·Content-Length 를 주되 본문은 비어 있어야 하고, 인증 규칙도 GET 과 같아야 한다."""
        import base64
        import http.client
        with tempfile.TemporaryDirectory() as d:
            st = Storage(os.path.join(d, "t.db"))
            st.save_samples([Sample("n", "up", 1.0)])
            srv = create_server(st, port=0, auth="u:p")
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            try:
                port = srv.server_address[1]
                tok = "Basic " + base64.b64encode(b"u:p").decode()

                def call(method, path, headers=None):
                    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                    c.request(method, path, headers=headers or {})
                    r = c.getresponse(); body = r.read()
                    out = (r.status, r.getheader("Content-Length"), body); c.close(); return out

                for path, hdr in [("/healthz", None), ("/api/latest", {"Authorization": tok}), ("/", {"Authorization": tok}),
                                  ("/metrics", {"Authorization": tok}), ("/nope", {"Authorization": tok})]:
                    g, h = call("GET", path, hdr), call("HEAD", path, hdr)
                    self.assertEqual((h[0], h[1]), (g[0], g[1]), path)   # 상태코드·길이가 GET 과 같다
                    self.assertEqual(h[2], b"", path)                    # 본문은 없다
                    self.assertGreater(len(g[2]), 0, path)
                self.assertEqual(call("HEAD", "/api/latest")[0], 401)    # 인증 없으면 HEAD 도 401
            finally:
                srv.shutdown(); srv.server_close()


class 완성도_보강테스트(unittest.TestCase):
    """점검 시간대 알림 억제, 추가 서버 지표, 동시 연결 제한."""

    def test_추가_서버_지표(self):
        """스왑 사용률(0~100)과 부팅 후 경과 시간(0 이상)이 함께 나온다(OS 가 값을 주지 않으면 그 지표만 빠질 수 있다)."""
        got = {s.name: s.value for s in collect_server()}
        self.assertTrue({"cpu_percent", "mem_percent", "disk_percent"} <= set(got))
        if "swap_percent" in got:
            self.assertTrue(0 <= got["swap_percent"] <= 100)
        self.assertGreater(got.get("uptime_sec", 1.0), 0)

    def test_점검_시간대_설정_검증(self):
        """형식·키·순서가 틀린 maintenance 는 시작 전에 거부하고, 올바른 것은 epoch 초로 바뀐다."""
        from miniwatch.alerts import maintenance_from_config
        for bad in ([{"start": "2026-12-20 02:00"}], [{"start": "x", "end": "y"}], "x",
                    [{"start": "2026-12-20 04:00", "end": "2026-12-20 02:00"}],
                    [{"start": "2026-12-20 02:00", "end": "2026-12-20 04:00", "oops": 1}],
                    [{"start": "2026-12-20 02:00", "end": "2026-12-20 04:00", "target_prefix": 5}]):
            with self.assertRaises(ValueError, msg=str(bad)):
                maintenance_from_config({"maintenance": bad})
        w = maintenance_from_config({"maintenance": [{"start": "2026-12-20 02:00", "end": "2026-12-20 04:00", "target_prefix": "tcp:"}]})[0]
        mid = (w.start + w.end) / 2
        self.assertTrue(w.covers("tcp:a:1", mid))
        self.assertFalse(w.covers("http:x", mid))          # 접두사가 다르면 적용 안 됨
        self.assertFalse(w.covers("tcp:a:1", w.end))       # 끝 시각은 포함하지 않음
        self.assertFalse(w.covers("tcp:a:1", w.start - 1))

    def test_점검_중에는_알림_없고_끝난_뒤_재개(self):
        """점검 시간대 안의 장애는 알림을 내지 않고, 점검이 끝난 뒤에도 장애가 이어지면 그때 FIRING 이 난다. 저장은 계속된다."""
        from unittest import mock
        from miniwatch import __main__ as M
        now = time.time()
        fmt = lambda t: time.strftime("%Y-%m-%d %H:%M", time.localtime(t))  # noqa: E731
        with tempfile.TemporaryDirectory() as d:
            st = Storage(os.path.join(d, "t.db"))
            cfg = {"server": {"enabled": False}, "checks": [], "interval_sec": 1,
                   "maintenance": [{"start": fmt(now - 600), "end": fmt(now + 600), "target_prefix": "tcp:"}],
                   "rules": [{"name": "down", "metric": "up", "op": "==", "threshold": 0, "for_count": 1}]}
            stop = threading.Event()
            n = {"c": 0}

            def fake(c):
                n["c"] += 1
                if n["c"] >= 2:
                    stop.set()
                return [Sample("tcp:a:1", "up", 0.0), Sample("http:b", "up", 0.0)]
            with mock.patch.object(M, "run_checks", side_effect=fake):
                M.collect_loop(cfg, st, stop)
            self.assertEqual([a["target"] for a in st.recent_alerts()], ["http:b"])      # tcp: 는 억제, http 는 정상 알림
            self.assertEqual(len([m for m in st.latest() if m["target"] == "tcp:a:1"]), 1)  # 하지만 측정값은 저장됨

    def test_동시_연결_상한(self):
        """상한만큼 연결이 열려 있으면 다음 접속은 503, 연결을 닫으면 다시 정상 처리된다."""
        import http.client
        with tempfile.TemporaryDirectory() as d:
            srv = create_server(Storage(os.path.join(d, "t.db")), port=0, max_connections=2)
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            port = srv.server_address[1]
            idle = []
            try:
                for _ in range(2):
                    idle.append(socket.create_connection(("127.0.0.1", port)))   # 요청을 보내지 않고 연결만 잡고 있는다
                time.sleep(0.5)
                c = http.client.HTTPConnection("127.0.0.1", port, timeout=5); c.request("GET", "/healthz")
                self.assertEqual(c.getresponse().status, 503)
                for s_ in idle:
                    s_.close()
                time.sleep(0.5)
                c = http.client.HTTPConnection("127.0.0.1", port, timeout=5); c.request("GET", "/healthz")
                self.assertEqual(c.getresponse().status, 200)
            finally:
                for s_ in idle:
                    s_.close()
                srv.shutdown(); srv.server_close()
            with self.assertRaises(ValueError):
                create_server(Storage(os.path.join(d, "u.db")), port=0, max_connections=0)


class ConfigRobustnessTest(unittest.TestCase):
    """중복 점검 항목·최상위가 객체가 아닌 설정을 시작 전에 거부하는지 확인한다."""

    def test_duplicate_check_rejected(self):
        from miniwatch.collectors import validate_checks
        c = {"type": "tcp", "host": "127.0.0.1", "port": 1}
        with self.assertRaises(ValueError):
            validate_checks({"checks": [c, dict(c)]})
        with self.assertRaises(ValueError):
            validate_checks({"checks": [{"type": "http", "url": "http://a/"}, {"type": "http", "url": "http://a/"}]})
        validate_checks({"checks": [c, {"type": "tcp", "host": "127.0.0.1", "port": 2}]})  # 대상이 다르면 허용

    def test_non_object_config_rejected(self):
        from miniwatch.collectors import validate_checks
        with self.assertRaises(ValueError):
            validate_checks([1])

    def test_precheck_bad_http_url_no_crash(self):
        import subprocess, sys, tempfile, json as _j
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        for cfg in ({"checks": [{"type": "http", "url": "http://localhost:abc/x"}]}, [1]):
            with tempfile.TemporaryDirectory() as d:
                p = os.path.join(d, "c.json")
                with open(p, "w", encoding="utf-8") as f:
                    _j.dump(cfg, f)
                r = subprocess.run([sys.executable, os.path.join(root, "scripts", "precheck.py"), "--config", p, "--port", "59871"],
                                   capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=root,
                                   env={**os.environ, "PYTHONIOENCODING": "utf-8"})
                self.assertNotIn("Traceback", r.stderr)
                self.assertIn("요약:", r.stdout)

    def test_도움말_cp949_콘솔에서도_출력(self):
        """--help 문구에 cp949 로 못 쓰는 문자(긴 줄표 등)가 있으면 한국어 Windows 콘솔에서 죽는다. 두 진입점 모두 확인."""
        import subprocess, sys
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        for cmd in ([sys.executable, os.path.join(root, "scripts", "precheck.py"), "--help"],
                    [sys.executable, "-m", "miniwatch", "--help"]):
            r = subprocess.run(cmd, capture_output=True, cwd=root, env={**os.environ, "PYTHONIOENCODING": "cp949"})
            self.assertEqual(r.returncode, 0, r.stderr.decode("utf-8", "replace"))

    def test_점검시간대_전후_위반이_이어붙지_않고_BOM_설정도_읽는다(self):
        """점검 시간대로 평가에서 빠진 대상은 연속 횟수가 0 으로 돌아가고, BOM 이 붙은 config.json 도 읽힌다."""
        import json, subprocess, sys
        eng = AlertEngine([Rule("hc", "cpu_percent", ">", 85, for_count=3)])
        hot = [Sample("local", "cpu_percent", 90.0)]
        self.assertEqual(eng.evaluate(hot) + eng.evaluate(hot), [])        # 2회 위반
        eng.reset_streaks({"local"})                                          # 점검 시간대에 들어감
        self.assertEqual(eng.evaluate(hot), [])                               # 끝난 뒤 1번 위반 -> 아직 알리면 안 됨
        self.assertEqual(eng.evaluate(hot), [])
        self.assertEqual(len(eng.evaluate(hot)), 1)                           # 끝난 뒤 3회 연속이 되어야 FIRING
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "bom.json")
            with open(p, "w", encoding="utf-8-sig") as f:
                json.dump({"interval_sec": 60, "checks": [], "rules": []}, f)
            r = subprocess.run([sys.executable, os.path.join(root, "scripts", "precheck.py"), "--config", p, "--port", "59872"],
                               capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=root,
                               env={**os.environ, "PYTHONIOENCODING": "utf-8"})
            self.assertNotIn("읽기 실패", r.stdout)
            self.assertNotIn("Traceback", r.stderr)

    def test_표본이_하나뿐이어도_진행중_장애_시간이_계산된다(self):
        with tempfile.TemporaryDirectory() as d:
            st = Storage(os.path.join(d, "t.db"))
            st.save_samples([Sample("tcp:x", "up", 0.0)], ts=time.time() - 5)
            row = st.availability(1)[0]
            self.assertGreater(row["downtime_sec"], 0)
            self.assertEqual(row["incidents"], 1)

    def test_demo_service_도움말과_잘못된_인자(self):
        import subprocess, sys
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        script = os.path.join(root, "scripts", "demo_service.py")
        r = subprocess.run([sys.executable, script, "--help"], capture_output=True, cwd=root, timeout=20)
        self.assertEqual(r.returncode, 0)
        r = subprocess.run([sys.executable, script, "abc"], capture_output=True, cwd=root, timeout=20)
        self.assertNotEqual(r.returncode, 0)
        self.assertNotIn(b"Traceback", r.stderr)
