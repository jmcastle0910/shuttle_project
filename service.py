import sqlite3
import uuid
from datetime import datetime, timedelta
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DB_NAME = str(BASE_DIR / "shuttle_bus.db")

def get_db_connection():
    conn = sqlite3.connect(DB_NAME, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def ensure_schedule_instances(start_date=None, days=2):
    """오늘부터 필요한 운행 인스턴스와 유료 좌석을 중복 없이 생성한다."""
    start_date = start_date or datetime.now().date()
    day_codes = {0: "MON", 1: "TUE", 2: "WED", 3: "THU", 4: "FRI", 5: "SAT", 6: "SUN"}
    conn = get_db_connection()
    cursor = conn.cursor()

    try:
        conn.execute("BEGIN IMMEDIATE")
        cursor.execute("""
            SELECT s.schedule_id, s.bus_count, s.capacity_per_bus, s.operating_days, r.route_type
            FROM schedules s
            JOIN routes r ON r.route_id = s.route_id
        """)
        schedules = cursor.fetchall()

        created = 0
        for offset in range(days):
            operation_date = start_date + timedelta(days=offset)
            day_code = day_codes[operation_date.weekday()]

            for schedule in schedules:
                if day_code not in schedule["operating_days"].split(","):
                    continue

                total_capacity = schedule["bus_count"] * schedule["capacity_per_bus"]
                cursor.execute("""
                    INSERT OR IGNORE INTO schedule_instances
                        (schedule_id, operation_date, total_capacity, booked_count, is_active)
                    VALUES (?, ?, ?, 0, 1)
                """, (schedule["schedule_id"], operation_date.isoformat(), total_capacity))
                created += cursor.rowcount

                cursor.execute("""
                    SELECT instance_id FROM schedule_instances
                    WHERE schedule_id = ? AND operation_date = ?
                """, (schedule["schedule_id"], operation_date.isoformat()))
                instance_id = cursor.fetchone()["instance_id"]

                if schedule["route_type"] == "PAID":
                    cursor.executemany("""
                        INSERT OR IGNORE INTO seats (instance_id, seat_number, is_occupied)
                        VALUES (?, ?, 0)
                    """, [(instance_id, number) for number in range(1, total_capacity + 1)])

        conn.commit()
        return {"success": True, "created_count": created}
    except Exception as exc:
        conn.rollback()
        return {"success": False, "message": str(exc)}
    finally:
        conn.close()

# ==========================================
# 1. 시간 유효성 검증 헬퍼 함수
# ==========================================
def check_reservation_time(operation_date_str: str, departure_time_str: str):
    """예약 가능 시간: 탑승 전날 18:30 ~ 당일 출발 시각 직전"""
    now = datetime.now()
    dep_dt = datetime.strptime(f"{operation_date_str} {departure_time_str}", "%Y-%m-%d %H:%M")
    open_dt = (dep_dt - timedelta(days=1)).replace(hour=18, minute=30, second=0, microsecond=0)

    if now < open_dt:
        return False, f"탑승 전날 18:30부터 예약 가능합니다. (오픈 예정: {open_dt.strftime('%m-%d %H:%M')})"
    if now >= dep_dt:
        return False, "이미 출발 시간이 지난 노선입니다."
    return True, "예약 가능"

def check_cancellation_time(operation_date_str: str, departure_time_str: str):
    """취소 가능 시간: 출발 10분 전까지만 허용"""
    now = datetime.now()
    dep_dt = datetime.strptime(f"{operation_date_str} {departure_time_str}", "%Y-%m-%d %H:%M")
    cancel_deadline = dep_dt - timedelta(minutes=10)

    if now >= cancel_deadline:
        return False, "출발 10분 전부터는 취소가 불가합니다. 미탑승 시 노쇼 처리됩니다."
    return True, "취소 가능"


# ==========================================
# 2. 예약 통합 처리 함수 (무료/유료 분기)
# ==========================================
def reserve_bus(user_id: str, instance_id: int, seat_number: int = None):
    """
    무료 노선: seat_number=None (선착순 순번 발권)
    유료 노선: seat_number 지정 필수 (좌석 점유)
    """
    conn = get_db_connection()
    cursor = conn.cursor()

    try:
        # 사용자·중복 예약·정원 확인부터 발권까지 하나의 쓰기 트랜잭션으로 보호한다.
        conn.execute("BEGIN IMMEDIATE")

        # [A] 사용자 상태 및 노쇼 제재 확인
        cursor.execute("SELECT noshow_count, suspended_until FROM users WHERE user_id = ?", (user_id,))
        user = cursor.fetchone()
        if not user:
            return {"success": False, "message": "존재하지 않는 사용자입니다."}

        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        # [B] 운행 인스턴스 및 노선 기본 정보 조회
        cursor.execute("""
            SELECT 
                si.instance_id, si.operation_date, si.total_capacity, si.booked_count, si.is_active,
                s.departure_time, s.departure_place, s.arrival_place,
                r.route_id, r.route_type, r.direction, r.route_name
            FROM schedule_instances si
            JOIN schedules s ON si.schedule_id = s.schedule_id
            JOIN routes r ON s.route_id = r.route_id
            WHERE si.instance_id = ?
        """, (instance_id,))
        inst = cursor.fetchone()

        if not inst or inst["is_active"] != 1:
            return {"success": False, "message": "운행하지 않거나 존재하지 않는 배차입니다."}

        if inst["route_type"] == "FREE" and user["suspended_until"] and user["suspended_until"] > now_str:
            return {"success": False, "message": f"노쇼 누적으로 {user['suspended_until']}까지 무료 셔틀 예약이 제한됩니다. 유료 셔틀은 이용할 수 있습니다."}

        # [C] 예약 오픈/마감 시간 검증 (전날 18:30 ~ 출발 전)
        valid_time, time_msg = check_reservation_time(inst["operation_date"], inst["departure_time"])
        if not valid_time:
            return {"success": False, "message": time_msg}

        # 유료 하교 단독권은 아침 등교편 출발 후 남은 좌석에 한해 판매한다.
        if inst["route_type"] == "PAID" and inst["direction"] == "TO_HOME":
            cursor.execute("""
                SELECT MIN(s.departure_time) AS departure_time
                FROM schedules s JOIN routes r ON s.route_id = r.route_id
                WHERE r.route_name = ? AND r.route_type = 'PAID' AND r.direction = 'TO_SCHOOL'
                  AND s.operating_days LIKE '%' || CASE strftime('%w', ?) 
                      WHEN '1' THEN 'MON' WHEN '2' THEN 'TUE' WHEN '3' THEN 'WED'
                      WHEN '4' THEN 'THU' WHEN '5' THEN 'FRI' END || '%'
            """, (inst["route_name"], inst["operation_date"]))
            morning = cursor.fetchone()
            if morning and morning["departure_time"]:
                morning_departure = datetime.strptime(
                    f"{inst['operation_date']} {morning['departure_time']}", "%Y-%m-%d %H:%M"
                )
                if datetime.now() < morning_departure:
                    return {"success": False, "message": "유료 하교 단독권은 등교편 출발 후 남은 좌석에 한해 예약할 수 있습니다."}

        # [D] 1일 1회 등/하교 중복 예약 검증
        cursor.execute("""
            SELECT reservation_id FROM reservations
            WHERE user_id = ? AND operation_date = ? AND direction = ?
              AND status IN ('RESERVED', 'CHECKED_IN')
        """, (user_id, inst["operation_date"], inst["direction"]))
        if cursor.fetchone():
            dir_kor = "등교" if inst["direction"] == "TO_SCHOOL" else "하교"
            return {"success": False, "message": f"해당 일자에 이미 예약된 {dir_kor} 노선이 있습니다. (1일 1회 제한)"}

        qr_token = str(uuid.uuid4())[:12]
        booking_group_token = str(uuid.uuid4()) if inst["route_type"] == "PAID" else None
        seat_id = None
        boarding_order = None
        return_trip = None

        if inst["route_type"] == "FREE":
            # --- [E-1] 무료 셔틀: 원자적 정원 카운팅 ---
            cursor.execute("""
                UPDATE schedule_instances
                SET booked_count = booked_count + 1
                WHERE instance_id = ? AND booked_count < total_capacity
            """, (instance_id,))

            if cursor.rowcount == 0:
                conn.rollback()
                return {"success": False, "message": "선착순 정원이 모두 마감되었습니다."}

            # 잠금을 얻은 뒤 갱신된 값을 다시 읽어 동시 요청에도 순번이 겹치지 않게 한다.
            cursor.execute("SELECT booked_count FROM schedule_instances WHERE instance_id = ?", (instance_id,))
            boarding_order = cursor.fetchone()["booked_count"]

        else:
            # --- [E-2] 유료 버스: 지정 좌석 점유 ---
            if not seat_number:
                conn.rollback()
                return {"success": False, "message": "유료 노선은 좌석 번호 선택이 필수입니다."}

            cursor.execute("""
                UPDATE seats
                SET is_occupied = 1
                WHERE instance_id = ? AND seat_number = ? AND is_occupied = 0
            """, (instance_id, seat_number))

            if cursor.rowcount == 0:
                conn.rollback()
                return {"success": False, "message": f"{seat_number}번 좌석은 이미 선점되었습니다. 다른 좌석을 선택해 주세요."}

            cursor.execute("SELECT seat_id FROM seats WHERE instance_id = ? AND seat_number = ?", (instance_id, seat_number))
            seat_id = cursor.fetchone()["seat_id"]

            cursor.execute("""
                UPDATE schedule_instances
                SET booked_count = booked_count + 1
                WHERE instance_id = ? AND booked_count < total_capacity
            """, (instance_id,))
            if cursor.rowcount == 0:
                conn.rollback()
                return {"success": False, "message": "정원이 모두 마감되었습니다."}

            # 유료 등교편은 같은 노선의 17:30 하교편과 같은 좌석을 함께 확보한다.
            if inst["direction"] == "TO_SCHOOL":
                cursor.execute("""
                    SELECT si.instance_id, si.total_capacity, si.booked_count, s.departure_time
                    FROM schedule_instances si
                    JOIN schedules s ON si.schedule_id = s.schedule_id
                    JOIN routes r ON s.route_id = r.route_id
                    WHERE si.operation_date = ? AND si.is_active = 1
                      AND r.route_name = ? AND r.route_type = 'PAID' AND r.direction = 'TO_HOME'
                      AND s.departure_time = '17:30'
                    LIMIT 1
                """, (inst["operation_date"], inst["route_name"]))
                return_trip = cursor.fetchone()
                if not return_trip:
                    conn.rollback()
                    return {"success": False, "message": "연결된 17:30 하교편을 찾을 수 없어 왕복 예약을 완료하지 못했습니다."}

                cursor.execute("""
                    UPDATE seats SET is_occupied = 1
                    WHERE instance_id = ? AND seat_number = ? AND is_occupied = 0
                """, (return_trip["instance_id"], seat_number))
                if cursor.rowcount == 0:
                    conn.rollback()
                    return {"success": False, "message": f"왕복 {seat_number}번 좌석을 함께 확보할 수 없습니다. 다른 좌석을 선택해 주세요."}
                cursor.execute(
                    "SELECT seat_id FROM seats WHERE instance_id = ? AND seat_number = ?",
                    (return_trip["instance_id"], seat_number),
                )
                return_seat_id = cursor.fetchone()["seat_id"]
                cursor.execute("""
                    UPDATE schedule_instances SET booked_count = booked_count + 1
                    WHERE instance_id = ? AND booked_count < total_capacity
                """, (return_trip["instance_id"],))
                if cursor.rowcount == 0:
                    conn.rollback()
                    return {"success": False, "message": "17:30 하교편 정원이 모두 마감되었습니다."}

        # --- [F] 예약 레코드 생성 ---
        cursor.execute("""
            INSERT INTO reservations (
                user_id, instance_id, operation_date, direction,
                seat_id, boarding_order, qr_code_token, status, booking_group_token
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 'RESERVED', ?)
        """, (user_id, instance_id, inst["operation_date"], inst["direction"], seat_id, boarding_order, qr_token, booking_group_token))

        res_id = cursor.lastrowid

        if return_trip:
            cursor.execute("""
                INSERT INTO reservations (
                    user_id, instance_id, operation_date, direction,
                    seat_id, boarding_order, qr_code_token, status, booking_group_token
                ) VALUES (?, ?, ?, 'TO_HOME', ?, NULL, ?, 'RESERVED', ?)
            """, (
                user_id,
                return_trip["instance_id"],
                inst["operation_date"],
                return_seat_id,
                str(uuid.uuid4())[:12],
                booking_group_token,
            ))
        conn.commit()

        return {
            "success": True,
            "reservation_id": res_id,
            "route_name": inst["route_name"],
            "boarding_order": boarding_order,
            "seat_number": seat_number,
            "qr_token": qr_token,
            "message": "유료 왕복 승차권이 발권되었습니다." if return_trip else "탑승권 발권이 완료되었습니다."
        }

    except sqlite3.IntegrityError:
        conn.rollback()
        return {"success": False, "message": "중복 예약 제약 조건 위반 또는 데이터 충돌이 발생했습니다."}
    except Exception as e:
        conn.rollback()
        return {"success": False, "message": f"서버 오류: {str(e)}"}
    finally:
        conn.close()


# ==========================================
# 3. 예약 취소 처리 함수
# ==========================================
def cancel_bus(user_id: str, reservation_id: int):
    conn = get_db_connection()
    cursor = conn.cursor()

    try:
        # 조회부터 상태 변경과 좌석 복구까지 잠가 중복 취소에 의한 이중 차감을 막는다.
        conn.execute("BEGIN IMMEDIATE")
        cursor.execute("""
            SELECT 
                r.reservation_id, r.user_id, r.instance_id, r.seat_id, r.status,
                r.direction, r.booking_group_token,
                si.operation_date, s.departure_time, rt.route_type
            FROM reservations r
            JOIN schedule_instances si ON r.instance_id = si.instance_id
            JOIN schedules s ON si.schedule_id = s.schedule_id
            JOIN routes rt ON s.route_id = rt.route_id
            WHERE r.reservation_id = ? AND r.user_id = ?
        """, (reservation_id, user_id))
        res = cursor.fetchone()

        if not res:
            return {"success": False, "message": "예약 내역을 찾을 수 없습니다."}
        if res["status"] != "RESERVED":
            return {"success": False, "message": f"현재 상태({res['status']})에서는 취소할 수 없습니다."}

        targets = [res]
        # 미탑승 왕복권의 등교편을 취소하면 묶인 하교편도 함께 반환한다.
        # 등교 체크인이 끝난 뒤에는 남은 하교편만 개별 취소할 수 있다.
        if res["route_type"] == "PAID" and res["booking_group_token"]:
            cursor.execute("""
                SELECT r.reservation_id, r.instance_id, r.seat_id, r.status, r.direction,
                       r.booking_group_token, si.operation_date, s.departure_time, rt.route_type
                FROM reservations r
                JOIN schedule_instances si ON r.instance_id = si.instance_id
                JOIN schedules s ON si.schedule_id = s.schedule_id
                JOIN routes rt ON s.route_id = rt.route_id
                WHERE r.booking_group_token = ? AND r.user_id = ?
                ORDER BY r.direction
            """, (res["booking_group_token"], user_id))
            grouped = cursor.fetchall()
            inbound = next((item for item in grouped if item["direction"] == "TO_SCHOOL"), None)
            if res["direction"] == "TO_HOME" and inbound and inbound["status"] == "RESERVED":
                return {"success": False, "message": "왕복권은 등교 전에는 등교 승차권에서 함께 취소해 주세요."}
            if res["direction"] == "TO_SCHOOL":
                targets = [item for item in grouped if item["status"] == "RESERVED"]

        # 출발 10분 전 검증
        can_cancel, time_msg = check_cancellation_time(res["operation_date"], res["departure_time"])
        if not can_cancel:
            return {"success": False, "message": time_msg}

        for target in targets:
            cursor.execute("""
                UPDATE reservations SET status = 'CANCELLED'
                WHERE reservation_id = ? AND status = 'RESERVED'
            """, (target["reservation_id"],))
            if cursor.rowcount == 0:
                continue
            cursor.execute("""
                UPDATE schedule_instances SET booked_count = MAX(0, booked_count - 1)
                WHERE instance_id = ?
            """, (target["instance_id"],))
            if target["seat_id"]:
                cursor.execute("UPDATE seats SET is_occupied = 0 WHERE seat_id = ?", (target["seat_id"],))

        conn.commit()
        message = "유료 왕복 예약이 함께 취소되었습니다." if len(targets) > 1 else "예약이 정상적으로 취소되었습니다."
        return {"success": True, "message": message}

    except Exception as e:
        conn.rollback()
        return {"success": False, "message": f"취소 실패: {str(e)}"}
    finally:
        conn.close()


# ==========================================
# 4. 승차권 양도
# ==========================================
def transfer_ticket(user_id: str, reservation_id: int, recipient_id: str, recipient_name: str):
    """등록 학생에게 유료 승차권을 이전하며 미탑승 왕복권은 두 장을 함께 옮긴다."""
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        conn.execute("BEGIN IMMEDIATE")
        cursor.execute("""
            SELECT r.reservation_id, r.user_id, r.status, r.direction, r.operation_date,
                   r.booking_group_token, s.departure_time, rt.route_type
            FROM reservations r
            JOIN schedule_instances si ON r.instance_id = si.instance_id
            JOIN schedules s ON si.schedule_id = s.schedule_id
            JOIN routes rt ON s.route_id = rt.route_id
            WHERE r.reservation_id = ? AND r.user_id = ?
        """, (reservation_id, user_id))
        ticket = cursor.fetchone()
        if not ticket:
            return {"success": False, "message": "양도할 승차권을 찾을 수 없습니다."}
        if ticket["status"] != "RESERVED":
            return {"success": False, "message": "예약 상태의 승차권만 양도할 수 있습니다."}
        if ticket["route_type"] != "PAID":
            return {"success": False, "message": "승차권 양도는 유료 셔틀만 이용할 수 있습니다."}
        if recipient_id == user_id:
            return {"success": False, "message": "본인에게는 승차권을 양도할 수 없습니다."}

        # 로그인 이력이 있는 등록 학생의 학번과 이름이 모두 일치해야 한다.
        cursor.execute(
            "SELECT user_id, name, suspended_until FROM users WHERE user_id = ? AND name = ?",
            (recipient_id, recipient_name),
        )
        recipient = cursor.fetchone()
        if not recipient:
            return {"success": False, "message": "학번과 이름이 일치하는 등록 학생을 찾을 수 없습니다."}
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if ticket["route_type"] == "FREE" and recipient["suspended_until"] and recipient["suspended_until"] > now_str:
            return {"success": False, "message": "노쇼 이용 제한 중인 학생에게는 양도할 수 없습니다."}

        targets = [ticket]
        # 등교 전 왕복권은 일부만 떼어 양도하지 않고 등교·하교권을 함께 이전한다.
        # 등교 체크인 후에는 아직 사용하지 않은 하교권만 양도할 수 있다.
        if ticket["route_type"] == "PAID" and ticket["booking_group_token"]:
            cursor.execute("""
                SELECT r.reservation_id, r.status, r.direction, r.operation_date,
                       r.booking_group_token, s.departure_time, rt.route_type
                FROM reservations r
                JOIN schedule_instances si ON r.instance_id = si.instance_id
                JOIN schedules s ON si.schedule_id = s.schedule_id
                JOIN routes rt ON s.route_id = rt.route_id
                WHERE r.booking_group_token = ? AND r.user_id = ?
                ORDER BY r.direction
            """, (ticket["booking_group_token"], user_id))
            grouped = cursor.fetchall()
            inbound = next((item for item in grouped if item["direction"] == "TO_SCHOOL"), None)
            if inbound and inbound["status"] == "RESERVED":
                targets = [item for item in grouped if item["status"] == "RESERVED"]

        for target in targets:
            # 받는 학생의 같은 날짜·방향 승차권과 충돌하면 양도를 중단한다.
            can_transfer, time_msg = check_cancellation_time(target["operation_date"], target["departure_time"])
            if not can_transfer:
                return {"success": False, "message": f"출발 10분 전까지만 양도할 수 있습니다. ({time_msg})"}
            cursor.execute("""
                SELECT 1 FROM reservations
                WHERE user_id = ? AND operation_date = ? AND direction = ?
                  AND status IN ('RESERVED', 'CHECKED_IN')
            """, (recipient_id, target["operation_date"], target["direction"]))
            if cursor.fetchone():
                direction_name = "등교" if target["direction"] == "TO_SCHOOL" else "하교"
                return {"success": False, "message": f"받는 학생에게 같은 날 {direction_name} 예약이 이미 있습니다."}

        for target in targets:
            cursor.execute(
                "UPDATE reservations SET user_id = ? WHERE reservation_id = ? AND user_id = ? AND status = 'RESERVED'",
                (recipient_id, target["reservation_id"], user_id),
            )
            if cursor.rowcount != 1:
                conn.rollback()
                return {"success": False, "message": "양도 중 예약 상태가 변경되었습니다. 다시 확인해 주세요."}

        conn.commit()
        label = "유료 왕복 승차권" if len(targets) > 1 else "승차권"
        return {"success": True, "message": f"{label}을 {recipient_name} 학생에게 양도했습니다."}
    except sqlite3.IntegrityError:
        conn.rollback()
        return {"success": False, "message": "받는 학생의 기존 예약과 충돌하여 양도하지 못했습니다."}
    except Exception as exc:
        conn.rollback()
        return {"success": False, "message": f"양도 실패: {str(exc)}"}
    finally:
        conn.close()


# ==========================================
# 5. 모바일 승차권 탑승 체크인 함수
# ==========================================
def checkin_ticket(qr_token: str):
    conn = get_db_connection()
    cursor = conn.cursor()

    try:
        cursor.execute("SELECT reservation_id, status FROM reservations WHERE qr_code_token = ?", (qr_token,))
        res = cursor.fetchone()

        if not res:
            return {"success": False, "message": "유효하지 않은 승차권 토큰입니다."}
        if res["status"] == "CHECKED_IN":
            return {"success": False, "message": "이미 탑승 처리가 완료된 승차권입니다."}
        if res["status"] != "RESERVED":
            return {"success": False, "message": f"탑승 불가 상태의 승차권입니다. (현재: {res['status']})"}

        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cursor.execute("""
            UPDATE reservations 
            SET status = 'CHECKED_IN', checked_in_at = ?
            WHERE reservation_id = ?
        """, (now_str, res["reservation_id"]))

        conn.commit()
        return {"success": True, "message": "탑승 체크인이 정상 완료되었습니다."}
    finally:
        conn.close()


# ==========================================
# 6. 미체크인 노쇼 일괄 판정 스케줄러/배치 함수
# ==========================================
def process_auto_noshow():
    """출발 시간이 지났는데 미취소/미체크인인 예약을 일괄 NOSHOW 처리"""
    conn = get_db_connection()
    cursor = conn.cursor()

    now_date = datetime.now().strftime("%Y-%m-%d")
    now_time = datetime.now().strftime("%H:%M")

    try:
        conn.execute("BEGIN IMMEDIATE")

        # 대상 예약 ID 및 사용자 조회
        cursor.execute("""
            SELECT r.reservation_id, r.user_id, rt.route_type
            FROM reservations r
            JOIN schedule_instances si ON r.instance_id = si.instance_id
            JOIN schedules s ON si.schedule_id = s.schedule_id
            JOIN routes rt ON s.route_id = rt.route_id
            WHERE r.status = 'RESERVED'
              AND (
                  si.operation_date < ? 
                  OR (si.operation_date = ? AND s.departure_time <= ?)
              )
        """, (now_date, now_date, now_time))
        targets = cursor.fetchall()

        noshow_users = []
        for row in targets:
            cursor.execute("UPDATE reservations SET status = 'NOSHOW' WHERE reservation_id = ?", (row["reservation_id"],))
            # 유료 노선은 운임을 지불한 승차권이므로 노쇼 횟수와 이용 제한에 반영하지 않는다.
            if row["route_type"] == "PAID":
                continue
            cursor.execute("UPDATE users SET noshow_count = noshow_count + 1 WHERE user_id = ?", (row["user_id"],))
            noshow_users.append(row["user_id"])

            # 노쇼 3회 누적 시 7일 정지 자동 부여
            cursor.execute("""
                UPDATE users 
                SET suspended_until = datetime('now', '+7 days', 'localtime')
                WHERE user_id = ? AND noshow_count >= 3
            """, (row["user_id"],))

        conn.commit()
        return {"success": True, "processed_count": len(targets), "affected_users": noshow_users}
    except Exception as e:
        conn.rollback()
        return {"success": False, "message": f"노쇼 배치 실패: {str(e)}"}
    finally:
        conn.close()
