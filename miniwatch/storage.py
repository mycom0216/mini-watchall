"""저장소 모듈: SQLite 에 측정값과 알림 이력을 저장한다.

[이 파일이 하는 일] 테이블 4개(metrics 측정값, alerts 알림 이력, assets 감시 대상, inspections 예방점검 이력)를
  만들고 저장/조회/삭제를 제공한다. (삭제는 metrics 만 보관기간에 따라 지운다)
[입력] Sample 목록(collectors.py), 알림 이벤트 값(__main__.py 가 alerts.py 결과를 넘김)
[출력] dict 목록 — webapp.py 가 그대로 JSON 으로 응답한다
[연결되는 파일] __main__.py(쓰기), webapp.py(읽기), collectors.py(Sample 타입), scripts/precheck.py(점검 이력 저장)

SQLite 를 고른 이유: 별도 DB 서버 설치 없이 파일 하나로 동작해 "로컬 재현"이 쉽다.
이 프로젝트 규모(10초 주기, 지표 수십 개, 7일 보관 → 수백만 행 이하로 추정)에는 무리가 없을 것으로 보지만
대용량 부하 시험은 하지 않았다. 실서비스라면 Prometheus 같은 시계열 전용 저장소로 교체할 부분이다.

동시성 주의: 수집 스레드와 웹 서버 스레드가 같은 DB 를 쓰므로
스레드마다 새 연결을 열고(connect()), 쓰기는 Lock 으로 직렬화한다.

용어 풀이
---------
- 시계열(time series): 시간 순서대로 쌓이는 측정값 기록(예: 10초마다의 CPU 사용률).
- epoch 초: 1970-01-01 00:00:00 UTC 부터 지난 초 수. 시각을 숫자 하나로 저장하면 비교·정렬이 쉽다(time.time()).
- 직렬화(serialize): 동시에 오는 작업을 한 줄로 세워 "한 번에 하나씩" 실행하게 하는 것.
"""
# 타입 힌트를 문자열처럼 미뤄 해석("float | None" 같은 표기를 오래된 파이썬에서도 허용).
from __future__ import annotations

import math  # 유한한 값만 저장하려고 isfinite 를 쓴다.
import sqlite3  # 파이썬에 내장된 SQLite(파일 기반 경량 DB) 드라이버. 별도 DB 서버 없이 데이터를 저장한다.
import threading  # 스레드 간 동시 쓰기를 막는 Lock 을 쓰려고 불러온다.
import time  # 현재 시각(epoch 초)을 저장하고 보관 기간 계산에 쓴다.
from contextlib import closing  # 객체의 close() 를 with 블록이 끝날 때 자동 호출해 주는 도구(아래 설명 참고)

from .collectors import Sample  # 저장할 측정값 타입(target, name, value)

