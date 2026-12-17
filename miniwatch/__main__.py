"""실행 진입점.  python -m miniwatch --config config.json

[이 파일이 하는 일] 설정을 읽고, 수집 스레드와 웹 서버를 함께 띄운다. Ctrl+C 로 종료한다.
[입력] 명령행 옵션(--config/--db/--host/--port), 환경변수 MINIWATCH_WEBHOOK_URL(선택, 비밀값), MINIWATCH_AUTH(선택, "아이디:비밀번호")
[출력] SQLite 파일(--db), 콘솔 로그(알림 발생/복구), 웹 대시보드
[연결되는 파일] collectors.py → storage.py → alerts.py 순서로 호출, webapp.py 로 서비스

구성: [수집 스레드] --저장--> SQLite <--조회-- [웹 서버(메인 스레드)]
수집 스레드는 매 주기마다: 점검 수행 → 저장 → 알림 평가 → 이벤트 기록/통지.

[초보자를 위한 메모]
- "python -m miniwatch" 는 miniwatch 폴더(패키지)의 이 __main__.py 를 실행하라는 뜻이다.
  파일 하나를 직접 실행(python 파일.py)하는 것과 달리, 패키지 안의 "from .alerts import ..."
  같은 상대 import(점으로 시작하는 import)가 정상 동작한다.
- config.json 은 JSON 이라 주석을 쓸 수 없으므로 여기서 설명한다. 주요 키는 다음과 같다.
    interval_sec   : 수집 주기(초). 아래 collect_loop 에서 읽는다(기본 10).
    retention_days : 측정값 보관 일수(기본 7). 오래된 데이터를 지워 DB 가 무한히 커지는 것을 막는다.
    server.enabled : 이 PC 의 CPU/메모리/디스크를 측정할지 여부(collectors.run_checks 가 읽는다).
    checks         : TCP/HTTP/DNS 점검 대상 목록(collectors.py 참고).
    rules          : 알림 규칙 목록(alerts.py 의 Rule 필드와 이름이 같다).
"""
# "from __future__ import annotations" = 타입 힌트(예: dict, Storage)를 실행 시점에 바로 해석하지 않고
# 문자열처럼 미뤄 두는 기능. 오래된 파이썬에서도 최신 힌트 문법을 쓰고, 클래스 간 순환 참조 오류를 피하게 해 준다.
from __future__ import annotations

import argparse  # 명령행 옵션(--config 등)을 해석하는 표준 모듈. 사용자가 실행할 때 값을 바꿀 수 있게 한다.
import json  # config.json 같은 JSON 텍스트를 파이썬 dict/list 로 바꾸는 모듈. 설정 파일 읽기에 쓴다.
import logging  # print 보다 체계적인 로그 모듈. 시각·수준(INFO/WARNING)을 붙여 운영 중 상황을 기록한다.
import math  # NaN/무한대 설정값을 거부해 비교·대기 계산이 예측 불가능해지는 것을 막는다.
import os  # 운영체제 기능 모듈. 여기서는 환경변수(MINIWATCH_WEBHOOK_URL)를 읽는 데 쓴다.
import threading  # 스레드 = 한 프로그램 안에서 동시에 도는 작업 흐름. 수집 루프와 웹 서버를 동시에 돌리려고 쓴다.
import time  # 시스템 시각과 독립적인 경과 시간(time.monotonic)을 계산해 수집 간격을 맞춘다.

from .alerts import AlertEngine, maintenance_from_config, rules_from_config, send_webhook  # 알림 규칙 평가·웹훅 전송
from .anomaly import detector_from_config  # 통계 기반 이상 탐지(선택, config 의 anomaly)
from .collectors import list_assets, run_checks, validate_checks  # 감시 대상 목록 생성, 점검 1회 수행
from .storage import Storage  # SQLite 저장소
from .webapp import create_server  # 웹 대시보드/API 서버 생성

# 이름이 "miniwatch" 인 로거. 같은 이름으로 어디서든 불러 쓰면 같은 설정(형식·수준)을 공유한다.
log = logging.getLogger("miniwatch")


def runtime_settings(config: dict) -> tuple[float, float]:
    """실행에 필요한 주기와 보관 기간을 읽고, 안전한 양수 실수인지 확인한다.

    잘못된 수집 주기(0·음수)는 CPU 를 계속 쓰는 바쁜 반복을 만들 수 있고,
    잘못된 보관 기간은 모든 이력을 지우거나 정리 작업을 실패시킬 수 있다.
    bool 은 파이썬에서 숫자의 하위 타입이므로 True/False 도 별도로 거부한다.
    """
    if not isinstance(config, dict):
        raise ValueError("설정 파일 최상위 값은 JSON 객체여야 합니다.")

    def positive_finite(key: str, default: float) -> float:
        raw = config.get(key, default)
        if isinstance(raw, bool):
            raise ValueError(f"{key} 값은 0보다 큰 유한한 숫자여야 합니다.")
        try:
            value = float(raw)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{key} 값은 0보다 큰 유한한 숫자여야 합니다.") from exc
        if not math.isfinite(value) or value <= 0:
            raise ValueError(f"{key} 값은 0보다 큰 유한한 숫자여야 합니다.")
        return value

    return positive_finite("interval_sec", 10), positive_finite("retention_days", 7)


