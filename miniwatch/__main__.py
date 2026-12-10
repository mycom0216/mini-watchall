"""실행 진입점.  python -m miniwatch --config config.json

[이 파일이 하는 일] 설정을 읽고, 수집 스레드와 웹 서버를 함께 띄운다. Ctrl+C 로 종료한다.
[입력] 명령행 옵션(--config/--db/--host/--port), 환경변수 MINIWATCH_WEBHOOK_URL(선택, 비밀값)
[출력] SQLite 파일(--db), 콘솔 로그(알림 발생/복구), 웹 대시보드
[연결되는 파일] collectors.py → storage.py → alerts.py 순서로 호출, webapp.py 로 서비스

구성: [수집 스레드] --저장--> SQLite <--조회-- [웹 서버(메인 스레드)]
수집 스레드는 매 주기마다: 점검 수행 → 저장 → 알림 평가 → 이벤트 기록/통지.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import threading
import time

from .alerts import AlertEngine, rules_from_config, send_webhook
from .collectors import list_assets, run_checks
from .storage import Storage
from .webapp import create_server

log = logging.getLogger("miniwatch")


def collect_loop(  # 수집 주기를 도는 본체. daemon 스레드라 메인이 끝나면 함께 종료된다
    config: dict, storage: Storage, stop: threading.Event) -> None:
    engine = AlertEngine(rules_from_config(config))
    # 웹훅 URL 은 비밀값이므로 환경변수에서만 읽는다 (설정 파일/코드에 저장 금지)
    webhook = os.environ.get("MINIWATCH_WEBHOOK_URL", "")
    interval = float(config.get("interval_sec", 10))
    last_purge = 0.0

    while not stop.is_set():
        started = time.time()
        try:
            samples = run_checks(config)
            storage.save_samples(samples)
            for ev in engine.evaluate(samples):
                storage.save_alert(ev.rule, ev.target, ev.state, ev.severity, ev.message)
                log.warning("[%s] %s - %s", ev.state, ev.rule, ev.message)
                if webhook:
                    send_webhook(webhook, ev)
            if started - last_purge > 3600:  # 1시간에 한 번 오래된 데이터 정리
                storage.purge_older_than(float(config.get("retention_days", 7)))
                last_purge = started
        except Exception:  # noqa: BLE001  한 번의 오류로 수집 루프 전체가 죽지 않게 한다
            log.exception("수집 주기 중 오류 (다음 주기에 재시도)")
        # 점검에 걸린 시간만큼 빼서 주기를 일정하게 유지. wait 는 종료 신호에 즉시 반응한다.
        stop.wait(max(0.0, interval - (time.time() - started)))


def main() -> None:
    p = argparse.ArgumentParser(description="mini-watchall 모니터링 에이전트 + 대시보드")
    p.add_argument("--config", default="config.json")
    p.add_argument("--db", default="miniwatch.db")
    p.add_argument("--host", default="127.0.0.1", help="기본값은 로컬 전용. 외부 공개 시에만 변경")
    p.add_argument("--port", type=int, default=8000)
    args = p.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    with open(args.config, encoding="utf-8") as f:
        config = json.load(f)

    storage = Storage(args.db)
    storage.sync_assets(list_assets(config))  # 감시 대상(자산)을 DB 에 등록
    stop = threading.Event()
    t = threading.Thread(target=collect_loop, args=(config, storage, stop), daemon=True)
    t.start()

    server = create_server(storage, args.host, args.port)
    log.info("대시보드: http://%s:%d  (종료: Ctrl+C)", args.host, args.port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        server.server_close()


if __name__ == "__main__":
    main()
