import sqlite3
import os
import re
import time
from datetime import datetime, timedelta
from pathlib import Path
from flask import Flask, render_template, request, redirect, url_for, flash, session, jsonify
from service import (
    reserve_bus,
    cancel_bus,
    transfer_ticket,
    checkin_ticket,
    ensure_schedule_instances,
    process_auto_noshow,
)

app = Flask(__name__)
app.secret_key = os.environ.get("SHUTTLE_SECRET_KEY", "local-development-secret-change-me")
BASE_DIR = Path(__file__).resolve().parent
DB_NAME = str(BASE_DIR / "shuttle_bus.db")
_last_maintenance_at = 0.0

def get_db():
    conn = sqlite3.connect(DB_NAME, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


@app.context_processor
def inject_user_status():
    """모든 화면에 노쇼 누적 횟수와 현재 무료 예약 제한 상태를 제공한다."""
    if "user_id" not in session:
        return {"noshow_count": 0, "reservation_blocked": False, "suspended_until": None}
    conn = get_db()
    user = conn.execute(
        "SELECT noshow_count, suspended_until FROM users WHERE user_id = ?",
        (session["user_id"],),
    ).fetchone()
    conn.close()
    if not user:
        return {"noshow_count": 0, "reservation_blocked": False, "suspended_until": None}
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    blocked = bool(user["suspended_until"] and user["suspended_until"] > now_str)
    return {
        "noshow_count": user["noshow_count"],
        "reservation_blocked": blocked,
        "suspended_until": user["suspended_until"],
    }


@app.before_request
def run_periodic_maintenance():
    """새 날짜의 배차를 만들고 출발한 미탑승 예약을 자동으로 노쇼 처리한다."""
    global _last_maintenance_at
    now = time.monotonic()
    if now - _last_maintenance_at < 60:
        return

    ensure_schedule_instances(days=2)
    process_auto_noshow()
    _last_maintenance_at = now

# ----------------------------------------------------
# 1. 로그인 / 세션 
# ----------------------------------------------------
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        student_id = request.form.get("student_id", "").strip()
        name = request.form.get("name", "").strip()
        if not student_id or not name:
            flash("학번과 이름을 모두 입력해 주세요.", "danger")
            return redirect(url_for("login"))

        if not re.fullmatch(r"\d{8}", student_id):
            flash("학번은 숫자 8자리로 입력해 주세요.", "danger")
            return redirect(url_for("login"))
        if not re.fullmatch(r"[가-힣A-Za-z ]{2,30}", name):
            flash("이름 형식을 확인해 주세요.", "danger")
            return redirect(url_for("login"))

        conn = get_db()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM users WHERE user_id = ?", (student_id,))
        user = cursor.fetchone()
        
        if not user:
            cursor.execute("INSERT INTO users (user_id, name) VALUES (?, ?)", (student_id, name))
            conn.commit()
            cursor.execute("SELECT * FROM users WHERE user_id = ?", (student_id,))
            user = cursor.fetchone()
        elif user["name"] != name:
            flash("학번과 이름이 일치하지 않습니다.", "danger")
            conn.close()
            return redirect(url_for("login"))

        session["user_id"] = user["user_id"]
        session["name"] = user["name"]
        conn.close()
        return redirect(url_for("index"))

    return render_template("login.html")

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))

# ----------------------------------------------------
# 2. 메인 화면
# ----------------------------------------------------
HOME_PLACE_SQL = "TRIM(REPLACE(REPLACE(r.route_name, '(무료)', ''), '(유료)', ''))"


