"""장애 재현 도구 (runbook 실습용). 실제 PC 에 부담을 주므로 반드시 짧게 쓸 것.

[이 파일이 하는 일] 일부러 CPU 과부하 / 느린 응답 / 서비스 중단 상황을 만들어, 모니터링 알림이 실제로
  울리는지 연습(장애 대응 훈련)할 수 있게 한다.
[입력] 명령행 인자 2개(모드, 지속 시간 초)  [출력] 콘솔 메시지와 시스템 부하/127.0.0.1:8080 서비스

  python scripts/fault_inject.py cpu  [초=60]   CPU 전 코어를 100% 가까이 사용
  python scripts/fault_inject.py slow [초=60]   127.0.0.1:8080 이 응답을 1초씩 늦게 주는 서비스
  python scripts/fault_inject.py down           아무것도 안 함(8080 닫힘) — 서비스 중단 상태 재현

Ctrl+C 또는 지정한 시간이 지나면 자동 종료된다.
(모드를 잘못 주면 맨 아래 sys.exit(__doc__) 가 이 사용법 설명 자체를 출력하고 종료한다.)
"""
import http.server  # 표준 라이브러리 웹 서버. 느린 응답을 하는 가짜 서비스를 만들 때 사용
import multiprocessing  # 여러 "프로세스"(독립된 프로그램 실행 단위)를 만들어 CPU 코어를 동시에 점유하려고 사용
import os  # os.cpu_count() 로 CPU 코어 수를 알아내기 위함
import sys  # 명령행 인자(sys.argv)와 종료(sys.exit) 사용
import time  # 현재 시각 비교와 sleep(지연) 용

# sys.argv: [0]=스크립트 이름, [1]=모드(cpu/slow/down), [2]=지속 시간(초). 없으면 기본값("" / 60초).
# 60초 기본값: 알림이 FIRING 으로 바뀌려면 연속 위반이 필요하므로(3회×10초) 그보다 넉넉한 시간
mode = sys.argv[1] if len(sys.argv) > 1 else ""
secs = float(sys.argv[2]) if len(sys.argv) > 2 else 60


def burn(deadline: float) -> None:
    """deadline(종료 시각, epoch 초) 이 될 때까지 아무것도 안 하는 반복문으로 CPU 한 코어를 100% 점유한다."""
    while time.time() < deadline:
        pass  # 의미 없는 반복으로 CPU 를 점유


class SlowHandler(http.server.BaseHTTPRequestHandler):
    """요청에 일부러 1초 늦게 응답하는 핸들러(응답 지연 장애 재현)."""

    def do_GET(self):  # noqa: N802
        # 1초 지연: slow-response 임계치(500ms)의 2배라 3회 연속 시 확실히 위반되고, 점검 timeout(3초)보다는 짧아 "지연"으로 측정된다
        time.sleep(1.0)
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"ok")

    def log_message(self, *a):
        """접속 로그를 출력하지 않는다(기본은 콘솔에 요청마다 출력)."""
        pass


# 이 파일을 직접 실행했을 때만 아래를 수행한다. multiprocessing 은 Windows 에서 이 파일을 다시 import 하므로
# 이 가드가 없으면 자식 프로세스가 또 자식을 만드는 무한 증식이 일어난다(필수 관용구).
if __name__ == "__main__":
    deadline = time.time() + secs
    if mode == "cpu":
        # 코어 수만큼 프로세스: 파이썬은 GIL 때문에 스레드로는 CPU 전체를 못 채우므로 프로세스를 쓴다
        # (GIL = 한 시점에 한 스레드만 파이썬 코드를 실행하게 하는 잠금. 프로세스는 각자 GIL 이 있어 병렬로 돈다)
        # os.cpu_count() 가 None 을 돌려주는 드문 경우를 대비해 "or 2" 로 최소 2개를 보장한다.
        procs = [multiprocessing.Process(target=burn, args=(deadline,)) for _ in range(os.cpu_count() or 2)]
        [p.start() for p in procs]  # 리스트 컴프리헨션을 "각 원소에 대해 함수 호출" 용도로 쓴 간단 표현(결과는 버림)
        print(f"[inject] CPU 부하 {secs:.0f}초")
        [p.join() for p in procs]  # join = 해당 프로세스가 끝날 때까지 기다린다
    elif mode == "slow":
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 8080), SlowHandler)
        # timeout 0.5초: handle_request() 가 요청을 최대 0.5초만 기다리고 돌아와 아래 while 이 종료 시각을 자주 확인하게 한다
        srv.timeout = 0.5
        print(f"[inject] 느린 서비스 {secs:.0f}초")
        while time.time() < deadline:
            srv.handle_request()  # 요청 1건 처리(없으면 timeout 후 반환)
        srv.server_close()
    elif mode == "down":
        print("[inject] 8080 닫힘 상태(아무 서비스도 띄우지 않음)")
    else:
        sys.exit(__doc__)  # 문자열을 넘기면 그 내용을 오류 출력(stderr)에 쓰고 종료코드 1 로 끝난다