def validate_config(config: dict) -> None:
    """실행 전에 설정 전체를 검사한다. 하나라도 잘못되면 ValueError(또는 TypeError)로 알린다.

    이전에는 규칙·이상 탐지 설정 오류가 수집 스레드 안에서 터져, 수집은 조용히 멈췄는데 대시보드와 /healthz 는
    정상으로 보이는 문제가 있었다(감사에서 재현). 이제 main() 이 스레드를 띄우기 전에 이 함수를 먼저 호출한다.
    """
    runtime_settings(config)
    validate_checks(config)
    AlertEngine(rules_from_config(config))   # 규칙 이름 오타(TypeError)·연산자·for_count 검사
    detector_from_config(config)             # anomaly 설정 검사
    maintenance_from_config(config)          # 점검 시간대(maintenance) 형식 검사


def collect_loop(  # 수집 주기를 도는 본체. daemon 스레드라 메인이 끝나면 함께 종료된다
    config: dict, storage: Storage, stop: threading.Event) -> None:
    """주기적으로 점검 → 저장 → 알림 평가를 반복한다. stop 이 켜지면 끝난다.

    config  : config.json 을 읽은 dict
    storage : 측정값/알림을 저장할 Storage
    stop    : threading.Event(스레드 간 "그만해" 신호등). main() 이 set() 하면 루프가 멈춘다.
    반환값 없음(무한 루프 함수). 주의: 이 함수는 별도 스레드에서 돌고 있으므로 예외가 밖으로 새면
    스레드가 조용히 죽는다. 그래서 아래에서 모든 예외를 잡아 로그만 남기고 계속 돈다.
    """
    engine = AlertEngine(rules_from_config(config))
    detector = detector_from_config(config)  # None 이면 이상 탐지 꺼짐
    windows = maintenance_from_config(config)  # 점검 시간대(없으면 빈 목록)
    # 웹훅 URL 은 비밀값이므로 환경변수에서만 읽는다 (설정 파일/코드에 저장 금지)
    # 웹훅(webhook) = 사건이 생기면 서버가 지정된 URL 로 HTTP 요청을 보내 알려 주는 방식(Slack 알림 등).
    webhook = os.environ.get("MINIWATCH_WEBHOOK_URL", "")
    # .get(키, 기본값): 설정에 interval_sec 가 없으면 10초. 10초는 "장애를 늦지 않게 보되 PC 에 부담이 적은" 절충값.
    interval, retention_days = runtime_settings(config)
    last_purge: float | None = None  # 처음에는 None 으로 두어 운영체제별 monotonic 기준점에 상관없이 첫 주기에 정리한다.

    while not stop.is_set():
        # monotonic 시계는 사용자가 시스템 시각을 바꿔도 뒤로 점프하지 않아, 대기 시간 계산에 안전하다.
        started = time.monotonic()
        try:
            samples = run_checks(config)
            if detector is not None:
                samples = samples + detector.observe(samples)  # <지표>_zscore 를 덧붙여 기존 규칙으로 평가
            storage.save_samples(samples)
            # evaluate 는 "상태가 바뀐 것"만 Event 로 돌려준다(FIRING 발생 / RESOLVED 복구).
            # 점검 시간대에 걸린 대상은 알림 평가에서 뺀다(저장·화면은 그대로). 평가에서 빠진 대상은 연속 위반 횟수를 0 으로 되돌리고(점검 전후 위반이 이어 붙지 않게) FIRING 상태는 그대로 두어,
            # 점검 전에 이미 FIRING 이던 알림은 조용히 유지되다가 점검이 끝난 뒤 정상이면 그때 RESOLVED 가 난다.
            now = time.time()
            eval_samples = [s for s in samples if not any(w.covers(s.target, now) for w in windows)] if windows else samples
            if windows and len(eval_samples) != len(samples):
                engine.reset_streaks({s.target for s in samples} - {s.target for s in eval_samples})  # 점검 중에 끊긴 '연속'은 이어 붙이지 않는다
            for ev in engine.evaluate(eval_samples):
                # evaluate 가 이미 상태를 FIRING/RESOLVED 로 바꿨으므로, 저장이 한 건 실패해도 나머지 이벤트와 웹훅은 계속 처리한다
                # (예외가 밖으로 새면 남은 이벤트는 다음 주기에 다시 나오지 않아 영영 사라진다).
                try:
                    storage.save_alert(ev.rule, ev.target, ev.state, ev.severity, ev.message)
                except Exception:  # noqa: BLE001
                    log.exception("알림 저장 실패(웹훅은 계속 전송): %s %s", ev.rule, ev.target)
                log.warning("[%s] %s - %s", ev.state, ev.rule, ev.message)
                if webhook:
                    send_webhook(webhook, ev)
            # 3600초 = 1시간. 정리는 DB 를 훑는 무거운 작업이라 매 주기가 아니라 가끔만 한다.
            if last_purge is None or started - last_purge > 3600:  # 시작 직후 한 번, 그 뒤로 1시간마다 정리
                storage.purge_older_than(retention_days)
                last_purge = started
        except Exception:  # noqa: BLE001  한 번의 오류로 수집 루프 전체가 죽지 않게 한다
            log.exception("수집 주기 중 오류 (다음 주기에 재시도)")
        # 점검에 걸린 시간만큼 빼서 주기를 일정하게 유지. wait 는 종료 신호에 즉시 반응한다.
        # (time.sleep 은 신호가 와도 끝까지 자지만, Event.wait 는 set() 되는 즉시 깨어난다.)
        # max(0.0, ...) = 점검이 주기보다 오래 걸려 음수가 되면 0 으로 바꿔 에러를 막는다.
        stop.wait(max(0.0, interval - (time.monotonic() - started)))