def get_home_schedule_data(requested_place=""):
    """예약 홈의 즐겨찾기와 장소별 배차를 한 번에 조회한다."""
    conn = get_db()
    cursor = conn.cursor()
    now = datetime.now()
    today_str = now.strftime("%Y-%m-%d")
    tomorrow = now + timedelta(days=1)
    tomorrow_str = tomorrow.strftime("%Y-%m-%d")
    current_time_str = now.strftime("%H:%M")
    days_map = {0: 'MON', 1: 'TUE', 2: 'WED', 3: 'THU', 4: 'FRI', 5: 'SAT', 6: 'SUN'}
    today_dow = days_map[now.weekday()]
    tomorrow_dow = days_map[tomorrow.weekday()]
    is_after_cutoff = now.hour > 18 or (now.hour == 18 and now.minute >= 30)

    cursor.execute(f"""
        SELECT DISTINCT {HOME_PLACE_SQL} AS place
        FROM schedules s JOIN routes r ON s.route_id = r.route_id
        ORDER BY place
    """)
    place_options = [row["place"] for row in cursor.fetchall()]
    selected_place = requested_place.strip()
    if selected_place not in place_options:
        selected_place = ""

    favorite_date_clause = """
        ((si.operation_date = ? AND s.departure_time >= ? AND f.target_day_of_week = ?)
         OR (si.operation_date = ? AND f.target_day_of_week = ?))
    """ if is_after_cutoff else """
        (si.operation_date = ? AND s.departure_time >= ? AND f.target_day_of_week = ?)
    """
    favorite_params = (
        (session["user_id"], today_str, current_time_str, today_dow, tomorrow_str, tomorrow_dow)
        if is_after_cutoff else
        (session["user_id"], today_str, current_time_str, today_dow)
    )
    cursor.execute(f"""
        SELECT si.instance_id, si.operation_date, si.total_capacity, si.booked_count,
               s.departure_place, s.departure_time, s.arrival_place, s.arrival_time,
               r.route_name, r.route_type, r.direction
        FROM favorites f
        JOIN schedule_instances si ON f.schedule_id = si.schedule_id
        JOIN schedules s ON si.schedule_id = s.schedule_id
        JOIN routes r ON s.route_id = r.route_id
        WHERE f.user_id = ? AND si.is_active = 1 AND {favorite_date_clause}
        ORDER BY si.operation_date, s.departure_time
    """, favorite_params)
    fav_schedules = cursor.fetchall()

    def fetch_schedules(operation_date, include_past_filter):
        time_clause = "AND s.departure_time >= ?" if include_past_filter else ""
        params = [operation_date]
        if include_past_filter:
            params.append(current_time_str)
        params.extend([selected_place, selected_place])
        cursor.execute(f"""
            SELECT si.instance_id, si.operation_date, si.total_capacity, si.booked_count,
                   s.departure_place, s.departure_time, s.arrival_place, s.arrival_time,
                   r.route_name, r.route_type, r.direction
            FROM schedule_instances si
            JOIN schedules s ON si.schedule_id = s.schedule_id
            JOIN routes r ON s.route_id = r.route_id
            WHERE si.operation_date = ? AND si.is_active = 1 {time_clause}
              AND (? = '' OR {HOME_PLACE_SQL} = ?)
            ORDER BY CASE r.direction WHEN 'TO_SCHOOL' THEN 0 ELSE 1 END, s.departure_time
        """, params)
        return cursor.fetchall()

    today_schedules = fetch_schedules(today_str, True)
    tomorrow_schedules = fetch_schedules(tomorrow_str, False) if is_after_cutoff else []
    conn.close()
    return {
        "fav_schedules": fav_schedules,
        "today_schedules": today_schedules,
        "tomorrow_schedules": tomorrow_schedules,
        "today_display": f"{now.month}월 {now.day}일",
        "tomorrow_display": f"{tomorrow.month}월 {tomorrow.day}일",
        "selected_place": selected_place,
        "place_options": place_options,
    }


@app.route("/")
def index():
    if "user_id" not in session:
        return redirect(url_for("login"))
    data = get_home_schedule_data(request.args.get("place", ""))
    return render_template("index.html", **data)


@app.route("/home-schedules")
def home_schedules():
    """장소 버튼 선택 시 페이지 전체가 아닌 배차 영역만 갱신한다."""
    if "user_id" not in session:
        return jsonify({"status": "error", "message": "로그인이 필요합니다."}), 401
    data = get_home_schedule_data(request.args.get("place", ""))
    html = render_template("_home_schedule_results.html", **data)
    return jsonify({"status": "success", "html": html, "selected_place": data["selected_place"]})

