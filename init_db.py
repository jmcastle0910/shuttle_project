import sqlite3
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DB_NAME = BASE_DIR / "shuttle_bus.db"

def init_database():
    # 1. DB 파일 생성 및 연결
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()

    # 2. SQLite 외래키 제약조건 활성화
    cursor.execute("PRAGMA foreign_keys = ON;")

    # 3. schema.sql 읽어서 테이블 생성 실행
    with open(BASE_DIR / "schema.sql", "r", encoding="utf-8") as f:
        schema_sql = f.read()
    
    cursor.executescript(schema_sql)

    # 기존 데이터베이스도 삭제 없이 새 기능을 사용할 수 있도록 점진적으로 확장한다.
    reservation_columns = {
        row[1] for row in cursor.execute("PRAGMA table_info(reservations)").fetchall()
    }
    if "booking_group_token" not in reservation_columns:
        cursor.execute("ALTER TABLE reservations ADD COLUMN booking_group_token TEXT")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_reservation_booking_group ON reservations (booking_group_token)")
    conn.commit()
    conn.close()
    print(f"'{DB_NAME}' 데이터베이스 및 테이블 생성이 완료되었습니다!")

if __name__ == "__main__":
    init_database()
