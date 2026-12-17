"""장애 재현용 가짜 서비스.

[이 파일이 하는 일] 127.0.0.1:8080 에서 간단한 웹 서비스를 켰다 껐다 반복해서, 모니터링이 "장애 발생 → 복구"를
  제대로 알아채는지 눈으로 확인할 수 있게 한다. (실제 서비스 대신 쓰는 "연습용 표적")
[입력] 명령행 인자(정상 유지 초, 중단 유지 초)  [출력] 127.0.0.1:8080 의 HTTP 서비스 on/off
[연결] config.json 의 8080 TCP/HTTP 점검 대상, docs/RUNBOOK.md 시나리오 A
 모니터링 대상(127.0.0.1:8080)을 흉내 낸다.

사용법:  python scripts/demo_service.py [UP 유지 초] [DOWN 유지 초]
  - 기본: 40초 동작 → 40초 중단 → 반복.  중단 구간에서 service-down 알림(FIRING),
    재기동 시 RESOLVED 가 대시보드에 남는지 눈으로 확인할 수 있다.
  - /healthz 는 200 을 응답한다.
    (실제로는 어떤 경로로 요청해도 200 "ok" 를 돌려준다. 아래 Handler 참고.)
"""
import http.server  # 표준 라이브러리 웹 서버. 별도 설치 없이 간단한 HTTP 서비스를 만들 수 있다.
import sys  # 명령행 인자(sys.argv)를 읽기 위한 모듈
import threading  # 서버를 별도 스레드에서 돌려 메인 흐름이 시간(sleep)을 셀 수 있게 하려고 사용
import time  # sleep(대기)용

# sys.argv = 실행할 때 입력한 단어 목록. [0]=스크립트 이름, [1]=첫 번째 인자, [2]=두 번째 인자.
# "A if 조건 else B" 한 줄 표현으로 "인자가 있으면 그 값, 없으면 기본값"을 고른다.
# 기본 40초/40초: 알림 발생(2회 연속×10초 주기=약 20초)과 복구를 한 사이클 안에 볼 수 있는 길이
_USAGE = "사용법: python scripts/demo_service.py [정상 초=40] [중단 초=40]   (127.0.0.1:8080 에서 정상/중단을 반복하는 가짜 서비스)"
if any(a in ("-h", "--help") for a in sys.argv[1:]):
    print(_USAGE)
    sys.exit(0)
try:
    UP_SEC = float(sys.argv[1]) if len(sys.argv) > 1 else 40
    DOWN_SEC = float(sys.argv[2]) if len(sys.argv) > 2 else 40
except ValueError:
    sys.exit("숫자를 입력하세요. " + _USAGE)


class Handler(http.server.BaseHTTPRequestHandler):
    """들어온 요청 하나를 처리하는 클래스. 어떤 요청이든 "ok" 만 돌려주는 최소 서비스."""

    def do_GET(self):  # noqa: N802
        """GET 요청이 오면 호출된다. 200(성공) 상태와 본문 b"ok" 를 보낸다(b"..." = 바이트 문자열)."""
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"ok")

    def log_message(self, *args):
        """접속 로그 출력을 끈다(*args = 인자를 몇 개든 받겠다는 뜻). 콘솔에 [demo] 메시지만 보이게 하려는 용도."""
        pass


# 무한 반복: (서버 켜기 → UP_SEC 초 대기 → 서버 끄기 → DOWN_SEC 초 대기) 를 계속한다. Ctrl+C 로 종료.
while True:
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 8080), Handler)
    # serve_forever 는 끝나지 않는 함수라 스레드로 돌린다. daemon=True 는 프로그램 종료 시 같이 정리되게 한다.
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    print(f"[demo] 서비스 UP ({UP_SEC:.0f}s)", flush=True)  # flush=True: 출력을 버퍼에 쌓지 말고 즉시 화면에 보냄
    time.sleep(UP_SEC)
    srv.shutdown()  # serve_forever 루프를 멈춘다
    srv.server_close()  # 포트를 실제로 닫아야 TCP 점검이 실패한다
    print(f"[demo] 서비스 DOWN ({DOWN_SEC:.0f}s)", flush=True)
    time.sleep(DOWN_SEC)
