"""자동 테스트(총 11개). [입력] 없음(자체 임시 서버/DB 사용) [출력] unittest 결과
[연결] miniwatch 의 alerts/collectors/storage/webapp 전부. 포트는 OS 배정으로 충돌을 피하고,
임시 DB 는 테스트 후 삭제되어 실제 miniwatch.db 에 영향이 없다.
자동 테스트. 실행: python -m unittest discover -s tests -v

- 알림 엔진: 연속 위반 / 중복 억제 / 복구 / 대상 필터
- 수집기: 실제 로컬 TCP·HTTP 서버를 띄워 UP/DOWN 을 진짜로 확인 (모킹 최소화)
- 통합: 서비스 중단 → FIRING → 재기동 → RESOLVED 전체 흐름
- 웹 API: 저장된 데이터가 JSON 으로 나오는지
"""
import http.server
import json
import os
import socket
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

from miniwatch.alerts import AlertEngine, Rule
from miniwatch.collectors import Sample, check_http, check_tcp, collect_server, list_assets
from miniwatch.storage import Storage
from miniwatch.webapp import create_server


def free_port() -> int:
    """OS 가 비어 있는 포트를 골라 주게 하여 테스트 간 포트 충돌을 피한다."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class AlertEngineTest(unittest.TestCase):
    def setUp(self):
        self.engine = AlertEngine([Rule("high-cpu", "cpu_percent", ">", 80, for_count=3)])

    def feed(self, v):
        return self.engine.evaluate([Sample("local", "cpu_percent", v)])

    def test_연속_3회_미만이면_발생하지_않는다(self):
        self.assertEqual(self.feed(90), [])
        self.assertEqual(self.feed(90), [])
        self.assertEqual(self.feed(10), [])      # 끊기면 카운트 초기화
        self.assertEqual(self.feed(90), [])
        self.assertEqual(self.feed(90), [])

    def test_발생은_한번만_복구는_한번만(self):
        self.feed(90)
        self.feed(90)
        ev = self.feed(90)
        self.assertEqual([e.state for e in ev], ["FIRING"])
        self.assertEqual(self.feed(95), [])      # 계속 위반해도 중복 알림 없음
        ev = self.feed(10)
        self.assertEqual([e.state for e in ev], ["RESOLVED"])
        self.assertEqual(self.feed(10), [])

    def test_대상_접두사_필터(self):
        eng = AlertEngine([Rule("tcp-down", "up", "==", 0, for_count=1, target_prefix="tcp:")])
        ev = eng.evaluate([Sample("http:x", "up", 0), Sample("tcp:a:1", "up", 0)])
        self.assertEqual([e.target for e in ev], ["tcp:a:1"])

    def test_지표가_사라지면_유령_알림을_해제한다(self):
        """대상이 다운돼 latency 지표가 없어져도 slow 알림이 FIRING 으로 남으면 안 된다."""
        eng = AlertEngine([Rule("slow", "latency_ms", ">", 500, for_count=1)])
        t = "tcp:a:1"
        self.assertEqual([e.state for e in eng.evaluate([Sample(t, "up", 1), Sample(t, "latency_ms", 900)])], ["FIRING"])
        ev = eng.evaluate([Sample(t, "up", 0)])          # 다운: latency 없음
        self.assertEqual([e.state for e in ev], ["RESOLVED"])
        self.assertEqual(eng.evaluate([Sample(t, "up", 0)]), [])   # 중복 해제 없음

    def test_허용되지_않은_연산자는_거부(self):
        with self.assertRaises(ValueError):
            AlertEngine([Rule("x", "up", "__import__", 0)])


class CollectorTest(unittest.TestCase):
    def test_서버_지표는_0에서_100_사이(self):
        for s in collect_server():
            self.assertTrue(0 <= s.value <= 100, s)

    def test_tcp_열림과_닫힘(self):
        srv = socket.socket()
        srv.bind(("127.0.0.1", 0))
        srv.listen()
        port = srv.getsockname()[1]
        up = {s.name: s.value for s in check_tcp("127.0.0.1", port)}
        self.assertEqual(up["up"], 1.0)
        self.assertIn("latency_ms", up)
        srv.close()
        down = {s.name: s.value for s in check_tcp("127.0.0.1", port, timeout=1)}
        self.assertEqual(down["up"], 0.0)

    def test_http_상태코드(self):
        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200 if self.path == "/ok" else 500)
                self.end_headers()

            def log_message(self, *a):
                pass

        srv = http.server.HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{srv.server_port}"
        try:
            ok = {s.name: s.value for s in check_http(base + "/ok")}
            bad = {s.name: s.value for s in check_http(base + "/boom")}
        finally:
            srv.shutdown()
            srv.server_close()
        self.assertEqual(ok["up"], 1.0)
        self.assertEqual((bad["up"], bad["http_status"]), (0.0, 500.0))

    def test_http_이외_스킴은_거부(self):
        self.assertEqual({s.name: s.value for s in check_http("file:///etc/passwd")}["up"], 0.0)


class AssetTest(unittest.TestCase):
    def test_설정에서_자산_목록_생성(self):
        cfg = {"checks": [{"type": "tcp", "host": "h", "port": 1}, {"type": "dns", "host": "d"}]}
        self.assertEqual([a[0] for a in list_assets(cfg)], ["local", "tcp:h:1", "dns:d"])


class IntegrationTest(unittest.TestCase):
    def test_서비스_중단과_복구_흐름(self):
        """포트 닫힘 2회 연속 → FIRING → 다시 열림 → RESOLVED"""
        engine = AlertEngine([Rule("service-down", "up", "==", 0, for_count=2, severity="critical")])
        port = free_port()

        def tick():
            return engine.evaluate(check_tcp("127.0.0.1", port, timeout=1))

        self.assertEqual(tick(), [])                         # 1회 → 보류
        ev = tick()                                           # 2회 연속 → FIRING
        self.assertEqual([e.state for e in ev], ["FIRING"])
        srv = socket.socket()
        srv.bind(("127.0.0.1", port))
        srv.listen()
        try:
            ev = tick()
            self.assertEqual([e.state for e in ev], ["RESOLVED"])
        finally:
            srv.close()


class WebApiTest(unittest.TestCase):
    def test_api_응답(self):
        with tempfile.TemporaryDirectory() as d:
            st = Storage(os.path.join(d, "t.db"))
            st.save_samples([Sample("local", "cpu_percent", 12.5)])
            st.save_alert("r", "local", "FIRING", "warning", "msg")
            server = create_server(st, "127.0.0.1", 0)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            base = f"http://127.0.0.1:{server.server_address[1]}"
            try:
                def get(p):
                    return json.load(urllib.request.urlopen(base + p))

                self.assertEqual(get("/api/latest")[0]["value"], 12.5)
                self.assertEqual(get("/api/alerts")[0]["state"], "FIRING")
                self.assertEqual(len(get("/api/series?target=local&name=cpu_percent")), 1)
                st.sync_assets([("local", "server", "x")])
                st.sync_assets([("local", "server", "y")])   # 재등록해도 중복되지 않고 설명만 갱신
                st.save_inspections("r1", [("Python 버전", "PASS", "3.14")])
                self.assertEqual([a["description"] for a in get("/api/assets")], ["y"])
                self.assertEqual(get("/api/inspections")[0]["level"], "PASS")
                with self.assertRaises(urllib.error.HTTPError) as cm:
                    urllib.request.urlopen(base + "/api/series")   # 필수 파라미터 누락
                self.assertEqual(cm.exception.code, 400)
                with self.assertRaises(urllib.error.HTTPError) as cm:
                    urllib.request.urlopen(base + "/../../etc/passwd")
                self.assertEqual(cm.exception.code, 404)
                self.assertIn(b"mini-watchall", urllib.request.urlopen(base + "/").read())
            finally:
                server.shutdown()
                server.server_close()


if __name__ == "__main__":
    unittest.main()
