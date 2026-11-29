import sqlite3
from pathlib import Path
from init_db import init_database
from service import ensure_schedule_instances

BASE_DIR = Path(__file__).resolve().parent
DB_NAME = BASE_DIR / "shuttle_bus.db"

def seed_database():
    # 스키마가 없는 새 환경에서도 바로 실행되며, 재실행해도 중복되지 않는다.
    init_database()
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute("PRAGMA foreign_keys = ON;")

    print("실제 경동대학교 셔틀 시간표 데이터를 삽입합니다...")

    # 1. 사용자 데이터 등록
    users = [
        ('20260001', '홍길동', '010-1234-5678', 0, None),
        ('20260099', '노쇼제재자', '010-1111-2222', 3, '2026-12-31 23:59:59')
    ]
    cursor.executemany("INSERT OR IGNORE INTO users (user_id, name, phone, noshow_count, suspended_until) VALUES (?, ?, ?, ?, ?)", users)

    # 2. 노선 마스터 등록
    routes_data = [
        ('도봉산역 (무료)', 'FREE', 'TO_SCHOOL', 0),
        ('도봉산역 (무료)', 'FREE', 'TO_HOME', 0),
        ('양주역 (무료)', 'FREE', 'TO_SCHOOL', 0),
        ('양주역 (무료)', 'FREE', 'TO_HOME', 0),
        ('의정부 중앙역 (무료)', 'FREE', 'TO_SCHOOL', 0),
        ('의정부 중앙역 (무료)', 'FREE', 'TO_HOME', 0),
        ('하남,천호,잠실 (유료)', 'PAID', 'TO_SCHOOL', 5500),
        ('하남,천호,잠실 (유료)', 'PAID', 'TO_HOME', 5500),
        ('구리,별내 (유료)', 'PAID', 'TO_SCHOOL', 4900),
        ('구리,별내 (유료)', 'PAID', 'TO_HOME', 4900),
        ('일산 (유료)', 'PAID', 'TO_SCHOOL', 6500),
        ('일산 (유료)', 'PAID', 'TO_HOME', 6500),
        ('서울서부(서대문) (유료)', 'PAID', 'TO_SCHOOL', 6500),
        ('서울서부(서대문) (유료)', 'PAID', 'TO_HOME', 6500)
    ]
    route_id_map = {}
    for r_name, r_type, direction, fare in routes_data:
        cursor.execute("INSERT OR IGNORE INTO routes (route_name, route_type, direction, fare) VALUES (?, ?, ?, ?)", (r_name, r_type, direction, fare))
        cursor.execute("SELECT route_id FROM routes WHERE route_name = ? AND direction = ?", (r_name, direction))
        route_id_map[(r_name, direction)] = cursor.fetchone()[0]

    # 3. 🚨 사용자 제공 실제 운행 시간표 데이터 매핑 (요일별 세분화) 🚨
    schedules_data = [
        # --- 도봉산역 (등교) ---
        (('도봉산역 (무료)', 'TO_SCHOOL'), '도봉산역 1번 출구', '08:50', None, None, '경동대학교', '09:20', 4, 45, 'MON,TUE,WED,THU'),
        (('도봉산역 (무료)', 'TO_SCHOOL'), '도봉산역 1번 출구', '08:50', None, None, '경동대학교', '09:20', 1, 45, 'FRI'),
        (('도봉산역 (무료)', 'TO_SCHOOL'), '도봉산역 1번 출구', '09:50', None, None, '경동대학교', '10:20', 3, 45, 'MON,TUE,WED,THU'),
        (('도봉산역 (무료)', 'TO_SCHOOL'), '도봉산역 1번 출구', '10:50', None, None, '경동대학교', '11:20', 2, 45, 'MON,TUE,WED,THU'),
        
        # --- 도봉산역 (하교) ---
        (('도봉산역 (무료)', 'TO_HOME'), '경동대학교', '16:30', None, None, '도봉산역', '17:00', 2, 45, 'MON,TUE'),
        (('도봉산역 (무료)', 'TO_HOME'), '경동대학교', '16:30', None, None, '도봉산역', '17:00', 1, 45, 'WED,THU'),
        (('도봉산역 (무료)', 'TO_HOME'), '경동대학교', '17:30', None, None, '도봉산역', '18:00', 2, 45, 'MON,TUE'),
        (('도봉산역 (무료)', 'TO_HOME'), '경동대학교', '17:30', None, None, '도봉산역', '18:00', 1, 45, 'WED,THU,FRI'),
        (('도봉산역 (무료)', 'TO_HOME'), '경동대학교', '18:30', None, None, '도봉산역', '19:00', 1, 45, 'MON,TUE,WED,THU'),

        # --- 양주역 (등교) ---
        (('양주역 (무료)', 'TO_SCHOOL'), '양주역 2번 출구', '08:00', '덕현초교, 옥정16단지', '08:05', '경동대학교', '08:30', 1, 45, 'MON,TUE,WED,THU'),
        (('양주역 (무료)', 'TO_SCHOOL'), '양주역 2번 출구', '08:45', '덕현초교, 덕고개', '08:50', '경동대학교', '09:05', 1, 45, 'FRI'),
        (('양주역 (무료)', 'TO_SCHOOL'), '양주역 2번 출구', '08:50', '덕현초교, 덕고개', '08:55', '경동대학교', '09:10', 1, 45, 'MON,TUE,WED,THU'),
        (('양주역 (무료)', 'TO_SCHOOL'), '양주역 2번 출구', '09:10', '덕현초교, 덕고개', '09:15', '경동대학교', '09:30', 1, 45, 'MON,TUE,WED,THU'),
        (('양주역 (무료)', 'TO_SCHOOL'), '양주역 2번 출구', '09:40', '덕현초교, 덕고개', '09:45', '경동대학교', '10:00', 1, 45, 'FRI'),
        (('양주역 (무료)', 'TO_SCHOOL'), '양주역 2번 출구', '09:50', '덕현초교, 덕고개', '09:55', '경동대학교', '10:10', 1, 45, 'MON,TUE,WED,THU'),
        (('양주역 (무료)', 'TO_SCHOOL'), '양주역 2번 출구', '10:30', '덕현초교, 덕고개', '10:35', '경동대학교', '10:50', 1, 45, 'MON,TUE,WED,THU'),
        (('양주역 (무료)', 'TO_SCHOOL'), '양주역 2번 출구', '11:10', '덕현초교, 덕고개', '11:15', '경동대학교', '11:30', 1, 45, 'MON,TUE,WED,THU'),

        # --- 양주역 (하교) ---
        (('양주역 (무료)', 'TO_HOME'), '경동대학교', '13:30', '덕현초교, 덕고개', None, '양주역', '13:50', 1, 45, 'MON,TUE,WED,THU'),
        (('양주역 (무료)', 'TO_HOME'), '경동대학교', '14:00', '덕현초교, 덕고개', None, '양주역', '14:20', 1, 45, 'MON,TUE,WED,THU'),
        (('양주역 (무료)', 'TO_HOME'), '경동대학교', '14:30', '덕현초교, 덕고개', None, '양주역', '14:50', 1, 45, 'MON,TUE,WED,THU'),
        (('양주역 (무료)', 'TO_HOME'), '경동대학교', '15:30', '덕현초교, 덕고개', None, '양주역', '15:50', 1, 45, 'MON,TUE,WED,THU'),
        (('양주역 (무료)', 'TO_HOME'), '경동대학교', '16:10', '덕현초교, 덕고개', None, '양주역', '16:30', 1, 45, 'MON,TUE,WED,THU'),
        (('양주역 (무료)', 'TO_HOME'), '경동대학교', '17:00', '덕현초교, 덕고개', None, '양주역', '17:20', 1, 45, 'MON,TUE,WED,THU'),
        (('양주역 (무료)', 'TO_HOME'), '경동대학교', '17:40', '덕현초교, 덕고개', None, '양주역', '18:00', 1, 45, 'FRI'),
        (('양주역 (무료)', 'TO_HOME'), '경동대학교', '17:45', '덕현초교, 덕고개', None, '양주역', '18:05', 1, 45, 'MON,TUE,WED,THU'),
        (('양주역 (무료)', 'TO_HOME'), '경동대학교', '18:30', '옥정마을16단지', None, '양주역', '18:50', 1, 45, 'MON,TUE,WED,THU,FRI'),

        # --- 의정부 중앙역 (등/하교) ---
        (('의정부 중앙역 (무료)', 'TO_SCHOOL'), '의정부 중앙역 1번출구', '08:50', '제일교회 맞은편', '08:55', '경동대학교', '09:20', 1, 45, 'MON,TUE,WED,THU'),
        (('의정부 중앙역 (무료)', 'TO_SCHOOL'), '의정부 중앙역 1번출구', '09:50', '제일교회 맞은편', '09:55', '경동대학교', '10:25', 1, 45, 'MON,TUE,WED,THU'),
        (('의정부 중앙역 (무료)', 'TO_HOME'), '경동대학교', '14:00', '중앙역 1번출구', '14:10', '제일교회 맞은편', '14:25', 1, 45, 'MON,TUE,WED,THU'),
        (('의정부 중앙역 (무료)', 'TO_HOME'), '경동대학교', '15:00', '중앙역 1번출구', '15:10', '제일교회 맞은편', '15:25', 1, 45, 'MON,TUE,WED,THU'),

        # --- 유료 통학버스 (등교 전용) ---
        (('하남,천호,잠실 (유료)', 'TO_SCHOOL'), '하남시청역 3번출구', '07:20', '천호(07:45)/잠실(07:55)', None, '경동대학교', '08:50', 1, 45, 'MON,TUE,WED,THU,FRI'),
        (('구리,별내 (유료)', 'TO_SCHOOL'), '구리역 롯데백화점', '07:35', '별내역 1번출구', '08:00', '경동대학교', '08:50', 1, 45, 'MON,TUE,WED,THU,FRI'),
        (('일산 (유료)', 'TO_SCHOOL'), '곡산역 1번출구', '07:20', '백석역 4번출구', '07:30', '경동대학교', '08:40', 1, 45, 'MON,TUE,WED,THU,FRI'),
        (('서울서부(서대문) (유료)', 'TO_SCHOOL'), '연신내역 2번출구', '07:20', '구파발/삼송역사거리', '07:30', '경동대학교', '08:40', 1, 45, 'MON,TUE,WED,THU,FRI'),

        # --- 유료 통학버스 (17:30 하교 / 등교 예약 시 같은 좌석 자동 발권) ---
        (('하남,천호,잠실 (유료)', 'TO_HOME'), '경동대학교', '17:30', '잠실/천호', None, '하남시청역 3번출구', '19:00', 1, 45, 'MON,TUE,WED,THU,FRI'),
        (('구리,별내 (유료)', 'TO_HOME'), '경동대학교', '17:30', '별내역 1번출구', None, '구리역 롯데백화점', '18:45', 1, 45, 'MON,TUE,WED,THU,FRI'),
        (('일산 (유료)', 'TO_HOME'), '경동대학교', '17:30', '백석역 4번출구', None, '곡산역 1번출구', '18:50', 1, 45, 'MON,TUE,WED,THU,FRI'),
        (('서울서부(서대문) (유료)', 'TO_HOME'), '경동대학교', '17:30', '삼송/구파발', None, '연신내역 2번출구', '18:50', 1, 45, 'MON,TUE,WED,THU,FRI'),
    ]

    for r_key, dep_p, dep_t, via_p, via_t, arr_p, arr_t, b_count, cap, days in schedules_data:
        r_id = route_id_map[r_key]
        cursor.execute("""
            INSERT OR IGNORE INTO schedules (route_id, departure_place, departure_time, via_place, via_time, arrival_place, arrival_time, bus_count, capacity_per_bus, operating_days)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (r_id, dep_p, dep_t, via_p, via_t, arr_p, arr_t, b_count, cap, days))

    conn.commit()
    conn.close()
    ensure_schedule_instances(days=2)
    print("기초 시간표 데이터 및 테스트 운행 인스턴스 삽입 완료!")

if __name__ == "__main__":
    seed_database()
