#!/usr/bin/env bash
# 쿠버네티스 장애 진단 수집 스크립트 (Bash + kubectl)
#
# [이 파일이 하는 일] mini-watchall 이 배포된 네임스페이스의 상태를 한 번에 모아 보여 준다.
#   "Pod 가 안 뜬다 / 계속 재시작한다 / 접속이 안 된다" 같은 문의가 왔을 때 원인을 좁히는 첫 단계를 자동화한 것이다.
# [입력] 첫 번째 인자 = 네임스페이스(기본 miniwatch)   [출력] 진단 정보(읽기 전용 명령만 사용, 아무것도 바꾸지 않음)
# [사용 예]  bash scripts/linux/k8s_diag.sh [네임스페이스]
# [검증 상태] shellcheck 통과. GitHub Actions 의 kind 클러스터에서 실행해 오류 없이 끝나는 것을 확인했다. 운영 클러스터에서는 실행하지 않았다.
#
# 쿠버네티스 장애 확인 순서(일반적인 접근):
#   ① get pods : Pod 상태(Running/Pending/CrashLoopBackOff 등)
#   ② describe : 이벤트(이미지 못 받음, 스케줄 실패, probe 실패 등 "이유"가 여기 나온다)
#   ③ logs     : 앱이 남긴 로그(이전 컨테이너 로그 --previous 포함)
#   ④ endpoints: Service 가 연결할 Pod 가 있는지(비어 있으면 라벨/준비(readiness) 문제)

set -uo pipefail
NS="${1:-miniwatch}"      # ${1:-기본값} = 첫 인자가 없으면 기본값 사용

# kubectl 이 설치되어 있는지 먼저 확인한다. command -v = 명령이 있는지 찾는 표준 방법.
if ! command -v kubectl >/dev/null 2>&1; then
  echo "kubectl 이 설치되어 있지 않습니다. 클러스터에 접속 가능한 PC 에서 실행하세요." >&2
  exit 2
fi

# section 제목 : 구분선과 제목을 출력하는 도우미. 출력이 길어도 어느 단계인지 보이게 한다.
section() { printf "\n==== %s ====\n" "$1"; }

section "1. Pod 상태 (STATUS, RESTARTS 확인)"
kubectl -n "$NS" get pods -o wide

section "2. Deployment 상태 (READY 수가 원하는 수와 같은지)"
kubectl -n "$NS" get deploy miniwatch

section "3. 최근 이벤트 (시간순, 실패 이유가 나오는 곳)"
kubectl -n "$NS" get events --sort-by=.lastTimestamp | tail -n 20

section "4. Pod 상세 (probe 실패/이미지 오류 메시지)"
kubectl -n "$NS" describe pod -l app=miniwatch | sed -n '/Events:/,$p'   # sed -n '/A/,$p' = A 가 나오는 줄부터 끝까지만 출력

section "5. 앱 로그 (최근 50줄)"
kubectl -n "$NS" logs -l app=miniwatch --tail=50

section "6. 이전 컨테이너 로그 (재시작한 경우 원인 확인)"
kubectl -n "$NS" logs -l app=miniwatch --previous --tail=50 2>/dev/null || echo "(이전 컨테이너 없음)"

section "7. Service 연결 대상 (ENDPOINTS 가 비어 있으면 연결 불가)"
kubectl -n "$NS" get svc,endpoints miniwatch

section "8. 네트워크 정책 (통신 차단 여부 확인)"
kubectl -n "$NS" get networkpolicy

echo
echo "접속 확인: kubectl -n $NS port-forward svc/miniwatch 8000:8000  → 브라우저 http://127.0.0.1:8000"
