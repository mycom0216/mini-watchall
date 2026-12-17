#!/usr/bin/env bash
# 리눅스 서버 환경 점검 스크립트 (Bash)
#
# [이 파일이 하는 일] 서버(리눅스)에 모니터링을 설치·운영하기 전후에, 서버·네트워크·보안 기초 상태를 항목별로 점검해
#   PASS / WARN / FAIL 로 알려 준다. scripts/precheck.py 의 리눅스 셸 버전이다(현장 서버에 Python 환경이 없어도 쓰도록).
# [입력] 옵션: -p 점검할 TCP 포트 "호스트:포트" (여러 번 가능), -d 조회할 도메인 (여러 번 가능), -c 설정파일 경로
# [출력] 항목별 결과 한 줄씩, 마지막에 요약. 종료코드: FAIL 이 하나라도 있으면 1, 없으면 0
# [사용 예]  bash scripts/linux/server_check.sh -p 127.0.0.1:8000 -d example.com -c config.json
# [검증 상태] shellcheck 통과. GitHub Actions 의 Ubuntu 에서 실행해 모든 항목(메모리·부하·디스크·TCP·DNS·권한·root)이 동작함을 확인했다. 현장 서버에서는 실행하지 않았다.
#
# [왜 Bash 인가] 리눅스 서버에는 거의 항상 Bash 와 기본 도구(df, /proc)가 있어 추가 설치 없이 바로 점검할 수 있다.
#   현장 기술지원에서 "일단 서버에 들어가 상태부터 본다"는 업무에 맞는 언어다.

# set 옵션 설명:
#   -u : 정의하지 않은 변수를 쓰면 오류로 멈춘다(오타로 빈 값이 쓰이는 사고 방지)
#   -o pipefail : 파이프(a | b) 중간 명령이 실패해도 실패로 취급한다
# (-e 는 일부러 쓰지 않는다. 점검 하나가 실패해도 나머지 점검을 계속 해야 하기 때문이다.)
set -uo pipefail

# 기준값(예시). 표준이 아니라 이 프로젝트가 정한 값이며 precheck.py 와 같게 맞춘다.
MIN_FREE_MEM_MB=256
MIN_FREE_DISK_GB=1
CONF_FILE="config.json"
PORTS=()       # 배열(array): 값을 여러 개 담는 Bash 변수. () 는 빈 배열
DOMAINS=()

PASS_N=0; WARN_N=0; FAIL_N=0   # 결과 개수 카운터

# report 레벨 항목 상세 : 결과를 한 줄 출력하고 개수를 센다.
# $1 $2 $3 = 함수에 넘겨받은 첫/두/세 번째 인자.  printf "%-4s" = 4칸 폭 왼쪽 정렬.
report() {
  local level="$1" item="$2" detail="$3"
  printf "[%-4s] %s: %s\n" "$level" "$item" "$detail"
  case "$level" in            # case = 값에 따라 분기하는 Bash 문법(;; 로 각 분기를 끝낸다)
    PASS) PASS_N=$((PASS_N + 1)) ;;    # $(( )) = 정수 계산
    WARN) WARN_N=$((WARN_N + 1)) ;;
    FAIL) FAIL_N=$((FAIL_N + 1)) ;;
  esac
}

# getopts = 명령행 옵션(-p 값 형태)을 하나씩 읽는 Bash 내장 기능. "p:d:c:" 의 콜론은 "값이 따라온다"는 뜻.
while getopts "p:d:c:" opt; do
  case "$opt" in
    p) PORTS+=("$OPTARG") ;;     # OPTARG = 방금 읽은 옵션의 값. += 로 배열 끝에 추가
    d) DOMAINS+=("$OPTARG") ;;
    c) CONF_FILE="$OPTARG" ;;
    *) echo "사용법: $0 [-p 호스트:포트]... [-d 도메인]... [-c 설정파일]" >&2; exit 2 ;;
  esac
done

