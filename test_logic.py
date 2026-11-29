"""실제 shuttle_bus.db를 건드리지 않는 통합 검증 테스트."""

import sqlite3
import tempfile
import threading
import time
import unittest
from datetime import datetime as real_datetime
from pathlib import Path
from unittest.mock import patch

import app as webapp
import service


FIXED_NOW = real_datetime(2026, 9, 28, 19, 0, 0)


class FixedDateTime(real_datetime):
    @classmethod
    def now(cls, tz=None):
        return FIXED_NOW


class MiddayDateTime(real_datetime):
    @classmethod
    def now(cls, tz=None):
        return real_datetime(2026, 9, 29, 12, 0, 0)


class ShuttleIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self.temp_dir.name) / "test.db")
        schema = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
        conn = sqlite3.connect(self.db_path)
        conn.executescript(schema)
        conn.executemany(
            "INSERT INTO users (user_id, name, noshow_count, suspended_until) VALUES (?, ?, ?, ?)",
            [
                ("20260001", "홍길동", 0, None),
                ("20260002", "김경동", 0, None),
                ("20260003", "제재학생", 3, "2026-12-31 23:59:59"),
            ],
        )
        conn.execute("INSERT INTO routes (route_name, route_type, direction, fare) VALUES ('무료 등교', 'FREE', 'TO_SCHOOL', 0)")
        free_route = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        conn.execute("INSERT INTO routes (route_name, route_type, direction, fare) VALUES ('유료 등교', 'PAID', 'TO_SCHOOL', 5000)")
        paid_route = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        conn.execute("INSERT INTO routes (route_name, route_type, direction, fare) VALUES ('유료 등교', 'PAID', 'TO_HOME', 5000)")
        paid_home_route = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        conn.execute("INSERT INTO routes (route_name, route_type, direction, fare) VALUES ('무료 하교', 'FREE', 'TO_HOME', 0)")
        home_route = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        conn.execute("INSERT INTO schedules (route_id, departure_place, departure_time, arrival_place, arrival_time, bus_count, capacity_per_bus, operating_days) VALUES (?, '출발지', '08:00', '학교', '09:00', 1, 1, 'TUE')", (free_route,))
        free_schedule = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        conn.execute("INSERT INTO schedules (route_id, departure_place, departure_time, arrival_place, arrival_time, bus_count, capacity_per_bus, operating_days) VALUES (?, '출발지', '09:00', '학교', '10:00', 1, 2, 'TUE')", (paid_route,))
        paid_schedule = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        conn.execute("INSERT INTO schedules (route_id, departure_place, departure_time, arrival_place, arrival_time, bus_count, capacity_per_bus, operating_days) VALUES (?, '학교', '17:30', '유료도착지', '18:30', 1, 2, 'TUE')", (paid_home_route,))
        paid_home_schedule = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        conn.execute("INSERT INTO schedules (route_id, departure_place, departure_time, arrival_place, arrival_time, bus_count, capacity_per_bus, operating_days) VALUES (?, '학교', '18:00', '귀가지', '19:00', 1, 2, 'TUE')", (home_route,))
        conn.execute("INSERT INTO schedule_instances (schedule_id, operation_date, total_capacity) VALUES (?, '2026-09-29', 1)", (free_schedule,))
        self.free_instance = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        conn.execute("INSERT INTO schedule_instances (schedule_id, operation_date, total_capacity) VALUES (?, '2026-09-29', 2)", (paid_schedule,))
        self.paid_instance = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        conn.execute("INSERT INTO schedule_instances (schedule_id, operation_date, total_capacity) VALUES (?, '2026-09-29', 2)", (paid_home_schedule,))
        self.paid_home_instance = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        conn.executemany("INSERT INTO seats (instance_id, seat_number) VALUES (?, ?)", [(self.paid_instance, 1), (self.paid_instance, 2)])
        conn.executemany("INSERT INTO seats (instance_id, seat_number) VALUES (?, ?)", [(self.paid_home_instance, 1), (self.paid_home_instance, 2)])
        conn.commit()
        conn.close()

        self.db_patches = [
            patch.object(service, "DB_NAME", self.db_path),
            patch.object(webapp, "DB_NAME", self.db_path),
            patch.object(service, "datetime", FixedDateTime),
            patch.object(webapp, "datetime", FixedDateTime),
        ]
        for item in self.db_patches:
            item.start()
            self.addCleanup(item.stop)
        self.addCleanup(self.temp_dir.cleanup)

    def db_value(self, query, params=()):
        conn = sqlite3.connect(self.db_path)
        value = conn.execute(query, params).fetchone()[0]
        conn.close()
        return value

    def test_free_capacity_never_exceeds_limit(self):
        results = []
        barrier = threading.Barrier(2)

        def reserve(user_id):
            barrier.wait()
            results.append(service.reserve_bus(user_id, self.free_instance))

        threads = [threading.Thread(target=reserve, args=(user,)) for user in ("20260001", "20260002")]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        self.assertEqual(sum(result["success"] for result in results), 1)
        self.assertEqual(self.db_value("SELECT booked_count FROM schedule_instances WHERE instance_id = ?", (self.free_instance,)), 1)

    def test_free_ticket_cannot_be_transferred(self):
        result = service.reserve_bus("20260001", self.free_instance)
        self.assertTrue(result["success"])
        transfer = service.transfer_ticket("20260001", result["reservation_id"], "20260002", "김경동")
        self.assertFalse(transfer["success"])
        self.assertIn("유료 셔틀만", transfer["message"])

    def test_cancel_restores_capacity(self):
        result = service.reserve_bus("20260001", self.free_instance)
        self.assertTrue(result["success"])
        cancelled = service.cancel_bus("20260001", result["reservation_id"])
        self.assertTrue(cancelled["success"])
        self.assertEqual(self.db_value("SELECT booked_count FROM schedule_instances WHERE instance_id = ?", (self.free_instance,)), 0)

    def test_paid_seat_cannot_be_claimed_twice(self):
        first = service.reserve_bus("20260001", self.paid_instance, 1)
        second = service.reserve_bus("20260002", self.paid_instance, 1)
        self.assertTrue(first["success"])
        self.assertFalse(second["success"])
        self.assertEqual(self.db_value("SELECT is_occupied FROM seats WHERE instance_id = ? AND seat_number = 1", (self.paid_instance,)), 1)

    def test_paid_school_reservation_issues_roundtrip_same_seat(self):
        result = service.reserve_bus("20260001", self.paid_instance, 2)
        self.assertTrue(result["success"])
        self.assertIn("왕복", result["message"])
        conn = sqlite3.connect(self.db_path)
        rows = conn.execute("SELECT direction, booking_group_token FROM reservations WHERE user_id = ? ORDER BY direction", ("20260001",)).fetchall()
        return_seat = conn.execute("SELECT is_occupied FROM seats WHERE instance_id = ? AND seat_number = 2", (self.paid_home_instance,)).fetchone()[0]
        conn.close()
        self.assertEqual(len(rows), 2)
        self.assertEqual({row[0] for row in rows}, {"TO_SCHOOL", "TO_HOME"})
        self.assertEqual(rows[0][1], rows[1][1])
        self.assertEqual(return_seat, 1)

    def test_paid_home_only_opens_after_morning_departure(self):
        early = service.reserve_bus("20260001", self.paid_home_instance, 1)
        self.assertFalse(early["success"])
        self.assertIn("등교편 출발 후", early["message"])
        with patch.object(service, "datetime", MiddayDateTime):
            available = service.reserve_bus("20260001", self.paid_home_instance, 1)
        self.assertTrue(available["success"])
        self.assertEqual(self.db_value("SELECT COUNT(*) FROM reservations WHERE user_id = '20260001'"), 1)

    def test_paid_noshow_does_not_increment_penalty(self):
        conn = sqlite3.connect(self.db_path)
        conn.execute("INSERT INTO schedule_instances (schedule_id, operation_date, total_capacity, booked_count) SELECT schedule_id, '2026-09-28', 2, 1 FROM schedule_instances WHERE instance_id = ?", (self.paid_instance,))
        past_instance = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        conn.execute("INSERT INTO reservations (user_id, instance_id, operation_date, direction, qr_code_token) VALUES ('20260001', ?, '2026-09-28', 'TO_SCHOOL', 'paid-past')", (past_instance,))
        conn.commit(); conn.close()
        result = service.process_auto_noshow()
        self.assertTrue(result["success"])
        self.assertEqual(self.db_value("SELECT noshow_count FROM users WHERE user_id = '20260001'"), 0)

    def test_three_free_noshows_apply_seven_day_suspension(self):
        conn = sqlite3.connect(self.db_path)
        schedule_id = conn.execute("SELECT schedule_id FROM schedule_instances WHERE instance_id = ?", (self.free_instance,)).fetchone()[0]
        for index, operation_date in enumerate(("2026-09-25", "2026-09-26", "2026-09-27"), start=1):
            conn.execute("INSERT INTO schedule_instances (schedule_id, operation_date, total_capacity, booked_count) VALUES (?, ?, 1, 1)", (schedule_id, operation_date))
            instance_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
            conn.execute("INSERT INTO reservations (user_id, instance_id, operation_date, direction, qr_code_token) VALUES ('20260001', ?, ?, 'TO_SCHOOL', ?)", (instance_id, operation_date, f"free-noshow-{index}"))
        conn.commit(); conn.close()
        result = service.process_auto_noshow()
        self.assertEqual(result["processed_count"], 3)
        self.assertEqual(self.db_value("SELECT noshow_count FROM users WHERE user_id = '20260001'"), 3)
        self.assertIsNotNone(self.db_value("SELECT suspended_until FROM users WHERE user_id = '20260001'"))

    def test_ticket_transfer_checks_identity_and_moves_roundtrip(self):
        result = service.reserve_bus("20260001", self.paid_instance, 1)
        self.assertTrue(result["success"])
        denied = service.transfer_ticket("20260001", result["reservation_id"], "20260002", "틀린이름")
        self.assertFalse(denied["success"])
        moved = service.transfer_ticket("20260001", result["reservation_id"], "20260002", "김경동")
        self.assertTrue(moved["success"])
        self.assertEqual(self.db_value("SELECT COUNT(*) FROM reservations WHERE user_id = '20260002'"), 2)

    def test_my_tickets_shows_roundtrip_transfer_controls_and_noshow_count(self):
        result = service.reserve_bus("20260001", self.paid_instance, 1)
        self.assertTrue(result["success"])
        webapp._last_maintenance_at = time.monotonic()
        webapp.app.config.update(TESTING=True, SECRET_KEY="test")
        with webapp.app.test_client() as client:
            with client.session_transaction() as user_session:
                user_session["user_id"] = "20260001"
                user_session["name"] = "홍길동"
            page = client.get("/my-tickets")
            self.assertEqual(page.status_code, 200)
            self.assertIn("유료 왕복 · 등교".encode(), page.data)
            self.assertIn("승차권 양도".encode(), page.data)
            self.assertIn("노쇼 0회".encode(), page.data)
            self.assertIn("유료 셔틀은 운임을 지불".encode(), page.data)

    def test_daily_direction_duplicate_is_blocked(self):
        self.assertTrue(service.reserve_bus("20260001", self.free_instance)["success"])
        duplicate = service.reserve_bus("20260001", self.paid_instance, 2)
        self.assertFalse(duplicate["success"])
        self.assertIn("1일 1회", duplicate["message"])

    def test_invalid_instance_and_suspended_user_are_blocked(self):
        self.assertFalse(service.reserve_bus("20260001", 999999)["success"])
        suspended = service.reserve_bus("20260003", self.free_instance)
        self.assertFalse(suspended["success"])
        self.assertIn("예약이 제한", suspended["message"])
        self.assertTrue(service.reserve_bus("20260003", self.paid_instance, 1)["success"])

    def test_past_departure_is_blocked(self):
        conn = sqlite3.connect(self.db_path)
        schedule_id = conn.execute("SELECT schedule_id FROM schedule_instances WHERE instance_id = ?", (self.free_instance,)).fetchone()[0]
        conn.execute("INSERT INTO schedule_instances (schedule_id, operation_date, total_capacity) VALUES (?, '2026-09-28', 1)", (schedule_id,))
        past_instance = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        conn.commit(); conn.close()
        result = service.reserve_bus("20260001", past_instance)
        self.assertFalse(result["success"])
        self.assertIn("출발 시간이 지난", result["message"])

    def test_login_requires_valid_matching_student_information(self):
        webapp._last_maintenance_at = time.monotonic()
        webapp.app.config.update(TESTING=True, SECRET_KEY="test")
        with webapp.app.test_client() as client:
            self.assertEqual(client.get("/").status_code, 302)
            bad_format = client.post("/login", data={"student_id": "abc", "name": "홍길동"}, follow_redirects=True)
            self.assertIn("숫자 8자리".encode(), bad_format.data)
            mismatch = client.post("/login", data={"student_id": "20260001", "name": "다른이름"}, follow_redirects=True)
            self.assertIn("일치하지 않습니다".encode(), mismatch.data)
            success = client.post("/login", data={"student_id": "20260001", "name": "홍길동"})
            self.assertEqual(success.status_code, 302)

    def test_full_schedule_filters_by_day_direction_and_place(self):
        webapp._last_maintenance_at = time.monotonic()
        webapp.app.config.update(TESTING=True, SECRET_KEY="test")
        with webapp.app.test_client() as client:
            with client.session_transaction() as user_session:
                user_session["user_id"] = "20260001"
                user_session["name"] = "홍길동"

            school = client.get("/full-schedule?day=TUE&direction=TO_SCHOOL&place=출발지")
            self.assertEqual(school.status_code, 200)
            self.assertIn("무료 등교".encode(), school.data)
            self.assertNotIn("무료 하교".encode(), school.data)

            home = client.get("/full-schedule?day=TUE&direction=TO_HOME&place=귀가지")
            self.assertEqual(home.status_code, 200)
            self.assertIn("무료 하교".encode(), home.data)
            self.assertNotIn("무료 등교".encode(), home.data)
            self.assertIn("경동대 → 도착지".encode(), home.data)

    def test_home_place_filter_returns_partial_without_page_reload(self):
        webapp._last_maintenance_at = time.monotonic()
        webapp.app.config.update(TESTING=True, SECRET_KEY="test")
        with webapp.app.test_client() as client:
            with client.session_transaction() as user_session:
                user_session["user_id"] = "20260001"
                user_session["name"] = "홍길동"

            page = client.get("/")
            self.assertEqual(page.status_code, 200)
            self.assertIn("출발·도착지를 선택하세요".encode(), page.data)
            self.assertIn("무료 등교".encode(), page.data)
            self.assertIn("무료 하교".encode(), page.data)
            self.assertIn("무료 셔틀을 예약하시겠습니까?".encode(), page.data)

            partial = client.get("/home-schedules?place=무료%20등교")
            self.assertEqual(partial.status_code, 200)
            payload = partial.get_json()
            self.assertEqual(payload["status"], "success")
            self.assertIn("오늘 남은 배차", payload["html"])
            self.assertNotIn("page-hero", payload["html"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
