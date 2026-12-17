"""포트폴리오 내용(PDF·PPTX·HWPX 공용). 한 곳만 고치면 세 형식이 같이 바뀐다.

수치(테스트 수, 언어별 줄 수)는 손으로 적지 않고 빌드할 때 저장소를 직접 읽거나 실행해 계산한다.
빌드 인자로 받는 값(CI 실행 주소, 커밋)은 사용자가 확인한 것만 넣는다.
"""
from __future__ import annotations

import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPO = "https://github.com/mycom0216/mini-watchall"


def count_lines(patterns: list[str]) -> int:
    files = [p for pat in patterns for p in ROOT.glob(pat) if p.is_file()]
    return sum(len(p.read_text(encoding="utf-8", errors="replace").splitlines()) for p in files)


def run_tests() -> tuple[int, bool]:
    """저장소의 단위 테스트를 실제로 실행해 (실행 개수, 전부 통과 여부)를 돌려준다."""
    r = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-t", "."],
                       cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
    out = r.stderr + r.stdout
    m = re.search(r"Ran (\d+) tests?", out)
    if not m:
        raise RuntimeError("테스트 결과를 읽지 못했습니다:\n" + out[-500:])
    return int(m.group(1)), r.returncode == 0


@dataclass
class Facts:
    tests: int
    tests_ok: bool
    py: int
    sh: int
    yaml: int
    html: int
    sha: str
    ci_url: str
    ci_jobs: int


def gather(sha: str, ci_url: str, ci_jobs: int) -> Facts:
    n, ok = run_tests()
    if not ok:
        raise RuntimeError("테스트가 실패했습니다. 포트폴리오를 만들지 않습니다.")
    return Facts(
        tests=n, tests_ok=ok,
        py=count_lines(["miniwatch/*.py", "scripts/*.py", "tests/*.py"]),
        sh=count_lines(["scripts/linux/*.sh"]),
        yaml=count_lines(["k8s/*.yaml", "docker-compose.yml", ".github/workflows/ci.yml"]),
        html=count_lines(["miniwatch/static/index.html"]),
        sha=sha, ci_url=ci_url, ci_jobs=ci_jobs)


