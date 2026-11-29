from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    KeepTogether,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)
from reportlab.pdfgen import canvas


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "output" / "pdf"
OUTPUT.mkdir(parents=True, exist_ok=True)

FONT_PATH = "/System/Library/Fonts/Supplemental/AppleGothic.ttf"
pdfmetrics.registerFont(TTFont("Korean", FONT_PATH))

NAVY = colors.HexColor("#0A2F6F")
NAVY_DEEP = colors.HexColor("#071E48")
BLUE = colors.HexColor("#164A9F")
ACCENT = colors.HexColor("#CF1F64")
INK = colors.HexColor("#172033")
MUTED = colors.HexColor("#657086")
LINE = colors.HexColor("#DDE4EE")
SOFT = colors.HexColor("#F4F7FB")
GREEN = colors.HexColor("#087C62")


def header_footer(canv, doc, title):
    width, height = A4
    canv.saveState()
    canv.setFillColor(NAVY_DEEP)
    canv.rect(0, height - 16 * mm, width, 16 * mm, fill=1, stroke=0)
    canv.setFillColor(colors.white)
    canv.setFont("Korean", 9)
    canv.drawString(18 * mm, height - 10 * mm, "KDU  |  경동대학교 셔틀버스 예약 시스템")
    canv.setFillColor(MUTED)
    canv.setFont("Korean", 8)
    canv.drawString(18 * mm, 10 * mm, title)
    canv.drawRightString(width - 18 * mm, 10 * mm, f"{doc.page}")
    canv.setStrokeColor(LINE)
    canv.line(18 * mm, 14 * mm, width - 18 * mm, 14 * mm)
    canv.restoreState()


