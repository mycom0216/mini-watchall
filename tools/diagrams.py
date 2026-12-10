"""문서용 다이어그램(구조도·순서도·ERD)을 PNG 로 그리는 모듈.

[이 파일이 하는 일] matplotlib 로 박스와 화살표를 그려 docs/deliverables/img/*.png 를 만든다.
[입력] 없음 (좌표와 문구는 이 파일에 직접 정의)
[출력] PNG 이미지 5개 — arch / flow_main / flow_alert / flow_support / erd
[연결되는 파일] tools/build_docs.py 가 이 이미지를 PDF·PPTX 에 삽입한다.

왜 이미지로 그리는가: PDF 와 PPTX 두 형식에 똑같은 그림을 넣어야 하는데, 이미지(PNG)는
어디서나 동일하게 보이고 별도 그림 도구(Visio 등) 없이 코드로 재현할 수 있기 때문이다.
"""
from __future__ import annotations

import os

import matplotlib

matplotlib.use("Agg")  # 화면 창 없이 파일로만 그리는 백엔드 (서버·자동화 환경에서 필수)
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import font_manager  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Polygon, Rectangle  # noqa: E402

# 한글이 깨지지 않도록 Windows 기본 한글 글꼴(맑은 고딕)을 등록한다.
_FONT = "C:/Windows/Fonts/malgun.ttf"
_FONT_BOLD = "C:/Windows/Fonts/malgunbd.ttf"
font_manager.fontManager.addfont(_FONT)
font_manager.fontManager.addfont(_FONT_BOLD)
plt.rcParams["font.family"] = "Malgun Gothic"
plt.rcParams["axes.unicode_minus"] = False  # 마이너스 기호가 네모로 깨지는 문제 방지

# 색상 팔레트 (문서 전체에서 같은 의미는 같은 색)
C_PROC = "#dbeafe"   # 처리(Process): 연한 파랑
C_DEC = "#fef3c7"    # 판단(Decision): 연한 노랑
C_TERM = "#dcfce7"   # 시작/끝(Terminator): 연한 초록
C_DATA = "#fce7f3"   # 데이터 저장소: 연한 분홍
C_EDGE = "#1e3a8a"   # 테두리/화살표: 진한 파랑


def _canvas(w: float, h: float):
    """가로 w, 세로 h(단위: 임의 좌표) 크기의 빈 도화지를 만든다."""
    fig, ax = plt.subplots(figsize=(w / 10, h / 10), dpi=150)
    ax.set_xlim(0, w)
    ax.set_ylim(0, h)
    ax.axis("off")
    ax.set_aspect("equal")
    return fig, ax


def _box(ax, cx, cy, w, h, text, kind="proc", fs=9):
    """도형 하나를 중심(cx, cy)에 그린다. kind: proc(사각)/dec(마름모)/term(둥근)/data(분홍 사각)."""
    if kind == "dec":
        ax.add_patch(Polygon([(cx, cy + h / 2), (cx + w / 2, cy), (cx, cy - h / 2), (cx - w / 2, cy)],
                             closed=True, fc=C_DEC, ec=C_EDGE, lw=1.2))
    elif kind == "term":
        ax.add_patch(FancyBboxPatch((cx - w / 2, cy - h / 2), w, h, boxstyle="round,pad=0,rounding_size=%s" % (h / 2),
                                    fc=C_TERM, ec=C_EDGE, lw=1.2))
    else:
        color = C_DATA if kind == "data" else C_PROC
        ax.add_patch(Rectangle((cx - w / 2, cy - h / 2), w, h, fc=color, ec=C_EDGE, lw=1.2))
    ax.text(cx, cy, text, ha="center", va="center", fontsize=fs, linespacing=1.3)


def _arrow(ax, p1, p2, label="", fs=8, rad=0.0):
    """p1 에서 p2 로 화살표를 그린다. label 은 화살표 중간에 붙는 글(예: 예/아니오)."""
    ax.add_patch(FancyArrowPatch(p1, p2, arrowstyle="-|>", mutation_scale=12, color=C_EDGE, lw=1.2,
                                 connectionstyle=f"arc3,rad={rad}"))
    if label:
        ax.text((p1[0] + p2[0]) / 2 + 2, (p1[1] + p2[1]) / 2 + 2, label, fontsize=fs, color="#b91c1c", fontweight="bold")