def build(f: Facts) -> dict:
    """형식과 무관한 내용 묶음."""
    c: dict = {}
    c["summary"] = [
        ("한 줄 소개", "서버 자원과 네트워크 상태를 주기적으로 수집해 임계치 초과를 알리고 웹 대시보드로 보여 주는 모니터링 도구"),
        ("사용 언어", f"Python 이 주 언어(제품·테스트 코드 약 {f.py:,}줄), Bash {f.sh}줄, YAML {f.yaml}줄, HTML/JavaScript {f.html}줄. "
                      "SQL 은 별도 파일이 아니라 Python 코드 안의 문자열입니다."),
        ("핵심 기능", "서버 자원·TCP·HTTP·DNS·프로세스·로그 점검, 연속 N회 위반 알림, 웹훅, 서비스 가용률, Prometheus 형식 노출, 자산·예방점검 이력, 통계 기반 이상 탐지"),
        ("검증", f"단위·통합 테스트 {f.tests}개 통과, GitHub Actions {f.ci_jobs}개 작업 성공(커밋 {f.sha})"),
        ("범위의 한계", "학습용 구현입니다. 고객망·운영 클러스터에서 돌려 본 것은 아니며, 와치텍 제품 기능을 재현한 것이 아닙니다."),
    ]
    c["intro"] = ("신입 IT 엔지니어 채용안내의 담당업무(구축·설치·초기 설정, 환경 점검, 유지보수·장애 대응, 고객 교육)와 자격요건"
                  "(네트워크·서버·쿠버네티스·보안 중 1개 이상 기초 기술)을 작은 프로젝트로 직접 연습해 보려고 만들었습니다. "
                  "회사소개서가 소개하는 통합 운영 관리 영역 중 혼자 구현할 수 있는 기초 부분만 골랐습니다.")
    c["mapping"] = [
        ["공고·소개서의 요구", "프로젝트에서 한 일", "근거(저장소)"],
        ["서버 기초", "CPU·메모리·디스크 수집, 프로세스 실행 여부 감시, 임계치 알림, 리눅스 서버 점검 스크립트", "collectors.py, scripts/linux/server_check.sh"],
        ["네트워크 기초", "TCP 연결·지연, HTTP 상태·응답시간, DNS 조회 시간 점검", "collectors.py, tests/test_all.py"],
        ["쿠버네티스 기초", "Deployment·Service·ConfigMap·NetworkPolicy 작성, 임시 kind 클러스터 배포 확인", "k8s/, .github/workflows/ci.yml"],
        ["보안 기초", "기본 127.0.0.1 바인딩, SQL 바인딩, 경로 조작·XSS 방어, 비밀값 환경변수 분리, 비 root 컨테이너, 점검 스크립트 명령 주입 차단", "webapp.py, storage.py, server_check.sh"],
        ["유지보수·장애 대응", "장애 3종 재현과 원인 분석·대응 절차서", "docs/RUNBOOK.md, scripts/fault_inject.py"],
        ["정기점검", "예방점검 이력 저장과 주기 실행 절차(스케줄러 등록 명령은 예시이며 실제 등록은 하지 않음)", "scripts/precheck.py, docs/INSTALL.md 2-1"],
        ["요구사항 협의·초기 설정", "설치 전 질문지와 '답변 → 설정값' 변환 예시(가상 고객 시나리오)", "docs/INSTALL.md 0장"],
        ["설치·고객 교육", "사전 환경 점검, 설치 가이드, 비전문가용 안내, 30분 교육 진행안(계획이며 실제 교육 기록 아님)", "docs/INSTALL.md, CUSTOMER_GUIDE.md, TRAINING.md"],
        ["IT 자산·예방점검 (와치올 영역)", "감시 대상 자산 등록, 점검 이력 저장과 대시보드 표시", "storage.py(assets, inspections)"],
        ["서비스 수준 관리 (와치올 영역)", "up 지표로 가용률·장애 횟수·다운타임·평균 복구 시간 계산(추정치), /api/sla 와 대시보드 표", "storage.py availability, webapp.py"],
        ["통합 로그·옵저버빌리티 (와치올 영역)", "로그 파일 패턴 감시, Prometheus 텍스트 형식 노출(/metrics)", "collectors.py check_log, webapp.py"],
        ["AI 활용 / AIOps", "이동 윈도우 z-score 기반 이상 탐지(기초 통계, 머신러닝 아님)", "anomaly.py, tests/test_all.py"],
    ]
    c["design"] = [
        "연속 N회 위반 후 알림(for_count): 일시적 스파이크마다 알리면 알림 피로가 생겨 진짜 장애를 놓칠 수 있습니다.",
        "상태 기계로 중복 억제: 장애가 길어져도 FIRING은 1번, 복구 RESOLVED도 1번만 통지합니다.",
        "실패도 데이터: 대상이 죽어도 예외로 끝내지 않고 up=0 을 저장해 그래프·알림·사후 분석에 씁니다.",
        "ICMP ping 대신 TCP connect: 관리자 권한이 필요 없고 실제 서비스 포트가 열려 있는지를 봅니다. 한계는 HTTP 점검으로 보완했습니다.",
        "수집·저장·알림 분리: 모듈이 Sample 만 주고받아 테스트가 쉽습니다. 이상 탐지도 새 지표(<지표>_zscore)를 만들 뿐이라 알림 엔진을 바꾸지 않았습니다.",
        "시작 전 설정 검증: 규칙·점검·이상 탐지 설정의 오류는 실행 중이 아니라 시작 단계에서 메시지와 함께 중단됩니다.",
    ]
    c["features"] = [
        ["기능", "동작", "확인 방법"],
        ["프로세스 감시", "이름으로 실행 여부·개수 확인 → proc:<이름> 의 up, proc_count. 기본 service-down 규칙이 그대로 적용", "실제 프로세스·없는 이름으로 테스트, 앱을 직접 실행해 대시보드 카드 확인"],
        ["로그 감시", "새로 추가된 줄 중 정규식에 맞는 줄 수(log_matches). 첫 주기는 과거 건너뜀, 회전 처리, 미완성 줄 보류, 1 MiB 읽기 상한", "임시 로그 파일로 과거·추가·미완성·회전·삭제 시나리오 테스트"],
        ["점검 시간대 알림 억제", "설정한 시간대(start~end)에 걸린 대상은 알림 평가를 멈춤(새 알림·복구 알림 없음). 측정값 저장·화면은 그대로. 형식 오류는 시작 전에 거부", "시간대 안 장애는 알림 없음·저장은 유지·접두사 불일치 대상은 정상 알림, 경계 시각 테스트"],
        ["추가 서버 지표·웹 서버 보호", "local 대상에 스왑 사용률·부팅 후 경과 초 추가. 웹 서버는 소켓 타임아웃 10초와 동시 연결 64개 상한(초과 시 503)", "연결을 상한만큼 잡아 둔 뒤 503, 닫으면 200 으로 복귀하는 것을 테스트"],
        ["지표별 그래프 선택", "카드의 지표 이름(예: cpu_percent_zscore)을 누르면 그 지표의 최근 30분 그래프를 표시. 음수 값도 그래프 안에 그림", "실제 실행 화면으로 확인(그림 6~7)"],
        ["서비스 가용률", "up 표본에서 대상별 가용률·장애 횟수·다운타임·평균 복구 시간 계산. 모니터링 공백이 다운으로 부풀지 않도록 간격 상한", "정상 4·다운 3·정상 3 표본으로 70%·1회·30초 검증, 장애 재현 후 화면 확인"],
        ["Prometheus 형식", "GET /metrics 가 최신 지표를 텍스트 형식으로 제공. 인증 정책은 다른 API 와 동일", "형식·이스케이프·인증 테스트. Prometheus 서버와 연동해 보지는 않음"],
    ]
    c["scenario"] = [
        "서비스 중단: 약 20초(2회 연속 실패) 뒤 service-down FIRING, 서비스가 살아나면 RESOLVED.",
        "CPU 부하·응답 지연: scripts/fault_inject.py 로 주입해 high-cpu·slow-response 알림을 확인.",
        "재현 환경은 localhost 이며, 실제 고객망에서의 검증은 하지 못했습니다.",
    ]
    c["caption"] = ("대시보드 캡처(이 개발 PC에서 직접 실행). 가짜 서비스를 멈췄다 켜서 가용률 표에 장애 횟수와 복구 시간이 계산되고, "
                    "local 카드에 이상 탐지 지표(cpu_percent_zscore)가, proc:python 카드에 프로세스 감시 결과가 표시됩니다. "
                    "닫힌 포트(59999)는 일부러 둔 예시용 장애 대상입니다.")
    c["problems"] = [
        ["문제", "원인", "해결"],
        ["서비스가 멈추면 slow-response 알림이 계속 FIRING 으로 남음", "다운된 대상은 latency_ms 가 측정되지 않아 '정상 복귀' 순간이 없음", "대상은 확인됐는데 지표만 없으면 RESOLVED 처리, 테스트 추가"],
        ["쿠버네티스 Pod 가 기동하지 못함", "Deployment 에 command 누락. YAML 구조 테스트로는 잡히지 않았음", "GitHub Actions 의 임시 kind 클러스터 배포에서 발견해 수정"],
        ["위반 2회 → 지표 소실 → 위반 1회가 '3회 연속'으로 합산될 위험", "지표가 사라질 때 연속 카운트를 초기화하지 않음", "대상은 확인됐는데 지표가 없으면 카운트 0 으로 초기화"],
        ["이상 탐지에서 급등이 이어지면 둘째 값부터 z 가 작아짐", "급등 값이 기준(평균)을 끌어올림", "z 가 큰 값은 기준 윈도우에 학습하지 않도록 변경(freeze_z)"],
        ["규칙·이상 탐지 설정 오타가 수집 스레드를 조용히 죽임(대시보드와 /healthz 는 정상으로 보임)", "설정 검증이 스레드 안에서 이루어졌고 예외가 밖으로 드러나지 않음", "시작 전 validate_config 로 검사해 메시지와 함께 중단, 점검 항목별 예외 격리, 회귀 테스트"],
        ["server_check.sh -p 인자에 셸 명령을 넣으면 실행됨", "호스트·포트를 bash -c 문자열에 그대로 끼워 넣음", "수정 전 스크립트에서 파일이 만들어지는 것을 재현해 확인 → 허용 문자 검사 + 위치 인자로 전달, 회귀 테스트"],
        ["실제 사이트가 HTTP 가 아닌 응답을 주거나 URL 에 공백이 있으면 그 대상의 기록이 통째로 사라짐", "예외 처리가 URLError·OSError·ValueError 만 잡고 HTTPException 을 놓침(점검 하나의 실패는 건너뛰도록 해 둔 탓에 오류가 조용히 묻힘)", "HTTPException·UnicodeError 를 up=0 으로 기록, 새로 받은 코드에서 재현 후 수정, 회귀 테스트"],
        ["로그 파일이 교체됐는데 새 파일의 앞부분 줄을 세지 못함", "파일이 작아졌을 때만 회전으로 판단해, 새 파일이 이전 위치보다 크면 앞부분을 건너뜀", "파일 식별자(st_ino)도 비교해 교체되면 처음부터 읽음, 사라졌다 다시 생긴 파일도 처리"],
        ["이상 탐지 입력에 NaN 이 들어가면 이후 모든 z 가 NaN", "NaN 이 평균 계산에 섞임", "유한하지 않은 값은 건너뜀, 테스트 추가"],
    ]
    c["audit_intro"] = ("제출 전에 빠진 부분과 잘못된 주장을 찾으려고 독립적인 검토를 세 번 했습니다. 여러 AI 에이전트가 서로 다른 관점에서 저장소를 읽고 직접 실행해 결과를 보고했고, "
                        "각 발견은 다른 에이전트가 반박을 시도해 재현되지 않으면 버렸습니다. 1차는 공고 요구·와치올 제품 영역·코드·문서 관점(반박된 항목은 아래 표에 따로 적었습니다)이고, "
                        "2차는 GitHub 에서 새로 받은 코드를 대상으로 한 코드 중심 검토입니다. 3차는 화면 JavaScript·보안·Windows/한글 환경·문서 속 명령 실행·로직 관점이며, 보안 관점에서는 재현되는 문제가 나오지 않았습니다. 검증 보고에서 번호가 겹쳐 판정이 뒤섞인 항목은 제가 직접 다시 확인했고 "
                        "직접 재현해 확인했습니다. 이렇게 확인된 문제는 회귀 테스트를 만들어, 수정 전 코드에서는 실패하고 수정 후에는 통과하는 것을 확인했습니다.")
    c["audit"] = [
        ["구분", "내용"],
        ["수정한 것(1차)", "설정 오류가 수집을 조용히 멈추던 문제, 점검 항목 하나의 오류가 전체를 버리던 문제, 셸 명령 주입, 이상 탐지 NaN, k8s ConfigMap 의 이상 탐지 누락, 오래된 테스트 수치(23개)"],
        ["수정한 것(2차)", "HTTP 가 아닌 응답·잘못된 호스트명이 up=0 으로 기록되지 않던 문제, 로그 회전·재생성 때 줄을 놓치던 문제, 알림 저장 실패 시 나머지 알림이 사라지던 문제, 규칙 이름 중복·잘못된 설정 형식 미검증, 가용률의 진행 중 장애 계산, 오래된 값이 정상처럼 보이던 문제, HEAD 요청 미지원, 보관 정리 범위, CI 의 종료코드 검사 오류, 문서의 실행 불가 명령(--save-db 인자 누락)"],
        ["수정한 것(3차)", "점검 시간대 전후의 위반이 이어 붙어 점검 직후 1회 위반으로 알림이 나던 문제, 표본이 1개일 때 진행 중 장애 시간이 0 으로 나오던 문제, BOM 이 붙은 설정 파일 읽기 실패, 도움말 인자로 문서가 다시 빌드되던 도구와 도움말에서 죽던 스크립트, 대시보드의 잘못된 강조 표시·응답 순서 뒤바뀜·사라진 대상 선택 유지, 문서 인용 오류"],
        ["추가한 것", "프로세스·로그 감시, 서비스 가용률, /metrics, 점검 시간대 알림 억제, 추가 서버 지표, 동시 연결 제한, 정기점검 절차, 교육 진행안, 요구사항→설정 매핑 예시"],
        ["반박된 것", "문서가 인용한 CI 실행이 사실과 다르다는 주장, 포트폴리오의 CI 기준 커밋이 틀렸다는 주장, 대시보드 캡처 설명이 근거 없다는 주장(모두 실제 실행·커밋·캡처와 일치해 기각)"],
        ["하지 않은 것", "Docker 컨테이너 상태 점검(이 PC에서 Docker 엔진이 실행 중이 아니라 검증할 수 없어 만들지 않음), SNMP, 통합 로그 수집(SIEM), 토폴로지·트래픽 분석"],
        ["저장소로 입증할 수 없는 것", "현장 방문 경험, 협업, 학력, 자격증 등 개인 사실은 이력서에 따로 적습니다."],
    ]
    c["anomaly_intro"] = ("고정 임계치만으로는 '평소보다 갑자기 튀는' 변화를 잡기 어려워, 지표별 최근 값의 평균·표준편차 대비 z-score 를 계산하는 기능을 추가했습니다. "
                          "결과는 cpu_percent_zscore, latency_ms_zscore 같은 새 지표로 만들어 기존 알림 규칙으로 평가하므로 알림 엔진을 바꾸지 않았습니다.")
    c["anomaly"] = [
        ["항목", "내용"],
        ["방식", "이동 윈도우(기본 30개) 평균·표준편차, 최소 10개가 쌓이면 판단 시작, 표준편차 하한(min_std)으로 사소한 변화 부풀림 방지, 이상값·NaN 은 기준에 학습하지 않음"],
        ["테스트", "충분히 쌓이기 전 무출력 / 급등만 큰 z / 대상·지표별 분리 / 잘못된 설정 거부 / 급등 지속 시 기존 엔진이 FIRING / NaN 무시"],
        ["솔직한 한계", "머신러닝이 아니라 기초 통계입니다. 와치텍이 소개하는 AIOps 의 예측·자동 대응은 구현하지 않았습니다. 재시작하면 기준이 초기화되고, 이상값은 학습하지 않으므로 영구적인 수준 변화는 계속 알림이 납니다."],
    ]
    c["verify"] = [
        ["구분", "결과", "범위"],
        ["로컬 테스트", f"{f.tests}개 실행, 전부 통과 (Windows, Python 3.14)", "실제 로컬 TCP·HTTP 서버·임시 파일·프로세스로 측정, 모킹 최소화"],
        ["GitHub Actions", f"커밋 {f.sha} 에서 {f.ci_jobs}개 작업 모두 성공", "tests(Python 3.10~3.14), bash(shellcheck+실행), docker, kubernetes(kind)"],
        ["Docker", "빌드 → 실행 → /healthz → UID 1000(비 root) → 인증 401/200 확인", "일회용 Ubuntu 러너"],
        ["Kubernetes", "kind 배포, Pod Ready, 자체 점검 up=1, NetworkPolicy 허용/차단과 정책 삭제 대조", "임시 kind 클러스터"],
    ]
    c["langs"] = [
        ["언어", "용도", "줄 수"],
        ["Python", "수집기·알림·이상 탐지·저장·웹 서버, 점검·장애 주입 스크립트, 테스트", f"{f.py:,}"],
        ["Bash", "리눅스 서버 점검, 쿠버네티스 진단 수집", f"{f.sh}"],
        ["YAML", "쿠버네티스 매니페스트, docker-compose, GitHub Actions", f"{f.yaml}"],
        ["HTML/JavaScript", "대시보드(단일 파일)", f"{f.html}"],
        ["SQL", "SQLite 테이블·조회(별도 파일 없이 Python 코드 안의 문자열)", "-"],
    ]
    c["limits"] = [
        "단일 호스트·단일 프로세스 구조이고 SQLite 라 대규모에는 맞지 않습니다. 대시보드 인증은 선택형 Basic 이며 HTTPS·계정 권한은 구현하지 않았습니다.",
        "가용률은 수집 표본에서 추정한 값이라 SLA 계약 산정용이 아닙니다. 프로세스는 이름만 비교하고, 로그 감시는 한 주기에 최대 1 MiB 만 읽습니다.",
        "토폴로지·트래픽 분석, 통합 로그 수집(SIEM), SNMP, Docker 컨테이너 상태 점검은 구현하지 않았습니다. 점검 시간대 억제 중에는 이미 발생한 알림이 조용히 유지되고 점검이 끝난 뒤 복구 알림이 납니다.",
        "확장한다면: SNMP 수집, Docker 컨테이너 점검, 다중 서버 에이전트, HTTPS 와 사용자 권한 순으로 진행하겠습니다.",
        "운영 클러스터(EKS/GKE 등), Ingress, 영구 저장소, kindnet 외 CNI 에서의 동작은 검증하지 못했습니다.",
    ]
    c["screens"] = [
        ("s1_down.jpg", "그림 3. 서비스 중단", "가짜 서비스가 멈추자 8080 대상 카드가 DOWN 으로 바뀌고 가용률 표에 장애 1회·다운타임이 계산됩니다. 카드의 지표 이름(밑줄)은 눌러서 그 지표의 그래프를 볼 수 있습니다."),
        ("s2_firing.jpg", "그림 4. 알림 발생(FIRING)", "2회 연속 실패 뒤 service-down 이 FIRING 으로 기록됩니다. 이 PC 의 디스크 사용률이 91.7% 라 disk-almost-full 도 실제로 발생했습니다."),
        ("s3_resolved.jpg", "그림 5. 복구(RESOLVED)", "서비스가 되살아나면 같은 규칙이 RESOLVED 로 기록되고, 가용률 표에 평균 복구 시간이 채워집니다."),
        ("s4_cpu.jpg", "그림 6. CPU 과부하 - 원지표", "scripts/fault_inject.py cpu 로 CPU 를 100% 근처까지 올렸습니다. local / cpu_percent 그래프가 평소 값에서 계단처럼 올라갑니다."),
        ("s5_zscore.jpg", "그림 7. CPU 과부하 - 이상 탐지 지표", "같은 시점의 cpu_percent_zscore 그래프입니다(최대 29.7). 평소 대비 얼마나 벗어났는지를 보여 줍니다."),
        ("s6_alerts.jpg", "그림 8. 알림 표(이상 탐지 포함)", "cpu-anomaly(z-score 29.719 > 4)가 먼저, 약 7초 뒤 high-cpu(100 > 85)가 FIRING 되었고 앞선 service-down 의 FIRING/RESOLVED 기록도 함께 남아 있습니다."),
    ]
    c["screens_note"] = ("그림 3~8 은 이 개발 PC 에서 앱과 장애 재현 도구를 직접 실행해 찍은 화면입니다. 확인을 빠르게 하려고 수집 주기를 3초로 줄인 임시 설정을 썼고"
                         "(기본 설정은 10초), 가짜 서비스는 30초 정상·30초 중단을 반복했습니다. 한 번의 실행(약 2분)에서 찍은 것이라 시각이 이어집니다.")
    c["scenario_results"] = [
        ["시나리오", "주입 방법", "화면에서 관찰한 결과", "확인하지 못한 것"],
        ["서비스 중단·복구", "scripts/demo_service.py 30 30", "service-down FIRING → RESOLVED, 가용률·평균 복구 시간 계산(그림 3~5)", "실제 고객 서비스에서의 동작"],
        ["응답 지연", "scripts/fault_inject.py slow", "latency_ms 가 약 1,016 으로 올라 slow-response FIRING (임계 500, 3회 연속)", "복구(RESOLVED)까지는 이 실행에서 확인하지 않음"],
        ["CPU 과부하·이상 탐지", "scripts/fault_inject.py cpu", "cpu-anomaly 가 high-cpu 보다 먼저 FIRING, z-score 그래프(그림 6~8)", "부하 종료 후 복구는 이 실행에서 확인하지 않음"],
        ["사전 점검", "scripts/precheck.py", "FAIL 0 / WARN 3 / PASS 6 (WARN 은 일부러 띄우지 않은 대상 포트)", "다른 OS 에서의 결과"],
    ]
    return c