# ---- 1) 서버: 운영체제 / 부하 / 메모리 / 디스크 ----
# uname -sr = 커널 이름과 버전. 리눅스가 아니면 WARN(이 스크립트는 리눅스용).
os="$(uname -sr)"
if [ "$(uname -s)" = "Linux" ]; then report PASS "운영체제" "$os"; else report WARN "운영체제" "$os (리눅스가 아님: 일부 항목이 다르게 동작할 수 있음)"; fi

# /proc = 리눅스 커널이 현재 상태를 "파일처럼" 보여 주는 가상 폴더. /proc/loadavg 의 앞 세 숫자는 최근 1/5/15분 평균 부하.
if [ -r /proc/loadavg ]; then
  read -r l1 l5 l15 _ < /proc/loadavg          # read = 한 줄을 읽어 공백 기준으로 변수에 나눠 담는다
  cores="$(nproc 2>/dev/null || echo 1)"        # nproc = CPU 코어 수. 실패하면 1 로 가정
  # 부하(load)가 코어 수보다 크면 CPU 가 일을 다 못 처리하고 줄 서 있다는 뜻. awk 로 소수 비교(Bash 는 소수 계산을 못 한다).
  if awk -v a="$l1" -v c="$cores" 'BEGIN{exit !(a > c)}'; then
    report WARN "CPU 부하" "1분 평균 $l1 > 코어 $cores 개 (5분 $l5, 15분 $l15)"
  else
    report PASS "CPU 부하" "1분 평균 $l1 / 코어 $cores 개 (5분 $l5, 15분 $l15)"
  fi
else
  report WARN "CPU 부하" "/proc/loadavg 를 읽을 수 없음"
fi

# MemAvailable = "새 프로그램이 쓸 수 있는 메모리"(kB 단위). 캐시처럼 회수 가능한 부분을 포함해 free 값보다 실제에 가깝다.
if [ -r /proc/meminfo ]; then
  mem_kb="$(awk '/^MemAvailable:/ {print $2}' /proc/meminfo)"
  if [ -n "$mem_kb" ]; then
    mem_mb=$((mem_kb / 1024))
    if [ "$mem_mb" -ge "$MIN_FREE_MEM_MB" ]; then lv=PASS; else lv=FAIL; fi
    report "$lv" "여유 메모리" "${mem_mb} MB (최소 ${MIN_FREE_MEM_MB} MB)"
  else
    report WARN "여유 메모리" "MemAvailable 항목이 없음"
  fi
fi

# df -P / : 루트(/) 파일시스템 용량. -P = 출력 형식을 한 줄로 고정(POSIX). 4번째 칸이 사용 가능 용량(KB).
free_kb="$(df -P / 2>/dev/null | awk 'NR==2 {print $4}')"
# 사용률은 df 의 "Use%" 칸 대신 (사용량 / (사용량+여유))로 직접 계산한다. 환경마다 df 출력 칸 배치가 달라 칸 번호에 의존하지 않으려는 것이다.
use_pct="$(df -P / 2>/dev/null | awk 'NR==2 && ($3+$4)>0 {printf "%d", $3*100/($3+$4)}')"
if [ -n "$free_kb" ]; then
  free_gb=$((free_kb / 1024 / 1024))
  if [ "$free_gb" -ge "$MIN_FREE_DISK_GB" ]; then lv=PASS; else lv=FAIL; fi
  report "$lv" "디스크 여유(/)" "${free_gb} GB 여유, 사용률 ${use_pct}% (최소 ${MIN_FREE_DISK_GB} GB)"
fi

