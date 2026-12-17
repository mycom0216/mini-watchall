"""설치 전 고객 환경 사전 점검 스크립트.

[이 파일이 하는 일] 모니터링 프로그램을 설치하기 전에 PC 가 요구사항을 만족하는지 항목별로 검사해 알려 준다.
[입력] --config(점검 대상 목록 재사용), --port  [출력] 항목별 PASS/WARN/FAIL 와 종료코드(0/1)
[연결] docs/INSTALL.md 1장 표와 항목이 일치해야 한다. 이 스크립트는 읽기 전용이라 시스템을 바꾸지 않는다.

사용법:  python scripts/precheck.py [--config config.json] [--port 8000]

기술지원 업무의 "구축 과정의 환경 점검"을 자동화한 것이다.
점검 항목: Python 버전 / OS / 필수 패키지 / 메모리 / 디스크 여유 / 대시보드 포트 사용 가능 /
           config.json 의 점검 대상(IP:포트) 도달 가능 여부(방화벽 차단 추정)
결과: PASS(통과) / WARN(주의, 진행은 가능) / FAIL(해결 필요). FAIL 이 하나라도 있으면 종료코드 1.

종료코드(exit code) = 프로그램이 끝날 때 운영체제에 돌려주는 숫자. 0 = 성공, 0 이 아니면 실패.
  배치 스크립트/CI 가 이 숫자로 "점검 통과 여부"를 자동 판단할 수 있다.
"""
# 타입 힌트를 문자열처럼 미뤄 해석("list[tuple[...]]" 같은 표기를 쓰기 위함).
from __future__ import annotations

import argparse  # 명령행 옵션(--config, --port, --save-db) 해석
import json  # config.json 을 읽어 dict 로 변환
import platform  # OS 이름/버전/CPU 종류를 알려 주는 모듈(점검 결과 표시용)
import socket  # 포트 bind 가능 여부 검사, 대상 서버 TCP 연결 시험에 사용
import sys  # Python 버전(sys.version_info), 경로(sys.path), 종료(sys.exit) 사용
from pathlib import Path  # 프로젝트 루트 경로 계산

# 최소값은 "보수적으로 정한 안내 값"이다. 실제 개발·테스트는 Python 3.14 에서만 했고, 3.10 은 확인하지 않았다.
# (코드 문법은 3.8 이상 문법으로 파싱되지만, 그 버전들에서 실행 검증한 것은 아니다.)
# 디스크 1GB(DB·로그 여유) / 메모리 256MB(수집+웹 서버 여유) 도 같은 성격의 예시 기준이다.
# 최소 요구사항 (문서 docs/INSTALL.md 와 동일하게 유지할 것)
MIN_PYTHON = (3, 10)  # 튜플끼리는 앞 숫자부터 비교된다: (3, 12, 1) >= (3, 10) 은 True
MIN_FREE_DISK_GB = 1.0
MIN_FREE_MEM_MB = 256

# 점검 결과를 모아 두는 전역 리스트. 각 원소는 (level, item, detail). 마지막 요약과 DB 저장에 쓴다.
results: list[tuple[str, str, str]] = []


def report(level: str, item: str, detail: str) -> None:
    """결과 한 줄을 출력하고 results 에 기록한다. level: PASS/WARN/FAIL, item: 항목명, detail: 상세 설명."""
    results.append((level, item, detail))
    print(f"[{level:4}] {item}: {detail}")  # {level:4} = 네 칸 폭으로 맞춰 PASS/WARN/FAIL 줄이 가지런히 보이게 함


def check_python() -> None:
    """실행 중인 파이썬이 최소 버전(MIN_PYTHON) 이상인지 점검한다."""
    v = sys.version_info[:3]  # (major, minor, micro) 앞 세 개만 사용. 예: (3, 12, 1)
    ok = v >= MIN_PYTHON
    # '.'.join(map(str, v)) : 숫자 튜플 (3,12,1) 을 문자열 "3.12.1" 로 이어 붙인다(map = 각 원소에 str 적용).
    report("PASS" if ok else "FAIL", "Python 버전",
           f"{'.'.join(map(str, v))} (최소 {'.'.join(map(str, MIN_PYTHON))})")


