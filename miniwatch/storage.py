"""저장소 모듈: SQLite 에 측정값과 알림 이력을 저장한다.

[이 파일이 하는 일] metrics(측정값)·alerts(알림 이력) 테이블을 만들고 저장/조회/삭제를 제공한다.
[입력] Sample 목록(collectors.py), 알림 이벤트 값(__main__.py 가 alerts.py 결과를 넘김)
[출력] dict 목록 — webapp.py 가 그대로 JSON 으로 응답한다
[연결되는 파일] __main__.py(쓰기), webapp.py(읽기), collectors.py(Sample 타입)

SQLite 를 고른 이유: 별도 DB 서버 설치 없이 파일 하나로 동작해 "로컬 재현"이 쉽고,
시계열 규모(수집 주기 10초 × 수십 지표)에서는 충분하다. 실서비스라면 Prometheus/TSDB 로 교체할 부분.

동시성 주의: 수집 스레드와 웹 서버 스레드가 같은 DB 를 쓰므로
스레드마다 새 연결을 열고(connect()), 쓰기는 Lock 으로 직렬화한다.
"""
from __future__ import annotations

import sqlite3
import threading
import time
from contextlib import closing

from .collectors import Sample

_SCHEMA = """
CREATE TABLE IF NOT EXISTS metrics (
    ts     REAL NOT NULL,      -- 측정 시각 (epoch 초)
    target TEXT NOT NULL,
    name   TEXT NOT NULL,
    value  REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_metrics ON metrics(target, name, ts);

CREATE TABLE IF NOT EXISTS alerts (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    ts       REAL NOT NULL,
    rule     TEXT NOT NULL,
    target   TEXT NOT NULL,
    state    TEXT NOT NULL,    -- FIRING(발생) / RESOLVED(복구)
    severity TEXT NOT NULL,
    message  TEXT NOT NULL
);

-- 감시 대상(자산) 목록. 시작할 때 config.json 에서 동기화한다. metrics.target / alerts.target 과 논리적으로 연결된다.
CREATE TABLE IF NOT EXISTS assets (
    target        TEXT PRIMARY KEY,   -- 예: local, tcp:127.0.0.1:8080
    kind          TEXT NOT NULL,      -- server / tcp / http / dns
    description   TEXT NOT NULL,
    registered_ts REAL NOT NULL
);

-- 예방점검 결과 이력. scripts/precheck.py --save-db 로 기록한다.
CREATE TABLE IF NOT EXISTS inspections (
    id     INTEGER PRIMARY KEY AUTOINCREMENT,
    ts     REAL NOT NULL,
    run_id TEXT NOT NULL,             -- 같은 점검 1회에 속한 항목들을 묶는 값
    item   TEXT NOT NULL,             -- 점검 항목명
    level  TEXT NOT NULL,             -- PASS / WARN / FAIL
    detail TEXT NOT NULL
);
"""


class Storage:
    def __init__(self, path: str = "miniwatch.db"):
        self.path = path
        self._write_lock = threading.Lock()
        with closing(self._connect()) as db:
            db.executescript(_SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        return db

    # -- 쓰기 -----------------------------------------------------------
    def save_samples(self, samples: list[Sample], ts: float | None = None) -> None:
        ts = ts if ts is not None else time.time()
        with self._write_lock, closing(self._connect()) as db, db:
            # SQL 인젝션 방지: 값은 항상 ? 바인딩으로 전달한다.
            db.executemany(
                "INSERT INTO metrics(ts,target,name,value) VALUES (?,?,?,?)",
                [(ts, s.target, s.name, s.value) for s in samples],
            )

    def save_alert(self, rule: str, target: str, state: str, severity: str,
                   message: str, ts: float | None = None) -> None:
        ts = ts if ts is not None else time.time()
        with self._write_lock, closing(self._connect()) as db, db:
            db.execute(
                "INSERT INTO alerts(ts,rule,target,state,severity,message) VALUES (?,?,?,?,?,?)",
                (ts, rule, target, state, severity, message),
            )

    def sync_assets(self, assets: list[tuple[str, str, str]]) -> None:
        """감시 대상을 assets 테이블에 등록(이미 있으면 설명만 갱신). 재시작해도 중복되지 않는다(UPSERT)."""
        with self._write_lock, closing(self._connect()) as db, db:
            db.executemany(
                "INSERT INTO assets(target,kind,description,registered_ts) VALUES (?,?,?,?) "
                "ON CONFLICT(target) DO UPDATE SET kind=excluded.kind, description=excluded.description",
                [(t, k, d, time.time()) for t, k, d in assets],
            )

    def save_inspections(self, run_id: str, rows: list[tuple[str, str, str]], ts: float | None = None) -> None:
        """예방점검 1회분(항목, 결과, 상세)을 한꺼번에 저장한다."""
        ts = ts if ts is not None else time.time()
        with self._write_lock, closing(self._connect()) as db, db:
            db.executemany(
                "INSERT INTO inspections(ts,run_id,item,level,detail) VALUES (?,?,?,?,?)",
                [(ts, run_id, i, lv, d) for i, lv, d in rows],
            )

    def assets(self) -> list[dict]:
        with closing(self._connect()) as db:
            return [dict(r) for r in db.execute("SELECT * FROM assets ORDER BY target")]

    def recent_inspections(self, limit: int = 50) -> list[dict]:
        with closing(self._connect()) as db:
            return [dict(r) for r in db.execute("SELECT * FROM inspections ORDER BY id DESC LIMIT ?", (limit,))]

    def purge_older_than(self, days: float) -> int:
        """보관 기간이 지난 측정값 삭제 (DB 무한 증가 방지). 삭제 건수를 반환."""
        cutoff = time.time() - days * 86400
        with self._write_lock, closing(self._connect()) as db, db:
            return db.execute("DELETE FROM metrics WHERE ts < ?", (cutoff,)).rowcount

    # -- 읽기 -----------------------------------------------------------
    def latest(self) -> list[dict]:
        """(target, name) 별 가장 최근 값 한 건씩.

        왜: 대시보드 카드는 "지금 상태"만 필요하므로 전체 이력이 아닌 최신 1건만 가져온다.
        (인덱스 idx_metrics 가 이 조회를 빠르게 한다)
        """
        sql = """
        SELECT m.target, m.name, m.value, m.ts FROM metrics m
        JOIN (SELECT target, name, MAX(ts) AS mts FROM metrics GROUP BY target, name) x
          ON m.target = x.target AND m.name = x.name AND m.ts = x.mts
        ORDER BY m.target, m.name
        """
        with closing(self._connect()) as db:
            return [dict(r) for r in db.execute(sql)]

    def series(self, target: str, name: str, minutes: float = 30) -> list[dict]:
        """최근 minutes 분의 시계열(ts, value). 그래프용. minutes 상한은 webapp.py 에서 제한한다."""
        since = time.time() - minutes * 60
        with closing(self._connect()) as db:
            rows = db.execute(
                "SELECT ts, value FROM metrics WHERE target=? AND name=? AND ts>=? ORDER BY ts",
                (target, name, since),
            )
            return [dict(r) for r in rows]

    def recent_alerts(self, limit: int = 50) -> list[dict]:
        with closing(self._connect()) as db:
            rows = db.execute("SELECT * FROM alerts ORDER BY id DESC LIMIT ?", (limit,))
            return [dict(r) for r in rows]