def build_verification_record():
    path = OUTPUT / "경동대학교_셔틀_검증기록.pdf"
    doc = BaseDocTemplate(
        str(path), pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
        topMargin=25 * mm, bottomMargin=20 * mm, title="경동대학교 셔틀버스 예약 시스템 검증 기록",
    )
    frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id="normal")
    doc.addPageTemplates([PageTemplate(id="record", frames=frame, onPageEnd=lambda c, d: header_footer(c, d, "통합 검증 기록"))])

    styles = getSampleStyleSheet()
    title = ParagraphStyle("TitleKR", parent=styles["Title"], fontName="Korean", fontSize=24, leading=32, textColor=NAVY_DEEP, alignment=TA_LEFT, spaceAfter=7 * mm)
    subtitle = ParagraphStyle("SubtitleKR", parent=styles["Normal"], fontName="Korean", fontSize=9.5, leading=16, textColor=MUTED, spaceAfter=9 * mm)
    h1 = ParagraphStyle("H1KR", parent=styles["Heading1"], fontName="Korean", fontSize=15, leading=22, textColor=NAVY, spaceBefore=5 * mm, spaceAfter=3 * mm)
    h2 = ParagraphStyle("H2KR", parent=styles["Heading2"], fontName="Korean", fontSize=11, leading=17, textColor=ACCENT, spaceBefore=3 * mm, spaceAfter=2 * mm)
    body = ParagraphStyle("BodyKR", parent=styles["BodyText"], fontName="Korean", fontSize=9.2, leading=16, textColor=INK, wordWrap="CJK", spaceAfter=2 * mm)
    small = ParagraphStyle("SmallKR", parent=body, fontSize=8, leading=12)
    table_head = ParagraphStyle("TableHead", parent=small, textColor=colors.white, alignment=TA_CENTER)
    table_body = ParagraphStyle("TableBody", parent=small, fontSize=7.5, leading=11)

    story = [
        Spacer(1, 5 * mm),
        Paragraph("3주차 - 최종 통합 검증 기록", title),
        Paragraph("경동대학교 소프트웨어학과 · 셔틀버스 예약 시스템", subtitle),
        Table([[Paragraph("검증 범위", small), Paragraph("예약·취소·왕복 좌석·양도·로그인·무료/유료 노쇼·데이터 생성", body)],
               [Paragraph("검증 방식", small), Paragraph("임시 SQLite DB 자동 테스트 + 실제 DB 무결성 검사 + 화면 응답 검사", body)],
               [Paragraph("최종 결과", small), Paragraph("자동 테스트 16개 전체 통과 / SQLite integrity_check: ok", body)]],
              colWidths=[32 * mm, 128 * mm], style=TableStyle([
                  ("BACKGROUND", (0, 0), (0, -1), SOFT), ("TEXTCOLOR", (0, 0), (0, -1), NAVY),
                  ("FONTNAME", (0, 0), (-1, -1), "Korean"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                  ("GRID", (0, 0), (-1, -1), .5, LINE), ("LEFTPADDING", (0, 0), (-1, -1), 8),
                  ("RIGHTPADDING", (0, 0), (-1, -1), 8), ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
              ])),
        Paragraph("1. 검증 목적", h1),
        Paragraph("초기 AI 코드가 요구사항을 실제로 만족하는지 확인하고, 로컬 테스트에서 발견된 문제를 코드와 데이터베이스 수준에서 수정했다. 검증은 실제 shuttle_bus.db와 분리된 임시 데이터베이스에서 반복 가능하게 수행했다.", body),
        Paragraph("2. AI 초안 대비 수정 내역", h1),
    ]

    rows = [
        ("동시 예약", "정원 조건부 갱신은 있었지만 잠금 전 상태 조회와 오래된 탑승 순번 계산이 남아 있었다.", "전체 발권 흐름을 BEGIN IMMEDIATE로 보호하고 갱신된 booked_count를 다시 읽어 순번을 발급했다.", "정원 1석에 동시 요청 2건 중 1건만 성공"),
        ("취소 복구", "잠금 전에 예약 상태를 읽어 동시 취소 시 정원이 두 번 복구될 수 있었다.", "상태 조회 전 잠금, RESERVED 조건부 변경 성공 시에만 정원·좌석을 복구했다.", "취소 후 booked_count가 정확히 0으로 복구"),
        ("유료 좌석", "좌석 선점은 조건부였으나 전체 정원 재검사가 부족했다.", "좌석 점유와 정원 증가를 같은 트랜잭션으로 묶고 정원 조건을 재검사했다.", "같은 좌석의 두 번째 요청 차단"),
        ("유료 왕복", "등교편만 존재해 하교 좌석이 보장되지 않았다.", "등교 예약 시 같은 좌석의 17:30 하교편을 한 트랜잭션으로 함께 발권한다.", "왕복 그룹과 같은 좌석 확보 확인"),
        ("하교 단독", "남은 유료 하교 좌석을 이용할 수 없었다.", "아침 등교편 출발 뒤 남은 17:30 좌석만 단독 예약에 개방했다.", "오픈 전 차단·출발 후 성공"),
        ("유료권 양도", "예약자를 변경할 기능이 없었다.", "등록 학생의 학번·이름·기존 예약을 검증한다. 유료권만 허용하고 무료권은 차단한다.", "오정보·무료 양도 차단, 왕복 이전"),
        ("시간·배차", "검사 함수는 있었지만 과거 및 없는 배차의 반복 검증이 없었다.", "존재·활성·예약 오픈·출발 시각 검사를 자동 테스트에 포함했다.", "과거/없는 배차 모두 차단"),
        ("로그인", "기존 학번에 다른 이름을 입력해도 로그인되고 임의 형식 학번도 등록됐다.", "8자리 숫자 학번과 이름 형식을 검사하고 기존 학번의 이름 일치를 요구했다.", "형식 오류와 이름 불일치 차단"),
        ("중복 예약", "앱 검사와 DB 인덱스는 있었지만 자동 검증이 없었다.", "날짜·방향 기준 1회 제한을 서비스와 DB 양쪽에서 검증했다.", "같은 날 두 번째 등교 예약 차단"),
        ("노쇼", "처리 함수만 존재해 실제로 자동 실행되지 않았다.", "무료 노쇼만 누적하고 3회부터 7일간 무료 예약을 제한한다. 유료는 제외한다.", "무료 제재·유료 횟수 미증가"),
        ("날짜 변경", "시드 당시 이틀만 생성되어 날짜가 지나면 배차 목록이 비었다.", "현재 날짜 기준 이틀의 배차·유료 좌석을 중복 없이 자동 보충한다.", "현재/다음 날짜 배차 자동 생성"),
        ("재초기화", "시드를 다시 실행하면 노선·시간표가 중복될 수 있었다.", "고유 인덱스와 INSERT OR IGNORE로 초기화를 멱등화했다.", "유료 왕복 추가 후에도 중복 없음"),
        ("화면·실행", "서버 실행부, 좌석 Jinja 문법, 취소·체크인 주소가 불일치했다.", "5001 포트 실행, 템플릿 문법, 식별자 포함 POST 라우트를 수정했다.", "주요 화면과 CSS 정상 응답"),
    ]
    data = [[Paragraph(x, table_head) for x in ("항목", "초기 상태/문제", "수정 내용", "검증 결과")]]
    data += [[Paragraph(cell, table_body) for cell in row] for row in rows]
    story.append(Table(data, repeatRows=1, colWidths=[21 * mm, 48 * mm, 54 * mm, 37 * mm], style=TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY), ("GRID", (0, 0), (-1, -1), .45, LINE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("FONTNAME", (0, 0), (-1, -1), "Korean"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFD")]),
        ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ])))

    tests = [
        ("01", "무료 노선 동시 예약", "PASS", "정원 1석에서 성공 1건, 실패 1건"),
        ("02", "취소 후 정원 복구", "PASS", "booked_count 1 → 0"),
        ("03", "유료 좌석 중복 선점", "PASS", "동일 1번 좌석 두 번째 요청 차단"),
        ("04", "유료 왕복 동일 좌석", "PASS", "등교·17:30 하교편 동시 발권"),
        ("05", "유료 하교 단독 오픈", "PASS", "아침 출발 전 차단·이후 성공"),
        ("06", "유료 노쇼 예외", "PASS", "NOSHOW 전환 후 누적 횟수 0"),
        ("07", "무료 노쇼 제재", "PASS", "3회 누적 시 7일 제한"),
        ("08", "왕복 승차권 양도", "PASS", "학번·이름 검증 후 2장 이전"),
        ("09", "승차권 화면", "PASS", "왕복·양도·노쇼 횟수 표시"),
        ("10", "하루 동일 방향 중복", "PASS", "두 번째 등교 예약 차단"),
        ("11", "없는 배차·제재 사용자", "PASS", "무료 차단·유료 허용"),
        ("12", "과거 출발 배차", "PASS", "출발 경과 메시지 반환"),
        ("13", "학번·이름·세션", "PASS", "형식/불일치 차단, 정상 로그인"),
        ("14", "요일·방향·장소 필터", "PASS", "조건에 맞는 시간표만 표시"),
        ("15", "비동기 홈 조회", "PASS", "페이지 이동 없이 배차만 교체"),
        ("16", "무료 승차권 양도 차단", "PASS", "화면 미노출·서버 요청 거부"),
    ]
    story += [Paragraph("3. 자동 테스트 결과", h1), Paragraph("실행 명령: python -m unittest -v test_logic.py", body)]
    test_data = [[Paragraph(x, table_head) for x in ("No.", "검증 항목", "결과", "확인 내용")]] + [[Paragraph(x, table_body) for x in row] for row in tests]
    story.append(Table(test_data, repeatRows=1, colWidths=[14 * mm, 55 * mm, 22 * mm, 69 * mm], style=TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY), ("GRID", (0, 0), (-1, -1), .45, LINE),
        ("TEXTCOLOR", (2, 1), (2, -1), GREEN), ("ALIGN", (0, 0), (0, -1), "CENTER"),
        ("ALIGN", (2, 1), (2, -1), "CENTER"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("FONTNAME", (0, 0), (-1, -1), "Korean"), ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, SOFT]),
        ("LEFTPADDING", (0, 0), (-1, -1), 6), ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ])))

    story += [
        Paragraph("4. 데이터베이스 및 화면 검증", h1),
        Paragraph("SQLite integrity_check 결과는 ok였다. 유료 4개 노선에는 17:30 하교편이 추가되며, 시드 스크립트를 반복 실행해도 노선과 시간표는 중복되지 않는다. 현재 날짜와 다음 날짜의 운행 인스턴스 및 유료 좌석은 요청 시 자동으로 보충된다.", body),
        Paragraph("Flask 테스트 클라이언트로 로그인, 예약 홈, 전체 시간표, 내 승차권, 유료 좌석 선택, 정적 CSS를 확인했으며 모두 정상 응답했다. 화면은 KDU 네이비와 핑크 강조색을 사용한 반응형 디자인으로 정리했다.", body),
        Paragraph("5. 최종 결론", h1),
        Paragraph("시간표 조회, 무료 예약, 유료 왕복·하교 단독 예약, 취소, 양도, 정원 초과 방지, 동일 방향 중복 방지, 체크인과 무료 노쇼 제재를 통합 완료했다. 유료 노쇼는 이용 제한에서 제외했다.", body),
        Paragraph("실제 학교 배포 시 추가 연동", h2),
        Paragraph("현재 결과물은 로컬 과제 검증 범위의 완성본이다. 실제 운영에는 학교 통합인증(SSO), 실결제, 공휴일·결행 데이터, 운영자 권한과 HTTPS 배포가 추가로 필요하다.", body),
    ]
    doc.build(story)
    return path


