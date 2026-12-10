"""장애 재현용 가짜 서비스.

[입력] 명령행 인자(정상 유지 초, 중단 유지 초)  [출력] 127.0.0.1:8080 의 HTTP 서비스 on/off
[연결] config.json 의 8080 TCP/HTTP 점검 대상, docs/RUNBOOK.md 시나리오 A
 모니터링 대상(127.0.0.1:8080)을 흉내 낸다.

사용법:  python scripts/demo_service.py [UP 유지 초] [DOWN 유지 초]
  - 기본: 40초 동작 → 40초 중단 → 반복.  중단 구간에서 service-down 알림(FIRING),
    재기동 시 RESOLVED 가 대시보드에 남는지 눈으로 확인할 수 있다.
  - /healthz 는 200 을 응답한다.
"""
import http.server
import sys
import threading
import time

# 기본 40초/40초: 알림 발생(2회 연속×10초 주기=약 20초)과 복구를 한 사이클 안에 볼 수 있는 길이
UP_SEC = float(sys.argv[1]) if len(sys.argv) > 1 else 40
DOWN_SEC = float(sys.argv[2]) if len(sys.argv) > 2 else 40


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"ok")

    def log_message(self, *args):
        pass


while True:
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 8080), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    print(f"[demo] 서비스 UP ({UP_SEC:.0f}s)", flush=True)
    time.sleep(UP_SEC)
    srv.shutdown()
    srv.server_close()  # 포트를 실제로 닫아야 TCP 점검이 실패한다
    print(f"[demo] 서비스 DOWN ({DOWN_SEC:.0f}s)", flush=True)
    time.sleep(DOWN_SEC)
