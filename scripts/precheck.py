"""설치 전 고객 환경 사전 점검 스크립트.

[입력] --config(점검 대상 목록 재사용), --port  [출력] 항목별 PASS/WARN/FAIL 와 종료코드(0/1)
[연결] docs/INSTALL.md 1장 표와 항목이 일치해야 한다. 이 스크립트는 읽기 전용이라 시스템을 바꾸지 않는다.

사용법:  python scripts/precheck.py [--config config.json] [--port 8000]

기술지원 업무의 "구축 과정의 환경 점검"을 자동화한 것이다.
점검 항목: Python 버전 / OS / 필수 패키지 / 메모리 / 디스크 여유 / 대시보드 포트 사용 가능 /
           config.json 의 점검 대상(IP:포트) 도달 가능 여부(방화벽 차단 추정)
결과: PASS(통과) / WARN(주의, 진행은 가능) / FAIL(해결 필요). FAIL 이 하나라도 있으면 종료코드 1.
"""
from __future__ import annotations

import argparse
import json
import platform
import socket
import sys

# 최소값의 이유: 3.10(문법 str|None 사용) / 디스크 1GB(DB·로그 여유) / 메모리 256MB(수집+웹 서버 여유)
# 최소 요구사항 (문서 docs/INSTALL.md 와 동일하게 유지할 것)
MIN_PYTHON = (3, 10)
MIN_FREE_DISK_GB = 1.0
MIN_FREE_MEM_MB = 256

results: list[tuple[str, str, str]] = []


def report(level: str, item: str, detail: str) -> None:
    results.append((level, item, detail))
    print(f"[{level:4}] {item}: {detail}")


def check_python() -> None:
    v = sys.version_info[:3]
    ok = v >= MIN_PYTHON
    report("PASS" if ok else "FAIL", "Python 버전",
           f"{'.'.join(map(str, v))} (최소 {'.'.join(map(str, MIN_PYTHON))})")


def check_os() -> None:
    # OS 별로 지원 여부가 다르면 여기서 안내한다. 이 프로젝트는 Windows/Linux 에서 검증 대상.
    report("PASS" if platform.system() in ("Windows", "Linux") else "WARN",
           "운영체제", f"{platform.system()} {platform.release()} ({platform.machine()})")


def check_packages() -> None:
    try:
        import psutil
    except ImportError:
        report("FAIL", "필수 패키지", "psutil 없음 → pip install -r requirements.txt")
        return None
    report("PASS", "필수 패키지", f"psutil {psutil.__version__}")
    return psutil


def check_resources(psutil) -> None:
    import os
    mem_mb = psutil.virtual_memory().available / 1024 / 1024
    report("PASS" if mem_mb >= MIN_FREE_MEM_MB else "FAIL", "여유 메모리",
           f"{mem_mb:.0f} MB (최소 {MIN_FREE_MEM_MB} MB)")
    path = (os.environ.get("SystemDrive", "C:") + "\\") if os.name == "nt" else "/"
    free_gb = psutil.disk_usage(path).free / 1024 ** 3
    report("PASS" if free_gb >= MIN_FREE_DISK_GB else "FAIL", f"디스크 여유({path})",
           f"{free_gb:.1f} GB (최소 {MIN_FREE_DISK_GB} GB)")


def check_listen_port(port: int) -> None:
    """대시보드 포트를 실제로 bind 해 보아 다른 프로그램이 쓰는지 확인한다."""
    with socket.socket() as s:
        try:
            s.bind(("127.0.0.1", port))
            report("PASS", f"대시보드 포트 {port}", "사용 가능")
        except OSError:
            report("FAIL", f"대시보드 포트 {port}", "이미 사용 중 → --port 로 다른 포트 지정")


def check_targets(config: dict) -> None:
    """점검 대상에 연결이 되는지 미리 본다. 안 되면 대상 서비스 중단 또는 방화벽 차단 가능성."""
    for c in config.get("checks", []):
        if c["type"] == "tcp":
            host, port = c["host"], int(c["port"])
        elif c["type"] == "http":
            from urllib.parse import urlparse
            u = urlparse(c["url"])
            host, port = u.hostname, u.port or (443 if u.scheme == "https" else 80)
        else:
            continue
        try:
            socket.create_connection((host, port), timeout=2).close()
            report("PASS", f"대상 도달 {host}:{port}", "연결 성공")
        except OSError as e:
            report("WARN", f"대상 도달 {host}:{port}",
                   f"연결 실패({type(e).__name__}) → 서비스 중지 또는 방화벽 확인 필요")


def main() -> int:
    p = argparse.ArgumentParser(description="설치 전 환경 사전 점검")
    p.add_argument("--config", default="config.json")
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--save-db", metavar="DB경로", help="점검 결과를 SQLite(inspections 테이블)에 저장 — 대시보드의 예방점검 이력에 표시")
    args = p.parse_args()

    check_python()
    check_os()
    psutil = check_packages()
    if psutil:
        check_resources(psutil)
    check_listen_port(args.port)
    try:
        with open(args.config, encoding="utf-8") as f:
            check_targets(json.load(f))
    except (OSError, json.JSONDecodeError) as e:
        report("FAIL", "설정 파일", f"{args.config} 읽기 실패: {type(e).__name__}")

    fails = sum(1 for r in results if r[0] == "FAIL")
    warns = sum(1 for r in results if r[0] == "WARN")
    print(f"\n요약: FAIL {fails} / WARN {warns} / PASS {len(results) - fails - warns}")
    if args.save_db:
        # 프로젝트 루트의 miniwatch 패키지를 불러와 저장한다(스크립트는 프로젝트 안에서 실행한다고 가정)
        import time
        from pathlib import Path
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
        from miniwatch.storage import Storage
        Storage(args.save_db).save_inspections(time.strftime("%Y%m%d-%H%M%S"), [(i, lv, d) for lv, i, d in results])
        print(f"점검 결과를 {args.save_db} 에 저장했습니다.")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