# ---- 2) 네트워크: TCP 포트 연결 / DNS ----
# bash 의 /dev/tcp/호스트/포트 = 그 주소로 TCP 연결을 시도하는 Bash 내장 기능(별도 nc/telnet 설치 불필요).
# timeout 2 = 2초 안에 안 되면 포기(방화벽이 패킷을 조용히 버리면 끝없이 기다리므로).
for hp in "${PORTS[@]+"${PORTS[@]}"}"; do        # 배열이 비어 있어도 -u 옵션에서 오류가 나지 않게 하는 관용 표기
  host="${hp%:*}"; port="${hp##*:}"              # ${변수%:*} = 마지막 ':' 뒤를 제거, ${변수##*:} = 마지막 ':' 앞을 제거
  # 보안: 호스트·포트를 bash -c 문자열에 끼워 넣으면 -p '127.0.0.1;명령#:80' 같은 입력이 그대로 실행된다(감사에서 재현).
  # 그래서 (1) 허용 문자만 통과시키고 (2) 값은 명령 문자열이 아니라 위치 인자($1,$2)로 넘긴다.
  # 콜론이 없는 값(-p 8000)은 호스트=포트=8000 으로 잘못 해석되므로 형식 오류로 처리한다.
  if ! [[ "$hp" == *:* && "$host" =~ ^[A-Za-z0-9._:-]+$ && "$port" =~ ^[0-9]{1,5}$ ]]; then
    report FAIL "TCP $hp" "형식 오류: 호스트는 영문·숫자·.-_: 만, 포트는 숫자만 허용(-p 호스트:포트)"
    continue
  fi
  # 작은따옴표 안의 $1 $2 는 안쪽 bash 가 위치 인자로 확장하는 것이 의도다(바깥 셸이 확장하면 주입이 가능해진다).
  # shellcheck disable=SC2016
  if timeout 2 bash -c 'exec 3<>"/dev/tcp/$1/$2"' _ "$host" "$port" 2>/dev/null; then
    report PASS "TCP $host:$port" "연결 성공"
  else
    report WARN "TCP $host:$port" "연결 실패 → 서비스 중지 또는 방화벽 확인 필요"
  fi
done

# getent hosts 이름 = 시스템 설정(/etc/hosts, DNS)을 따라 이름을 IP 로 바꿔 본다. 실패하면 종료코드가 0 이 아니다.
for dom in "${DOMAINS[@]+"${DOMAINS[@]}"}"; do
  if ! command -v getent >/dev/null 2>&1; then   # getent 자체가 없으면 "해석 실패"가 아니라 "점검 불가"로 알린다
    report WARN "DNS $dom" "getent 명령이 없어 점검하지 못함"
    continue
  fi
  if ip="$(getent hosts "$dom" 2>/dev/null | awk 'NR==1 {print $1}')" && [ -n "$ip" ]; then
    report PASS "DNS $dom" "$ip"
  else
    report WARN "DNS $dom" "이름 해석 실패 → DNS 서버 설정(/etc/resolv.conf) 확인"
  fi
done

# ---- 3) 보안 기초: 설정 파일 권한 / root 실행 ----
# 파일 권한 숫자(예: 644) = 소유자/그룹/기타 사용자의 읽기(4)·쓰기(2)·실행(1) 합. 마지막 자리가 "기타 사용자"다.
# 기타 사용자에게 쓰기(2)가 열려 있으면 아무나 설정을 바꿀 수 있어 위험하다.
if [ -f "$CONF_FILE" ]; then
  mode="$(stat -c %a "$CONF_FILE" 2>/dev/null || echo "")"
  if [ -n "$mode" ]; then
    other="${mode: -1}"                          # 권한 숫자의 마지막 한 자리
    if [ $((other & 2)) -ne 0 ]; then            # & = 비트 AND. 2 비트가 켜져 있으면 쓰기 허용
      report FAIL "설정 파일 권한" "$CONF_FILE 이 모든 사용자에게 쓰기 허용($mode) → chmod o-w 로 제한"
    else
      report PASS "설정 파일 권한" "$CONF_FILE ($mode)"
    fi
  fi
else
  report WARN "설정 파일" "$CONF_FILE 없음"
fi

# id -u = 현재 사용자 번호. 0 이 root(모든 권한). 모니터링 프로그램은 일반 사용자로 실행하는 것이 안전하다(최소 권한 원칙).
if [ "$(id -u)" -eq 0 ]; then
  report WARN "실행 사용자" "root 로 실행 중 → 모니터링 프로그램은 일반 사용자로 실행 권장"
else
  report PASS "실행 사용자" "$(id -un) (root 아님)"
fi

echo
echo "요약: FAIL $FAIL_N / WARN $WARN_N / PASS $PASS_N"
[ "$FAIL_N" -eq 0 ]       # 마지막 명령의 결과가 곧 종료코드: FAIL 이 0 개면 0(성공), 아니면 1