def draw_flow_box(c, x, y, w, h, text, fill=colors.white, stroke=LINE, text_color=INK, radius=5):
    c.setFillColor(fill); c.setStrokeColor(stroke); c.setLineWidth(1)
    c.roundRect(x, y, w, h, radius, fill=1, stroke=1)
    c.setFillColor(text_color); c.setFont("Korean", 9)
    lines = text.split("\n")
    start = y + h / 2 + (len(lines) - 1) * 6
    for index, line in enumerate(lines):
        c.drawCentredString(x + w / 2, start - index * 12, line)


def arrow(c, x1, y1, x2, y2):
    c.setStrokeColor(colors.HexColor("#94A2B8")); c.setFillColor(colors.HexColor("#94A2B8")); c.setLineWidth(1.2)
    c.line(x1, y1, x2, y2)
    if abs(y2 - y1) >= abs(x2 - x1):
        direction = -1 if y2 < y1 else 1
        c.line(x2, y2, x2 - 3, y2 - direction * 6); c.line(x2, y2, x2 + 3, y2 - direction * 6)
    else:
        direction = 1 if x2 > x1 else -1
        c.line(x2, y2, x2 - direction * 6, y2 - 3); c.line(x2, y2, x2 - direction * 6, y2 + 3)


def flow_header(c, title, subtitle, page):
    width, height = A4
    c.setFillColor(NAVY_DEEP); c.rect(0, height - 40 * mm, width, 40 * mm, fill=1, stroke=0)
    c.setFillColor(colors.HexColor("#9BB8E8")); c.setFont("Korean", 8); c.drawString(18 * mm, height - 14 * mm, "KDU SHUTTLE · CORE FLOW")
    c.setFillColor(colors.white); c.setFont("Korean", 21); c.drawString(18 * mm, height - 27 * mm, title)
    c.setFillColor(colors.HexColor("#C9D6EB")); c.setFont("Korean", 9); c.drawString(18 * mm, height - 34 * mm, subtitle)
    c.setFillColor(MUTED); c.setFont("Korean", 8); c.drawRightString(width - 18 * mm, 10 * mm, str(page))