# ----------------------------------------------------
# 3. 새로운 탭: 요일별 전체 시간표 및 즐겨찾기 설정
# ----------------------------------------------------
@app.route("/full-schedule")
def full_schedule():
    if "user_id" not in session: return redirect(url_for("login"))

    day_names = {"MON":"월요일", "TUE":"화요일", "WED":"수요일", "THU":"목요일", "FRI":"금요일"}
    days_map = {0: 'MON', 1: 'TUE', 2: 'WED', 3: 'THU', 4: 'FRI', 5: 'MON', 6: 'MON'}
    default_day = days_map.get(datetime.now().weekday(), 'MON')
    target_day = request.args.get("day", default_day)
    if target_day not in day_names:
        target_day = default_day
    direction = request.args.get("direction", "TO_SCHOOL")
    if direction not in {"TO_SCHOOL", "TO_HOME"}:
        direction = "TO_SCHOOL"
    place_field = "s.departure_place" if direction == "TO_SCHOOL" else "s.arrival_place"
    
    conn = get_db()
    cursor = conn.cursor()

    cursor.execute(f"""
        SELECT DISTINCT {place_field} AS place
        FROM schedules s
        JOIN routes r ON s.route_id = r.route_id
        WHERE s.operating_days LIKE ? AND r.direction = ?
        ORDER BY place
    """, (f"%{target_day}%", direction))
    place_options = [row["place"] for row in cursor.fetchall()]
    selected_place = request.args.get("place", "").strip()
    if selected_place not in place_options:
        selected_place = ""
    
    cursor.execute("""
        SELECT s.schedule_id, s.departure_place, s.departure_time, s.arrival_place, s.arrival_time,
               r.route_name, r.route_type, r.direction
        FROM schedules s
        JOIN routes r ON s.route_id = r.route_id
        WHERE s.operating_days LIKE ? AND r.direction = ?
          AND (? = '' OR {place_field} = ?)
        ORDER BY s.departure_time ASC
    """.format(place_field=place_field), (f"%{target_day}%", direction, selected_place, selected_place))
    all_schedules = cursor.fetchall()
    
    cursor.execute("SELECT schedule_id FROM favorites WHERE user_id = ? AND target_day_of_week = ?", (session['user_id'], target_day))
    user_favs = [row['schedule_id'] for row in cursor.fetchall()]
    conn.close()
    
    return render_template(
        "full_schedule.html",
        schedules=all_schedules,
        user_favs=user_favs,
        target_day=target_day,
        day_names=day_names,
        direction=direction,
        selected_place=selected_place,
        place_options=place_options,
    )

# 🔥 굳건해진 즐겨찾기 토글 기능 (에러 방어 로직 추가)
@app.route("/toggle-favorite", methods=["POST"])
def toggle_favorite():
    if "user_id" not in session: 
        return jsonify({"status": "error", "message": "로그인이 필요합니다."}), 401
    
    # 캐시 때문에 예전 폼 방식(form)으로 오든, 신규 통신 방식(json)으로 오든 찰떡같이 받아줌
    if request.is_json:
        data = request.get_json(silent=True) or {}
    else:
        data = request.form

    schedule_id = data.get("schedule_id")
    target_day = data.get("target_day")
    if not str(schedule_id).isdigit() or target_day not in {"MON", "TUE", "WED", "THU", "FRI"}:
        return jsonify({"status": "error", "message": "잘못된 즐겨찾기 요청입니다."}), 400

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT 1 FROM schedules
        WHERE schedule_id = ? AND operating_days LIKE ?
    """, (int(schedule_id), f"%{target_day}%"))
    if not cursor.fetchone():
        conn.close()
        return jsonify({"status": "error", "message": "해당 요일에 운행하지 않는 노선입니다."}), 400

    cursor.execute("SELECT favorite_id FROM favorites WHERE user_id = ? AND schedule_id = ? AND target_day_of_week = ?", (session['user_id'], schedule_id, target_day))
    fav = cursor.fetchone()
    
    if fav:
        cursor.execute("DELETE FROM favorites WHERE favorite_id = ?", (fav['favorite_id'],))
        action = "removed"
    else:
        cursor.execute("INSERT INTO favorites (user_id, schedule_id, target_day_of_week) VALUES (?, ?, ?)", (session['user_id'], int(schedule_id), target_day))
        action = "added"
        
    conn.commit()
    conn.close()
    
    # 요청 들어온 방식에 맞춰서 응답도 다르게 내려줌
    if request.is_json:
        return jsonify({"status": "success", "action": action})
    else:
        return redirect(url_for("full_schedule", day=target_day))

# ----------------------------------------------------
# 4. 예약 / 취소 / 체크인 내역
# ----------------------------------------------------
@app.route("/reserve/", methods=["GET", "POST"])
@app.route("/reserve", methods=["POST"])
def reserve(instance_id=None):
    if "user_id" not in session: 
        return redirect(url_for("login"))
    
    if instance_id is None:
        instance_id = request.args.get("instance_id") or request.form.get("instance_id")
    
    if not instance_id:
        flash("잘못된 접근입니다. 예약할 버스 정보를 찾을 수 없습니다.", "danger")
        return redirect(url_for("index"))
        
    try:
        instance_id = int(instance_id)
    except (TypeError, ValueError):
        flash("잘못된 배차 번호입니다.", "danger")
        return redirect(url_for("index"))

    # (유료 버스) 좌석 선택 화면 띄우기
    if request.method == "GET":
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute("SELECT si.instance_id, si.operation_date, r.route_type, r.route_name, r.direction, s.departure_time, s.departure_place, s.arrival_place FROM schedule_instances si JOIN schedules s ON si.schedule_id = s.schedule_id JOIN routes r ON s.route_id = r.route_id WHERE si.instance_id = ?", (instance_id,))
        inst = cursor.fetchone()
        if inst and inst["route_type"] == "PAID":
            cursor.execute("SELECT seat_id, seat_number, is_occupied FROM seats WHERE instance_id = ? ORDER BY seat_number ASC", (instance_id,))
            seats = cursor.fetchall()
            conn.close()
            return render_template("seat_select.html", inst=inst, seats=seats)
        conn.close()
        return redirect(url_for("index"))

    # 실제 예약 비즈니스 로직 실행
    seat_number_str = request.form.get("seat_number")
    try:
        seat_number = int(seat_number_str) if seat_number_str else None
    except ValueError:
        flash("좌석 번호가 올바르지 않습니다.", "danger")
        return redirect(url_for("index"))
    
    result = reserve_bus(session["user_id"], instance_id, seat_number)
    
    if result["success"]: 
        flash(result["message"], "success")
    else: 
        flash(result["message"], "danger")
        
    return redirect(url_for("my_tickets") if result["success"] else url_for("index"))

@app.route("/my-tickets")
def my_tickets():
    if "user_id" not in session: return redirect(url_for("login"))
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT r.reservation_id, r.operation_date, r.status, r.boarding_order, r.qr_code_token,
               r.direction, r.booking_group_token,
               s.departure_place, s.departure_time, s.arrival_place, s.arrival_time,
               rt.route_name, rt.route_type, st.seat_number,
               (SELECT rin.status FROM reservations rin
                WHERE rin.booking_group_token = r.booking_group_token
                  AND rin.direction = 'TO_SCHOOL' LIMIT 1) AS inbound_status
        FROM reservations r
        JOIN schedule_instances si ON r.instance_id = si.instance_id
        JOIN schedules s ON si.schedule_id = s.schedule_id
        JOIN routes rt ON s.route_id = rt.route_id
        LEFT JOIN seats st ON r.seat_id = st.seat_id
        WHERE r.user_id = ? AND r.status != 'CANCELLED'
        ORDER BY r.operation_date DESC, s.departure_time ASC
    """, (session["user_id"],))
    tickets = cursor.fetchall()
    conn.close()
    return render_template("my_tickets.html", tickets=tickets)

