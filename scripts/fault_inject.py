"""장애 재현 도구 (runbook 실습용). 실제 PC 에 부담을 주므로 반드시 짧게 쓸 것.

  python scripts/fault_inject.py cpu  [초=60]   CPU 전 코어를 100% 가까이 사용
  python scripts/fault_inject.py slow [초=60]   127.0.0.1:8080 이 응답을 1초씩 늦게 주는 서비스
  python scripts/fault_inject.py down           아무것도 안 함(8080 닫힘) — 서비스 중단 상태 재현

Ctrl+C 또는 지정한 시간이 지나면 자동 종료된다.
"""
import http.server
import multiprocessing
import os
import sys
import time

mode = sys.argv[1] if len(sys.argv) > 1 else ""
secs = float(sys.argv[2]) if len(sys.argv) > 2 else 60


def burn(deadline: float) -> None:
    while time.time() < deadline:
        pass  # 의미 없는 반복으로 CPU 를 점유


class SlowHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        # 1초 지연: slow-response 임계치(500ms)의 2배라 3회 연속 시 확실히 위반되고, 점검 timeout(3초)보다는 짧아 "지연"으로 측정된다
        time.sleep(1.0)
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"ok")

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    deadline = time.time() + secs
    if mode == "cpu":
        # 코어 수만큼 프로세스: 파이썬은 GIL 때문에 스레드로는 CPU 전체를 못 채우므로 프로세스를 쓴다
        procs = [multiprocessing.Process(target=burn, args=(deadline,)) for _ in range(os.cpu_count() or 2)]
        [p.start() for p in procs]
        print(f"[inject] CPU 부하 {secs:.0f}초")
        [p.join() for p in procs]
    elif mode == "slow":
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 8080), SlowHandler)
        srv.timeout = 0.5
        print(f"[inject] 느린 서비스 {secs:.0f}초")
        while time.time() < deadline:
            srv.handle_request()
        srv.server_close()
    elif mode == "down":
        print("[inject] 8080 닫힘 상태(아무 서비스도 띄우지 않음)")
    else:
        sys.exit(__doc__)