def check_os() -> None:
    """운영체제가 검증 대상(Windows/Linux)인지 점검한다. 그 외 OS 는 FAIL 이 아니라 WARN 으로 알린다."""
    # OS 별로 지원 여부가 다르면 여기서 안내한다. 이 프로젝트는 Windows/Linux 에서 검증 대상.
    # (macOS 등은 동작할 수도 있지만 검증하지 않았으므로 FAIL 이 아니라 WARN 으로 "주의"만 준다.)
    report("PASS" if platform.system() in ("Windows", "Linux") else "WARN",
           "운영체제", f"{platform.system()} {platform.release()} ({platform.machine()})")


def check_packages() -> None:
    """필수 외부 패키지(psutil) 설치 여부를 점검한다. 있으면 psutil 모듈을, 없으면 None 을 반환한다."""
    try:
        import psutil  # 시스템 자원 정보 라이브러리. import 를 함수 안에서 해야 "없을 때" 크래시 대신 FAIL 로 보고할 수 있다.
    except ImportError:  # 패키지가 설치되지 않았을 때 발생하는 예외
        report("FAIL", "필수 패키지", "psutil 없음 → pip install -r requirements.txt")
        return None
    report("PASS", "필수 패키지", f"psutil {psutil.__version__}")
    return psutil


def check_resources(psutil) -> None:
    """여유 메모리와 디스크 용량이 최소 요구치 이상인지 점검한다. psutil: 위에서 불러온 모듈을 인자로 받는다."""
    import os  # 환경변수/OS 종류 확인용(이 함수에서만 필요해 안에서 불러옴)
    # 바이트 → MB: 1024 로 두 번 나눈다(1KB=1024B, 1MB=1024KB). available = 지금 새 프로그램이 쓸 수 있는 메모리.
    mem_mb = psutil.virtual_memory().available / 1024 / 1024
    report("PASS" if mem_mb >= MIN_FREE_MEM_MB else "FAIL", "여유 메모리",
           f"{mem_mb:.0f} MB (최소 {MIN_FREE_MEM_MB} MB)")
    # Windows 면 시스템 드라이브(예: C:\), 아니면 루트 "/". (collectors.collect_server 와 같은 규칙)
    path = (os.environ.get("SystemDrive", "C:") + "\\") if os.name == "nt" else "/"
    free_gb = psutil.disk_usage(path).free / 1024 ** 3  # ** 는 거듭제곱: 1024**3 = 1GB 의 바이트 수
    report("PASS" if free_gb >= MIN_FREE_DISK_GB else "FAIL", f"디스크 여유({path})",
           f"{free_gb:.1f} GB (최소 {MIN_FREE_DISK_GB} GB)")


def check_listen_port(port: int) -> None:
    """대시보드 포트를 실제로 bind 해 보아 다른 프로그램이 쓰는지 확인한다.

    bind = 소켓을 특정 IP:포트에 묶는 것. 이미 다른 프로그램이 그 포트를 쓰는 중이면 OSError 가 난다.
    with socket.socket() as s : 블록이 끝나면 소켓을 자동으로 닫아(포트 반납) 점검이 시스템에 흔적을 남기지 않는다.
    """
    with socket.socket() as s:
        try:
            s.bind(("127.0.0.1", port))
            report("PASS", f"대시보드 포트 {port}", "사용 가능")
        except OSError:
            report("FAIL", f"대시보드 포트 {port}", "이미 사용 중 → --port 로 다른 포트 지정")


