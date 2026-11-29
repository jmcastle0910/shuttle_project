-- 1. 외래키 활성화
PRAGMA foreign_keys = ON;

-- 2. 사용자 테이블 (노쇼 페널티 관리)
CREATE TABLE IF NOT EXISTS users (
    user_id TEXT PRIMARY KEY,               -- 학번
    name TEXT NOT NULL,                     -- 학생 이름
    phone TEXT,                             -- 연락처
    noshow_count INTEGER DEFAULT 0,         -- 노쇼 누적 횟수
    suspended_until TEXT,                   -- 정지 기한 (YYYY-MM-DD HH:MM:SS)
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

-- 3. 버스 노선 테이블
CREATE TABLE IF NOT EXISTS routes (
    route_id INTEGER PRIMARY KEY AUTOINCREMENT,
    route_name TEXT NOT NULL,               -- 노선명
    route_type TEXT NOT NULL CHECK(route_type IN ('FREE', 'PAID')), -- 무료 / 유료
    direction TEXT NOT NULL CHECK(direction IN ('TO_SCHOOL', 'TO_HOME')), -- 등교 / 하교
    fare INTEGER DEFAULT 0                  -- 요금
);

-- 4. 정기 시간표 마스터 테이블
CREATE TABLE IF NOT EXISTS schedules (
    schedule_id INTEGER PRIMARY KEY AUTOINCREMENT,
    route_id INTEGER NOT NULL,
    departure_place TEXT NOT NULL,          -- 상세 출발지
    departure_time TEXT NOT NULL,           -- 출발 시간 (HH:MM)
    via_place TEXT,                         -- 경유지
    via_time TEXT,                          -- 경유지 시간
    arrival_place TEXT NOT NULL,            -- 상세 도착지
    arrival_time TEXT NOT NULL,             -- 도착 시간 (HH:MM)
    bus_count INTEGER DEFAULT 1,            -- 투입 대수
    capacity_per_bus INTEGER DEFAULT 45,    -- 1대당 정원
    operating_days TEXT NOT NULL,           -- 운행 요일 (예: 'MON,TUE,WED,THU,FRI')
    FOREIGN KEY (route_id) REFERENCES routes(route_id) ON DELETE CASCADE
);

-- 5. 일자별 운행 인스턴스 테이블 (동시성 제어 및 잔여석 카운팅)
CREATE TABLE IF NOT EXISTS schedule_instances (
    instance_id INTEGER PRIMARY KEY AUTOINCREMENT,
    schedule_id INTEGER NOT NULL,
    operation_date TEXT NOT NULL,           -- 운행일자 (YYYY-MM-DD)
    total_capacity INTEGER NOT NULL,        -- 총 정원 (bus_count * capacity_per_bus)
    booked_count INTEGER DEFAULT 0,         -- 예약 인원
    is_active INTEGER DEFAULT 1,            -- 1: 정상 운행, 0: 결행
    CHECK(booked_count <= total_capacity),
    UNIQUE(schedule_id, operation_date),
    FOREIGN KEY (schedule_id) REFERENCES schedules(schedule_id) ON DELETE CASCADE
);

-- 6. 유료 버스 좌석 관리 테이블
CREATE TABLE IF NOT EXISTS seats (
    seat_id INTEGER PRIMARY KEY AUTOINCREMENT,
    instance_id INTEGER NOT NULL,
    seat_number INTEGER NOT NULL,           -- 좌석 번호 (1 ~ 45)
    is_occupied INTEGER DEFAULT 0,          -- 0: 빈자리, 1: 예약됨
    UNIQUE(instance_id, seat_number),
    FOREIGN KEY (instance_id) REFERENCES schedule_instances(instance_id) ON DELETE CASCADE
);

-- 7. 예약 및 승차권 테이블
CREATE TABLE IF NOT EXISTS reservations (
    reservation_id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL,
    instance_id INTEGER NOT NULL,
    operation_date TEXT NOT NULL,           -- 운행 날짜 (YYYY-MM-DD, 중복검증용)
    direction TEXT NOT NULL CHECK(direction IN ('TO_SCHOOL', 'TO_HOME')), -- 등교/하교 구분
    seat_id INTEGER,                        -- 유료 버스 좌석 ID (무료는 NULL)
    boarding_order INTEGER,                 -- 무료 셔틀 탑승 순번
    qr_code_token TEXT UNIQUE NOT NULL,     -- 모바일 체크인 식별 토큰
    status TEXT DEFAULT 'RESERVED' CHECK(status IN ('RESERVED', 'CHECKED_IN', 'NOSHOW', 'CANCELLED')),
    reserved_at TEXT DEFAULT CURRENT_TIMESTAMP,
    checked_in_at TEXT,
    booking_group_token TEXT,               -- 유료 왕복 예약을 묶는 식별자
    FOREIGN KEY (user_id) REFERENCES users(user_id),
    FOREIGN KEY (instance_id) REFERENCES schedule_instances(instance_id),
    FOREIGN KEY (seat_id) REFERENCES seats(seat_id)
);

-- 8. 즐겨찾기 테이블
CREATE TABLE IF NOT EXISTS favorites (
    favorite_id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL,
    schedule_id INTEGER NOT NULL,
    target_day_of_week TEXT NOT NULL CHECK(target_day_of_week IN ('MON', 'TUE', 'WED', 'THU', 'FRI')),
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(user_id, schedule_id, target_day_of_week),
    FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE,
    FOREIGN KEY (schedule_id) REFERENCES schedules(schedule_id) ON DELETE CASCADE
);

-- 9. 핵심 예외 방어 인덱스: 동일 날짜 기준 등교 1회, 하교 1회 중복 예약 차단 (취소건 제외)
CREATE UNIQUE INDEX IF NOT EXISTS idx_unique_daily_reservation
ON reservations (user_id, operation_date, direction)
WHERE status IN ('RESERVED', 'CHECKED_IN');

-- 시드 스크립트를 여러 번 실행해도 노선·시간표가 중복되지 않도록 보호
CREATE UNIQUE INDEX IF NOT EXISTS idx_unique_route
ON routes (route_name, direction);

CREATE UNIQUE INDEX IF NOT EXISTS idx_unique_schedule
ON schedules (route_id, departure_time, operating_days);