def main() -> None:
    """프로그램 시작점: 옵션 해석 → 설정/DB 준비 → 수집 스레드 시작 → 웹 서버 실행(종료까지 대기)."""
    p = argparse.ArgumentParser(description="mini-watchall 모니터링 에이전트 + 대시보드")
    p.add_argument("--config", default="config.json")
    p.add_argument("--db", default="miniwatch.db")
    # 127.0.0.1 = "이 컴퓨터 자신"만 가리키는 주소(루프백). 이 주소로 열면 다른 PC 에서는 접속할 수 없다(안전한 기본값).
    p.add_argument("--host", default="127.0.0.1", help="기본값은 로컬 전용. 외부 공개 시에만 변경")
    # 포트 = 한 PC 안에서 프로그램을 구분하는 번호(0~65535). 8000 은 개발용 웹 서버에서 흔히 쓰는 관례적 번호.
    p.add_argument("--port", type=int, default=8000)
    args = p.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    # with 문 = 블록이 끝나면(오류가 나도) 파일을 자동으로 닫아 주는 안전한 파일 사용법.
    # encoding="utf-8": 한글이 깨지지 않도록 인코딩을 명시한다(Windows 기본값은 cp949 일 수 있다).
    with open(args.config, encoding="utf-8-sig") as f:  # utf-8-sig: 메모장·PowerShell 이 붙이는 BOM 이 있어도 읽는다
        config = json.load(f)
    # 설정이 잘못되었으면 수집 스레드나 DB 를 시작하기 전에 명확한 오류로 종료한다.
    try:
        validate_config(config)
    except (ValueError, TypeError, AttributeError, KeyError, OverflowError) as exc:
        raise SystemExit(f"잘못된 설정: {exc}") from exc

    storage = Storage(args.db)
    storage.sync_assets(list_assets(config))  # 감시 대상(자산)을 DB 에 등록
    stop = threading.Event()
    # daemon=True: 메인 프로그램이 끝나면 이 스레드도 강제로 같이 끝난다(안 그러면 프로그램이 안 꺼진다).
    # args=(...): 스레드가 시작될 때 collect_loop 에 넘길 인자들(튜플).
    t = threading.Thread(target=collect_loop, args=(config, storage, stop), daemon=True)
    t.start()

    # 대시보드 인증(선택): 환경변수 MINIWATCH_AUTH="아이디:비밀번호". 코드·설정 파일에 넣지 않고 환경변수로만 받는다(비밀값 원칙).
    auth = os.environ.get("MINIWATCH_AUTH") or None
    if auth is not None and ":" not in auth:
        raise SystemExit("MINIWATCH_AUTH 는 '아이디:비밀번호' 형식이어야 합니다.")
    if auth is None and args.host not in ("127.0.0.1", "localhost", "::1"):
        log.warning("대시보드가 %s 에 공개되는데 인증이 꺼져 있습니다(MINIWATCH_AUTH 미설정).", args.host)
    server = create_server(storage, args.host, args.port, auth)  # 동시 연결은 기본 64개까지만 받는다(webapp.py)
    log.info("대시보드: http://%s:%d  (종료: Ctrl+C)", args.host, args.port)
    try:
        server.serve_forever()  # 여기서 요청을 계속 기다린다(종료될 때까지 돌아오지 않음)
    except KeyboardInterrupt:  # Ctrl+C 를 누르면 파이썬이 KeyboardInterrupt 예외를 일으킨다
        pass
    finally:  # 정상 종료든 예외든 항상 실행되는 정리 구간
        stop.set()  # 수집 스레드에 "그만해" 신호
        server.server_close()  # 포트를 OS 에 반납


# 이 파일을 직접 실행했을 때만 main() 을 호출한다(다른 파일이 import 할 때는 실행되지 않게 하는 파이썬 관용구).
if __name__ == "__main__":
    main()