def check_targets(config: dict) -> None:
    """점검 대상에 연결이 되는지 미리 본다. 안 되면 대상 서비스 중단 또는 방화벽 차단 가능성.

    방화벽 = 허용되지 않은 네트워크 접속을 막는 보안 장치. 서비스가 살아 있어도 방화벽이 막으면 연결이 안 된다.
    연결 실패는 FAIL 이 아니라 WARN: 대상이 일시적으로 꺼져 있을 수 있어 설치 자체를 막을 이유는 아니기 때문이다.
    """
    # 점검 항목이 잘못 적혀 있으면 아래 반복에서 예외(KeyError 등)로 끝나 버리므로, 먼저 본 프로그램과 같은 기준으로 검사한다.
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from miniwatch.collectors import validate_checks
    try:
        validate_checks(config)
    except ValueError as e:
        report("FAIL", "설정 파일", f"점검 항목 오류: {e}")
        return
    for c in config.get("checks", []):
        if c["type"] == "tcp":
            host, port = c["host"], int(c["port"])
        elif c["type"] == "http":
            from urllib.parse import urlparse  # URL 을 쪼개 호스트/포트를 얻는 도구
            u = urlparse(c["url"])
            try:
                # URL 에 포트가 없으면 스킴 기본 포트 사용: https=443, http=80. (A or B: A 가 비어 있으면 B)
                host, port = u.hostname, u.port or (443 if u.scheme == "https" else 80)
            except ValueError:  # 포트가 숫자가 아니거나 범위를 벗어남
                host = None
            if not host:
                report("FAIL", "설정 파일", f"http 점검 URL 이 올바르지 않습니다(호스트/포트 확인): {c['url']}")
                continue
        else:
            continue  # dns 같은 포트 연결 개념이 없는 점검은 건너뜀
        try:
            # timeout=2초: 방화벽이 패킷을 조용히 버리면 끝없이 기다리게 되므로 짧게 제한. .close() 로 바로 연결 해제.
            socket.create_connection((host, port), timeout=2).close()
            report("PASS", f"대상 도달 {host}:{port}", "연결 성공")
        except OSError as e:
            report("WARN", f"대상 도달 {host}:{port}",
                   f"연결 실패({type(e).__name__}) → 서비스 중지 또는 방화벽 확인 필요")


def main() -> int:
    """모든 점검을 순서대로 실행하고 요약을 출력한다. 반환값은 종료코드(FAIL 이 있으면 1, 없으면 0)."""
    p = argparse.ArgumentParser(description="설치 전 환경 사전 점검")
    p.add_argument("--config", default="config.json")
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--save-db", metavar="DB경로", help="점검 결과를 SQLite(inspections 테이블)에 저장 - 대시보드의 예방점검 이력에 표시")
    args = p.parse_args()

    check_python()
    check_os()
    psutil = check_packages()
    if psutil:  # psutil 이 없으면(None) 자원 점검은 건너뛴다
        check_resources(psutil)
    check_listen_port(args.port)
    try:
        with open(args.config, encoding="utf-8-sig") as f:  # with: 파일을 읽고 나면 자동으로 닫는다
            check_targets(json.load(f))
    except (OSError, json.JSONDecodeError) as e:  # 파일이 없거나(OSError) JSON 문법 오류(JSONDecodeError)
        report("FAIL", "설정 파일", f"{args.config} 읽기 실패: {type(e).__name__}")

    # sum(1 for ... if 조건) : 조건을 만족하는 원소 개수를 세는 관용구(제너레이터 표현식)
    fails = sum(1 for r in results if r[0] == "FAIL")
    warns = sum(1 for r in results if r[0] == "WARN")
    print(f"\n요약: FAIL {fails} / WARN {warns} / PASS {len(results) - fails - warns}")
    if args.save_db:
        # 프로젝트 루트의 miniwatch 패키지를 불러와 저장한다(스크립트는 프로젝트 안에서 실행한다고 가정)
        import time  # 점검 회차 이름(run_id)에 쓸 현재 시각 문자열 생성
        # 이 파일은 scripts/ 안에 있어 기본으로는 miniwatch 패키지를 못 찾는다. 프로젝트 루트(scripts 의 부모 폴더)를
        # import 검색 경로(sys.path) 맨 앞에 넣어서 "from miniwatch..." 가 되게 한다. resolve() = 절대경로로 변환.
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
        from miniwatch.storage import Storage
        # results 는 (level, item, detail) 순이고 save_inspections 는 (item, level, detail) 순을 기대하므로 순서를 바꿔 넘긴다.
        # time.strftime("%Y%m%d-%H%M%S") → 예: "20261210-153000" (같은 회차 항목을 묶는 run_id)
        Storage(args.save_db).save_inspections(time.strftime("%Y%m%d-%H%M%S"), [(i, lv, d) for lv, i, d in results])
        print(f"점검 결과를 {args.save_db} 에 저장했습니다.")
    return 1 if fails else 0


# 이 파일을 직접 실행할 때만 main() 을 호출하고, 그 반환값(0/1)을 프로그램 종료코드로 사용한다.
if __name__ == "__main__":
    sys.exit(main())