# 아래는 SQL 문이다. SQL = 데이터베이스에 "표(테이블)를 만들고, 넣고, 읽어라"고 명령하는 언어.
# 세 따옴표(""") 문자열이라 여러 줄을 그대로 쓸 수 있고, SQL 안의 "--" 는 SQL 주석이다.
# CREATE TABLE IF NOT EXISTS = 표가 없을 때만 만든다 → 프로그램을 몇 번 재시작해도 안전하다(멱등성).
# NOT NULL = 값이 비어 있으면 저장을 거부한다(데이터 품질 보장). REAL = 소수 숫자, TEXT = 문자열, INTEGER = 정수.
_SCHEMA = """
CREATE TABLE IF NOT EXISTS metrics (
    ts     REAL NOT NULL,      -- 측정 시각 (epoch 초)
    target TEXT NOT NULL,
    name   TEXT NOT NULL,
    value  REAL NOT NULL
);
-- 인덱스(INDEX) = 책의 색인처럼 특정 열 조합으로 빨리 찾게 해 주는 보조 자료구조.
-- 조회는 항상 "어떤 target/name 의 최근 ts" 순으로 하므로 (target, name, ts) 순서로 만든다.
-- (대가: 쓰기가 아주 조금 느려지고 저장 공간이 늘지만, 읽기가 데이터가 쌓여도 느려지지 않는다.)
CREATE INDEX IF NOT EXISTS idx_metrics ON metrics(target, name, ts);

CREATE TABLE IF NOT EXISTS alerts (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,  -- 자동으로 1씩 늘어나는 고유 번호(행의 신분증)
    ts       REAL NOT NULL,
    rule     TEXT NOT NULL,
    target   TEXT NOT NULL,
    state    TEXT NOT NULL,    -- FIRING(발생) / RESOLVED(복구)
    severity TEXT NOT NULL,
    message  TEXT NOT NULL
);

-- 감시 대상(자산) 목록. 시작할 때 config.json 에서 동기화한다. metrics.target / alerts.target 과 논리적으로 연결된다.
-- (논리적 연결 = 외래키 제약(FOREIGN KEY)은 걸지 않았지만, 같은 target 값으로 JOIN 할 수 있다는 뜻)
CREATE TABLE IF NOT EXISTS assets (
    target        TEXT PRIMARY KEY,   -- 예: local, tcp:127.0.0.1:8080  (PRIMARY KEY = 중복 불가인 고유 키)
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

# 참고 — with 문과 closing:
#   with closing(self._connect()) as db, db:
#     ① closing(...) : 블록이 끝나면 연결을 닫는다(sqlite3 의 with 는 "닫기"가 아니라 "커밋/롤백"만 해서 필요).
#     ② 뒤의 ", db" : 블록이 정상 종료되면 커밋(저장 확정), 예외가 나면 롤백(되돌리기). 쓰기 도중 오류로
#        데이터가 반쯤만 저장되는 일을 막는 트랜잭션(여러 작업을 "전부 성공 또는 전부 취소"로 묶는 것)이다.
#     ③ self._write_lock : 쓰기 순서를 한 줄로 세운다(아래 클래스 설명 참고).


class Storage:
    """SQLite 파일 하나를 감싸 저장/조회 기능을 제공한다. 수집 스레드(쓰기)와 웹 스레드(읽기)가 함께 쓴다."""

    def __init__(self, path: str = "miniwatch.db"):
        """path: DB 파일 경로(없으면 새로 생성). 만들면서 테이블이 없을 때만 생성한다."""
        self.path = path
        # Lock = 한 번에 한 스레드만 들어가게 하는 "화장실 열쇠". 동시에 쓰기하다 생기는 "database is locked" 오류를 줄인다.
        self._write_lock = threading.Lock()
        with closing(self._connect()) as db:
            db.executescript(_SCHEMA)  # 세미콜론으로 구분된 여러 SQL 을 한꺼번에 실행

    def _connect(self) -> sqlite3.Connection:
        """새 DB 연결을 연다. 스레드마다 별도 연결을 쓰는 이유: sqlite 연결 객체는 기본적으로 다른 스레드와 공유할 수 없다."""
        # timeout=10: 다른 연결이 쓰는 중이면 최대 10초 기다렸다가 포기한다(바로 오류 내지 않고 잠깐 대기).
        db = sqlite3.connect(self.path, timeout=10)
        # Row 로 설정하면 결과를 열 이름(r["ts"])으로도 읽을 수 있고, dict(r) 로 쉽게 변환된다.
        db.row_factory = sqlite3.Row
        return db

    # -- 쓰기 -----------------------------------------------------------
    def save_samples(self, samples: list[Sample], ts: float | None = None) -> None:
        """측정값 여러 건을 한 시각(ts)으로 저장한다. ts 를 생략하면 지금 시각(테스트에서는 값을 지정해 재현 가능)."""
        # "A if A is not None else B": ts 가 비어 있을 때만 현재 시각을 쓴다(0 같은 값도 존중하려고 `or` 대신 이렇게 쓴다).
        ts = ts if ts is not None else time.time()
        # NaN 은 NOT NULL 위반으로 한 묶음 전체의 저장을 막고, 무한대는 JSON 에 Infinity(비표준)로 나가 화면이 깨진다 → 저장하지 않는다.
        samples = [s for s in samples if math.isfinite(s.value)]
        with self._write_lock, closing(self._connect()) as db, db:
            # SQL 인젝션 방지: 값은 항상 ? 바인딩으로 전달한다.
            # SQL 인젝션 = 사용자 입력에 SQL 조각("'; DROP TABLE ...")을 섞어 DB 를 조작하는 공격.
            # ? 자리표시자에 값을 따로 넘기면 DB 가 "명령"이 아니라 "데이터"로만 취급해 안전하다.
            # executemany = 같은 INSERT 를 여러 행에 반복 실행(한 번에 처리해 건별 실행보다 빠르다).
            # [(...) for s in samples] = 리스트 컴프리헨션: 샘플마다 (ts, 대상, 지표, 값) 튜플을 만들어 리스트로 모은다.
            db.executemany(
                "INSERT INTO metrics(ts,target,name,value) VALUES (?,?,?,?)",
                [(ts, s.target, s.name, s.value) for s in samples],
            )

    def save_alert(self, rule: str, target: str, state: str, severity: str,
                   message: str, ts: float | None = None) -> None:
        """알림 이벤트 1건(발생/복구)을 alerts 테이블에 기록한다. 대시보드 "최근 알림"의 원본 데이터."""
        ts = ts if ts is not None else time.time()
        with self._write_lock, closing(self._connect()) as db, db:
            db.execute(
                "INSERT INTO alerts(ts,rule,target,state,severity,message) VALUES (?,?,?,?,?,?)",
                (ts, rule, target, state, severity, message),
            )

    def sync_assets(self, assets: list[tuple[str, str, str]]) -> None:
        """감시 대상을 assets 테이블에 등록(이미 있으면 설명만 갱신). 재시작해도 중복되지 않는다(UPSERT).

        UPSERT = UPDATE + INSERT. "없으면 넣고, 이미 있으면 수정"을 한 문장으로 처리한다.
          ON CONFLICT(target) : target(기본키)이 이미 있어서 충돌하면
          DO UPDATE SET ...   : 새로 넣는 대신 kind/description 만 갱신한다. (registered_ts 는 최초 등록 시각 유지)
          excluded.열이름     : "넣으려던 새 값"을 가리키는 SQLite 의 특별한 이름.
        """
        with self._write_lock, closing(self._connect()) as db, db:
            db.executemany(
                "INSERT INTO assets(target,kind,description,registered_ts) VALUES (?,?,?,?) "
                "ON CONFLICT(target) DO UPDATE SET kind=excluded.kind, description=excluded.description",
                [(t, k, d, time.time()) for t, k, d in assets],
            )

    def save_inspections(self, run_id: str, rows: list[tuple[str, str, str]], ts: float | None = None) -> None:
        """예방점검 1회분(항목, 결과, 상세)을 한꺼번에 저장한다.

        run_id: 같은 점검 회차를 묶는 이름표(scripts/precheck.py 가 날짜-시각 문자열을 넘긴다).
        rows  : (item, level, detail) 튜플 목록. 아래 컴프리헨션이 열 이름을 i/lv/d 로 풀어 쓴다.
        """
        ts = ts if ts is not None else time.time()
        with self._write_lock, closing(self._connect()) as db, db:
            db.executemany(
                "INSERT INTO inspections(ts,run_id,item,level,detail) VALUES (?,?,?,?,?)",
                [(ts, run_id, i, lv, d) for i, lv, d in rows],
            )

    def assets(self) -> list[dict]:
        """등록된 감시 대상 전체를 target 순으로 반환(대시보드 "감시 대상" 표). dict(r) 은 Row → 일반 dict 변환."""
        with closing(self._connect()) as db:
            return [dict(r) for r in db.execute("SELECT * FROM assets ORDER BY target")]

    def recent_inspections(self, limit: int = 50) -> list[dict]:
        """최근 예방점검 결과 limit 건(기본 50, 화면에 담기 적당한 양). id DESC = 최신이 먼저 오도록 내림차순 정렬."""
        with closing(self._connect()) as db:
            return [dict(r) for r in db.execute("SELECT * FROM inspections ORDER BY id DESC LIMIT ?", (limit,))]

    def purge_older_than(self, days: float) -> int:
        """보관 기간이 지난 측정값·알림·예방점검 이력 삭제 (DB 무한 증가 방지). 삭제한 측정값 건수를 반환."""
        # 86400 = 하루의 초 수(24시간 × 60분 × 60초). 일 단위를 epoch 초로 바꿔 "이 시각보다 오래된 것"을 지운다.
        cutoff = time.time() - days * 86400
        with self._write_lock, closing(self._connect()) as db, db:
            # rowcount = 방금 DELETE 가 지운 행 수. (return 은 with 블록을 빠져나가며 커밋/닫기도 정상 수행한다)
            db.execute("DELETE FROM alerts WHERE ts < ?", (cutoff,))
            db.execute("DELETE FROM inspections WHERE ts < ?", (cutoff,))
            return db.execute("DELETE FROM metrics WHERE ts < ?", (cutoff,)).rowcount

    # -- 읽기 -----------------------------------------------------------
    def latest(self) -> list[dict]:
        """(target, name) 별 가장 최근 값 한 건씩.

        왜: 대시보드 카드는 "지금 상태"만 필요하므로 전체 이력이 아닌 최신 1건만 가져온다.
        (인덱스 idx_metrics 가 이 조회를 빠르게 한다)

        SQL 풀이:
          안쪽 (SELECT ... GROUP BY target, name) : 지표별로 묶어(GROUP BY) 가장 큰(=최신) 시각 MAX(ts) 를 구한다.
          JOIN ... ON ... : 그 "최신 시각 표"를 원본 metrics 와 target/name/ts 가 모두 같은 행끼리 이어 붙여,
                            최신 시각의 실제 value 를 얻는다. (MAX 만 쓰면 value 를 같이 못 꺼내서 JOIN 이 필요하다)
        """
        sql = """
        SELECT m.target, m.name, m.value, m.ts FROM metrics m
        JOIN (SELECT target, name, MAX(ts) AS mts FROM metrics GROUP BY target, name) x
          ON m.target = x.target AND m.name = x.name AND m.ts = x.mts
        ORDER BY m.target, m.name
        """
        now = time.time()
        with closing(self._connect()) as db:
            # age_sec = 이 값이 몇 초 전 것인지. 수집이 멈춰도 마지막 값이 "정상"처럼 남아 보이는 것을 화면·/metrics 가 구분하게 한다.
            return [{**dict(r), "age_sec": round(max(0.0, now - r["ts"]), 1)} for r in db.execute(sql)]

    def series(self, target: str, name: str, minutes: float = 30) -> list[dict]:
        """최근 minutes 분의 시계열(ts, value). 그래프용. minutes 상한은 webapp.py 에서 제한한다.

        minutes 기본 30: 대시보드 그래프가 "최근 30분"을 보여 주기 때문. 60 = 1분의 초 수.
        """
        since = time.time() - minutes * 60
        with closing(self._connect()) as db:
            rows = db.execute(
                "SELECT ts, value FROM metrics WHERE target=? AND name=? AND ts>=? ORDER BY ts",
                (target, name, since),
            )
            return [dict(r) for r in rows]

    def availability(self, hours: float = 24) -> list[dict]:
        """대상별 가용률(서비스 수준) 요약. 최근 hours 시간의 up 지표(1=정상, 0=다운)로 계산한다.

        반환 항목: target, samples(표본 수), down_samples, availability_pct(정상 표본 비율 %), incidents(정상→다운 전환 횟수.
        구간이 다운으로 시작해도 1회), downtime_sec(다운 표본부터 다음 표본까지의 시간 합. 아직 진행 중인 마지막 장애는 지금 시각까지),
        mttr_sec(복구가 끝난 장애만의 평균 복구 시간. 끝난 장애가 없으면 None).

        한계(추정치): 수집 주기가 일정하다는 가정의 표본 기반 값이다. 모니터링 자체가 멈춰 표본 간격이 길게 벌어진 구간이
        다운으로 부풀려지지 않도록, 한 간격은 그 대상의 중앙값 간격의 10배까지만 센다. 실제 SLA 계약 산정용이 아니다.
        """
        since = time.time() - hours * 3600
        with closing(self._connect()) as db:
            rows = db.execute(
                "SELECT target, ts, value FROM metrics WHERE name='up' AND ts>=? ORDER BY target, ts", (since,)).fetchall()
        per: dict[str, list[tuple[float, float]]] = {}
        for r in rows:
            per.setdefault(r["target"], []).append((r["ts"], r["value"]))
        out = []
        for target in sorted(per):
            pts = per[target]
            gaps = sorted(b[0] - a[0] for a, b in zip(pts, pts[1:]))
            cap = (gaps[len(gaps) // 2] * 10) if gaps else 600.0   # 표본이 1개면 간격을 알 수 없어 진행 중인 장애를 최대 10분까지만 센다
            down = [v == 0 for _, v in pts]
            incidents = sum(1 for i, d in enumerate(down) if d and (i == 0 or not down[i - 1]))
            downtime = 0.0     # 전체 다운타임(진행 중인 장애 포함)
            resolved_time, resolved = 0.0, 0   # 복구가 끝난 장애의 다운타임 합과 횟수(평균 복구 시간 계산용)
            current = 0.0      # 지금 진행 중인 장애의 누적 다운타임
            for i, (ts, _) in enumerate(pts):
                if down[i]:
                    nxt = pts[i + 1][0] if i + 1 < len(pts) else time.time()   # 마지막 표본이 다운이면 장애는 아직 진행 중
                    dur = max(0.0, min(nxt - ts, cap))
                    downtime += dur
                    current += dur
                else:
                    if i > 0 and down[i - 1]:   # 다운 → 정상: 장애 하나가 끝났다
                        resolved += 1
                        resolved_time += current
                    current = 0.0
            n_down = sum(down)
            out.append({
                "target": target, "samples": len(pts), "down_samples": n_down,
                "availability_pct": round(100.0 * (len(pts) - n_down) / len(pts), 3),
                "incidents": incidents, "downtime_sec": round(downtime, 1),
                "mttr_sec": round(resolved_time / resolved, 1) if resolved else None,
            })
        return out

    def recent_alerts(self, limit: int = 50) -> list[dict]:
        """최근 알림 이력 limit 건(최신순). 대시보드 "최근 알림" 표에 쓰인다."""
        with closing(self._connect()) as db:
            rows = db.execute("SELECT * FROM alerts ORDER BY id DESC LIMIT ?", (limit,))
            return [dict(r) for r in rows]