def build_flowchart():
    path = OUTPUT / "경동대학교_셔틀_핵심기능_플로우차트.pdf"
    c = canvas.Canvas(str(path), pagesize=A4)
    c.setTitle("경동대학교 셔틀버스 예약 시스템 핵심 기능 플로우차트")
    c.setAuthor("경동대학교 소프트웨어개발 1회차")
    width, height = A4
    box_w, box_h = 48 * mm, 16 * mm
    center = width / 2

    flow_header(c, "예약 프로세스", "로그인부터 무료·유료 승차권 발급까지", 1)
    y = height - 64 * mm
    steps = [
        ("학생 로그인", NAVY, colors.white),
        ("학번·이름 검증", SOFT, INK),
        ("배차 선택 및\n예약 시간 검증", SOFT, INK),
        ("일일 동일 방향\n중복 예약 확인", SOFT, INK),
        ("무료 / 유료\n노선 분기", colors.HexColor("#FFF1F6"), ACCENT),
    ]
    previous_y = None
    for text, fill, color in steps:
        draw_flow_box(c, center - box_w / 2, y, box_w, box_h, text, fill=fill, stroke=fill if fill == NAVY else LINE, text_color=color)
        if previous_y is not None: arrow(c, center, previous_y, center, y + box_h)
        previous_y = y; y -= 27 * mm

    branch_y = y - 3 * mm
    left_x, right_x = 28 * mm, width - 28 * mm - box_w
    arrow(c, center, previous_y, left_x + box_w / 2, branch_y + box_h)
    arrow(c, center, previous_y, right_x + box_w / 2, branch_y + box_h)
    draw_flow_box(c, left_x, branch_y, box_w, box_h, "무료 노선\n조건부 정원 증가", fill=colors.HexColor("#EAF1FC"), stroke=colors.HexColor("#B8CBE8"), text_color=NAVY)
    draw_flow_box(c, right_x, branch_y, box_w, box_h, "유료 노선\n지정 좌석 선점", fill=colors.HexColor("#FFF0E4"), stroke=colors.HexColor("#E8C2A8"), text_color=colors.HexColor("#91410E"))
    final_y = branch_y - 34 * mm
    draw_flow_box(c, left_x, final_y, box_w, box_h, "탑승 순번 발급", fill=colors.white)
    draw_flow_box(c, right_x, final_y, box_w, box_h, "등교+17:30 하교\n같은 좌석 발급", fill=colors.white)
    arrow(c, left_x + box_w / 2, branch_y, left_x + box_w / 2, final_y + box_h)
    arrow(c, right_x + box_w / 2, branch_y, right_x + box_w / 2, final_y + box_h)
    commit_y = final_y - 32 * mm
    draw_flow_box(c, center - box_w / 2, commit_y, box_w, box_h, "예약 커밋 및\n모바일 승차권 발권", fill=GREEN, stroke=GREEN, text_color=colors.white)
    arrow(c, left_x + box_w / 2, final_y, center, commit_y + box_h)
    arrow(c, right_x + box_w / 2, final_y, center, commit_y + box_h)
    c.showPage()

    flow_header(c, "승차권 상태 흐름", "취소·체크인·노쇼와 자원 복구", 2)
    top_y = height - 70 * mm
    draw_flow_box(c, center - box_w / 2, top_y, box_w, box_h, "RESERVED\n예약 완료", fill=NAVY, stroke=NAVY, text_color=colors.white)
    paths = [
        (25 * mm, "출발 10분 전까지\n예약 취소", "CANCELLED\n정원·좌석 복구", colors.HexColor("#EDF1F6"), MUTED),
        (center - box_w / 2, "탑승 시\n체크인", "CHECKED_IN\n탑승 완료", colors.HexColor("#E5F5F0"), GREEN),
        (width - 25 * mm - box_w, "출발 시각까지\n미체크인", "NOSHOW\n무료만 횟수 +1", colors.HexColor("#FBEAF1"), ACCENT),
    ]
    mid_y = top_y - 45 * mm; end_y = mid_y - 40 * mm
    for x, action, result, fill, color in paths:
        draw_flow_box(c, x, mid_y, box_w, box_h, action, fill=colors.white)
        draw_flow_box(c, x, end_y, box_w, box_h, result, fill=fill, stroke=fill, text_color=color)
        arrow(c, center, top_y, x + box_w / 2, mid_y + box_h)
        arrow(c, x + box_w / 2, mid_y, x + box_w / 2, end_y + box_h)
    penalty_y = end_y - 43 * mm
    draw_flow_box(c, width - 25 * mm - box_w, penalty_y, box_w, box_h, "무료 노쇼 3회 이상\n7일 무료 예약 제한", fill=ACCENT, stroke=ACCENT, text_color=colors.white)
    arrow(c, width - 25 * mm - box_w / 2, end_y, width - 25 * mm - box_w / 2, penalty_y + box_h)
    note_y = 35 * mm
    c.setFillColor(SOFT); c.roundRect(18 * mm, note_y, width - 36 * mm, 28 * mm, 5, fill=1, stroke=0)
    c.setFillColor(NAVY); c.setFont("Korean", 10); c.drawString(24 * mm, note_y + 18 * mm, "동시성 안전장치")
    c.setFillColor(MUTED); c.setFont("Korean", 8.5)
    c.drawString(24 * mm, note_y + 10 * mm, "SQLite BEGIN IMMEDIATE + 조건부 UPDATE + DB 고유 인덱스로 정원, 좌석, 중복 취소를 방어")
    c.showPage()

    flow_header(c, "유료 승차권 양도 흐름", "등록 학생 학번·이름 검증과 왕복권 일괄 이전", 3)
    y = height - 66 * mm
    transfer_steps = [
        ("내 승차권에서\n양도 선택", NAVY, colors.white),
        ("받는 학생\n학번·이름 입력", SOFT, INK),
        ("학생 정보·기존 예약·\n출발 시각 검증", SOFT, INK),
        ("미탑승 유료 왕복은\n등교·하교권 함께 이전", colors.HexColor("#FFF0E4"), colors.HexColor("#91410E")),
        ("받는 학생 승차권에\n즉시 표시", GREEN, colors.white),
    ]
    previous_y = None
    for text, fill, color in transfer_steps:
        draw_flow_box(c, center - box_w / 2, y, box_w, box_h, text, fill=fill, stroke=fill if fill in (NAVY, GREEN) else LINE, text_color=color)
        if previous_y is not None:
            arrow(c, center, previous_y, center, y + box_h)
        previous_y = y
        y -= 34 * mm
    note_y = 38 * mm
    c.setFillColor(SOFT); c.roundRect(18 * mm, note_y, width - 36 * mm, 25 * mm, 5, fill=1, stroke=0)
    c.setFillColor(NAVY); c.setFont("Korean", 9); c.drawString(24 * mm, note_y + 15 * mm, "유료 하교편은 등교 체크인 후 개별 취소·양도 가능")
    c.setFillColor(MUTED); c.setFont("Korean", 8); c.drawString(24 * mm, note_y + 8 * mm, "양도받는 학생의 동일 날짜·방향 예약이 있으면 이전을 차단합니다.")
    c.save()
    return path


if __name__ == "__main__":
    for generated in (build_verification_record(), build_flowchart()):
        print(generated)