def _poly(ax, pts, label="", fs=8, label_at=0):
    """꺾인 선: pts 의 점들을 선으로 잇고 마지막 구간에만 화살촉을 단다(다른 도형을 피해 돌아가는 연결선용)."""
    for a, b in zip(pts[:-2], pts[1:-1]):
        ax.plot([a[0], b[0]], [a[1], b[1]], color=C_EDGE, lw=1.2)
    _arrow(ax, pts[-2], pts[-1])
    if label:
        a, b = pts[label_at], pts[label_at + 1]
        ax.text((a[0] + b[0]) / 2 + 2, (a[1] + b[1]) / 2 + 2, label, fontsize=fs, color="#b91c1c", fontweight="bold")


def _save(fig, outdir, name):
    path = os.path.join(outdir, name)
    fig.savefig(path, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return path


# ---------------------------------------------------------------------------
def arch(outdir):
    """시스템 구성도: 수집 스레드 → SQLite → 웹 서버 → 브라우저."""
    fig, ax = _canvas(160, 100)
    _box(ax, 25, 85, 40, 10, "config.json\n(대상·규칙)", "data")
    _box(ax, 25, 62, 44, 18, "수집 스레드 (__main__.py)\ncollectors.py 측정\n→ 저장 → 알림 평가", "proc")
    _box(ax, 25, 33, 44, 14, "alerts.py\n임계치 규칙·상태 기계", "proc")
    _box(ax, 80, 62, 36, 18, "SQLite (storage.py)\nmetrics · alerts\nassets · inspections", "data")
    _box(ax, 80, 33, 36, 14, "웹훅 (선택)\nSlack/Teams 호환", "proc")
    _box(ax, 128, 62, 38, 18, "웹 서버 (webapp.py)\nJSON API + 정적 HTML", "proc")
    _box(ax, 128, 33, 38, 14, "브라우저 대시보드\n(5초마다 폴링)", "term")
    _box(ax, 128, 88, 38, 10, "대상: 서버 자원 · TCP\nHTTP · DNS", "term", 8)
    _box(ax, 80, 12, 44, 10, "precheck.py → inspections (예방점검)", "proc", 8)
    _arrow(ax, (25, 80), (25, 71))
    _arrow(ax, (25, 53), (25, 40))
    _arrow(ax, (47, 62), (62, 62), "저장")
    _arrow(ax, (47, 33), (62, 33), "이벤트")
    _arrow(ax, (110, 62), (80 + 18, 62))
    _arrow(ax, (128, 53), (128, 40), "JSON")
    _arrow(ax, (128, 83), (47, 66), "측정", rad=0.18)
    _arrow(ax, (80, 17), (80, 53))
    return _save(fig, outdir, "arch.png")


def flow_main(outdir):
    """순서도 1: 수집 주기 전체 흐름 (__main__.py collect_loop)."""
    fig, ax = _canvas(120, 200)
    _box(ax, 60, 192, 40, 9, "시작 (python -m miniwatch)", "term")
    _box(ax, 60, 174, 56, 10, "config.json 읽기 · DB 열기 · 자산 등록", "proc")
    _box(ax, 60, 156, 56, 10, "수집 스레드 + 웹 서버 시작", "proc")
    _box(ax, 60, 138, 56, 10, "서버 자원·TCP·HTTP·DNS 점검 수행", "proc")
    _box(ax, 60, 120, 56, 10, "측정값(Sample)을 DB 에 저장", "data")
    _box(ax, 60, 100, 56, 14, "상태가 바뀐 규칙이 있는가?", "dec")
    _box(ax, 100, 80, 36, 10, "알림 이력 기록\n+ 로그 + 웹훅", "proc", 8)
    _box(ax, 60, 62, 56, 14, "마지막 정리 후 1시간 지났는가?", "dec")
    _box(ax, 100, 44, 36, 10, "보관기간 지난\n측정값 삭제", "proc", 8)
    _box(ax, 60, 26, 56, 10, "남은 시간만큼 대기 (interval_sec)", "proc")
    _box(ax, 60, 8, 40, 9, "Ctrl+C → 종료", "term")
    for a, b in [((60, 187), (60, 179)), ((60, 169), (60, 161)), ((60, 151), (60, 143)),
                 ((60, 133), (60, 125)), ((60, 115), (60, 107))]:
        _arrow(ax, a, b)
    _arrow(ax, (88, 100), (100, 85), "예")
    _arrow(ax, (60, 93), (60, 69), "아니오")
    _arrow(ax, (100, 75), (80, 65), rad=-0.2)
    _arrow(ax, (88, 62), (100, 49), "예")
    _arrow(ax, (60, 55), (60, 31), "아니오")
    _arrow(ax, (100, 39), (80, 28), rad=-0.2)
    _arrow(ax, (60, 21), (60, 13), "종료 신호")
    _poly(ax, [(32, 26), (14, 26), (14, 138), (32, 138)], "다음 주기", label_at=1)
    return _save(fig, outdir, "flow_main.png")


def flow_alert(outdir):
    """순서도 2: 알림 상태 기계 (alerts.py evaluate)."""
    fig, ax = _canvas(160, 150)
    _box(ax, 40, 142, 50, 9, "측정값 1건 (규칙·대상)", "term")
    _box(ax, 40, 122, 50, 14, "규칙을 위반했는가?\n(예: cpu > 85)", "dec")
    _box(ax, 105, 122, 40, 10, "연속 위반 횟수 +1", "proc", 8)
    _box(ax, 105, 100, 44, 14, "횟수 ≥ for_count\n이고 FIRING 아님?", "dec", 8)
    _box(ax, 105, 76, 40, 10, "FIRING 이벤트 발생", "proc", 8)
    _box(ax, 40, 100, 40, 10, "연속 횟수를 0 으로", "proc", 8)
    _box(ax, 40, 78, 44, 14, "이미 FIRING 이었는가?", "dec", 8)
    _box(ax, 40, 54, 40, 10, "RESOLVED 이벤트 발생", "proc", 8)
    _box(ax, 105, 40, 44, 14, "FIRING 중인데 지표가\n사라졌고 대상은 확인됨?", "dec", 7)
    _box(ax, 105, 16, 40, 10, "RESOLVED (지표 소실)", "proc", 8)
    _box(ax, 50, 8, 50, 9, "다음 측정값으로", "term")
    _arrow(ax, (40, 137), (40, 129))
    _arrow(ax, (65, 122), (85, 122), "예")
    _arrow(ax, (40, 115), (40, 105), "아니오")
    _arrow(ax, (105, 117), (105, 107))
    _arrow(ax, (105, 93), (105, 81), "예")
    _arrow(ax, (40, 95), (40, 85))
    _arrow(ax, (40, 71), (40, 59), "예")
    _poly(ax, [(18, 78), (8, 78), (8, 8), (25, 8)], "아니오", label_at=0)
    _poly(ax, [(127, 100), (150, 100), (150, 8), (75, 8)], "아니오(유지·무알림)", label_at=1)
    _arrow(ax, (105, 71), (105, 47))
    _arrow(ax, (105, 33), (105, 21), "예")
    _poly(ax, [(127, 40), (150, 40)], "", label_at=0) if False else ax.plot([127, 150], [40, 40], color=C_EDGE, lw=1.2)
    ax.text(129, 42, "아니오", fontsize=8, color="#b91c1c", fontweight="bold")
    _arrow(ax, (40, 49), (40, 12.5))
    _arrow(ax, (85, 16), (72, 12.5))
    return _save(fig, outdir, "flow_alert.png")


def flow_support(outdir):
    """순서도 3: 현장 기술지원 업무 흐름 (공고의 담당 업무 ①~⑤)."""
    fig, ax = _canvas(170, 120)
    xs = [18, 51, 85, 119, 152]
    labels = ["① 요구사항 분석\n구축 방향 협의\n(INSTALL 0장)", "② 납품·설치\n초기 설정\n(INSTALL 2장)",
              "③ 환경 점검\n기술 검토\n(precheck.py)", "④ 유지보수\n정기점검·장애 대응\n(RUNBOOK)",
              "⑤ 문의 대응\n고객 교육\n(CUSTOMER_GUIDE)"]
    for x, t in zip(xs, labels):
        _box(ax, x, 80, 28, 22, t, "proc", 8)
    for a, b in zip(xs, xs[1:]):
        _arrow(ax, (a + 14, 80), (b - 14, 80))
    _box(ax, 85, 40, 60, 14, "장애 발생?  → 대시보드 알림 확인 → 지표 대조\n→ 원인 범위 좁힘 → 조치 → RESOLVED 확인", "dec", 8)
    _arrow(ax, (119, 69), (100, 47))
    _arrow(ax, (85, 33), (85, 18), "기록·보고")
    _box(ax, 85, 10, 40, 9, "고객 보고 · 재발 방지", "term", 8)
    return _save(fig, outdir, "flow_support.png")


def erd(outdir):
    """ERD: assets / metrics / alerts / inspections 네 테이블과 관계."""
    fig, ax = _canvas(170, 110)

    def table(x, y, name, cols, w=44, color="#e0f2fe"):
        """표 모양 엔터티를 그린다. cols: [(칼럼명, 타입, 키표시)]. 왼쪽 위 모서리가 (x, y)."""
        h = 8 + 6 * len(cols)
        ax.add_patch(Rectangle((x, y - h), w, h, fc="white", ec=C_EDGE, lw=1.3))
        ax.add_patch(Rectangle((x, y - 8), w, 8, fc=color, ec=C_EDGE, lw=1.3))
        ax.text(x + w / 2, y - 4, name, ha="center", va="center", fontsize=10, fontweight="bold")
        for i, (c, t, k) in enumerate(cols):
            yy = y - 8 - 6 * (i + 0.5)
            ax.text(x + 2, yy, f"{k:<3}{c}", fontsize=8, va="center", fontweight="bold" if k else "normal")
            ax.text(x + w - 2, yy, t, fontsize=8, va="center", ha="right", color="#475569")
        return (x, y, w, h)

    table(4, 104, "assets (감시 대상)", [("target", "TEXT", "PK"), ("kind", "TEXT", ""),
                                       ("description", "TEXT", ""), ("registered_ts", "REAL", "")])
    table(62, 104, "metrics (측정값)", [("ts", "REAL", ""), ("target", "TEXT", "FK*"), ("name", "TEXT", ""),
                                      ("value", "REAL", "")], color="#dcfce7")
    table(62, 56, "alerts (알림 이력)", [("id", "INTEGER", "PK"), ("ts", "REAL", ""), ("rule", "TEXT", ""),
                                       ("target", "TEXT", "FK*"), ("state", "TEXT", ""),
                                       ("severity", "TEXT", ""), ("message", "TEXT", "")], color="#fee2e2")
    table(118, 104, "inspections (예방점검)", [("id", "INTEGER", "PK"), ("ts", "REAL", ""), ("run_id", "TEXT", ""),
                                             ("item", "TEXT", ""), ("level", "TEXT", ""),
                                             ("detail", "TEXT", "")], color="#fef3c7")
    # 관계선: assets 1 ── N metrics, assets 1 ── N alerts (논리적 관계)
    _arrow(ax, (48, 87), (62, 87))
    ax.text(49, 89, "1", fontsize=9, fontweight="bold")
    ax.text(57, 89, "N", fontsize=9, fontweight="bold")
    _poly(ax, [(26, 72), (26, 27), (62, 27)])
    ax.text(28, 68, "1", fontsize=9, fontweight="bold")
    ax.text(55, 29, "N", fontsize=9, fontweight="bold")
    ax.text(4, 14, "* FK* = 논리적 외래키 (SQLite FOREIGN KEY 제약은 걸지 않음: 대상이 삭제·변경돼도\n  과거 측정·알림 이력을 보존하기 위함). inspections 는 다른 테이블과 독립.",
            fontsize=8, color="#475569", va="top")
    return _save(fig, outdir, "erd.png")


def build_all(outdir):
    os.makedirs(outdir, exist_ok=True)
    return {f.__name__: f(outdir) for f in (arch, flow_main, flow_alert, flow_support, erd)}


if __name__ == "__main__":
    print(build_all("docs/deliverables/img"))