@app.route("/cancel/<int:reservation_id>", methods=["POST"])
def cancel(reservation_id):
    if "user_id" not in session: return redirect(url_for("login"))
    result = cancel_bus(session["user_id"], reservation_id)
    if result["success"]: flash(result["message"], "success")
    else: flash(result["message"], "danger")
    return redirect(url_for("my_tickets"))


@app.route("/transfer/<int:reservation_id>", methods=["POST"])
def transfer(reservation_id):
    """학번과 이름을 검증한 뒤 유료 승차권 양도를 처리한다."""
    if "user_id" not in session:
        return redirect(url_for("login"))
    recipient_id = request.form.get("recipient_id", "").strip()
    recipient_name = request.form.get("recipient_name", "").strip()
    if not re.fullmatch(r"\d{8}", recipient_id) or not re.fullmatch(r"[가-힣A-Za-z ]{2,30}", recipient_name):
        flash("받는 학생의 학번 8자리와 이름을 정확히 입력해 주세요.", "danger")
        return redirect(url_for("my_tickets"))
    result = transfer_ticket(session["user_id"], reservation_id, recipient_id, recipient_name)
    flash(result["message"], "success" if result["success"] else "danger")
    return redirect(url_for("my_tickets"))

@app.route("/checkin/<qr_token>", methods=["POST"])
def checkin(qr_token):
    result = checkin_ticket(qr_token)
    if result["success"]: flash(result["message"], "success")
    else: flash(result["message"], "danger")
    return redirect(url_for("my_tickets"))


if __name__ == "__main__":
    # macOS의 AirPlay 수신기(ControlCenter)가 5000번 포트를 사용하는
    # 경우가 있어 충돌을 피하도록 개발 서버는 5001번에서 실행합니다.
    app.run(
        host=os.environ.get("SHUTTLE_HOST", "127.0.0.1"),
        port=int(os.environ.get("SHUTTLE_PORT", "5001")),
        debug=os.environ.get("SHUTTLE_DEBUG", "1") == "1",
    )
