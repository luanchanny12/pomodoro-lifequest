import os
from dotenv import load_dotenv

env_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "..", ".env")
load_dotenv(env_path)

from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker, declarative_base

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATABASE_URL = os.getenv("DATABASE_URL")

import sys
IS_TESTING = (
    "pytest" in sys.modules
    or os.getenv("PYTEST_CURRENT_TEST") is not None
    or os.getenv("TESTING", "").lower() in ("true", "1")
)

if IS_TESTING and not os.getenv("ALLOW_PRODUCTION_TEST"):
    # BẢO VỆ DỮ LIỆU TUYỆT ĐỐI: Khi chạy test, LUÔN LUÔN dùng database SQLite cô lập riêng
    # Tuyệt đối cấm kết nối vào Neon PostgreSQL production để tránh nguy cơ xóa nhầm dữ liệu người dùng thật!
    TEST_DB_PATH = os.path.join(BACKEND_DIR, "test_isolated.db")
    SQLALCHEMY_DATABASE_URL = f"sqlite:///{TEST_DB_PATH}"
    engine = create_engine(SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False})
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base = declarative_base()
elif DATABASE_URL and DATABASE_URL.strip().lower() != "auto":
    import re
    if DATABASE_URL.startswith("postgres://"):
        DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)
    
    # Loại bỏ channel_binding vì psycopg2 không hỗ trợ tham số này trong URL
    DATABASE_URL = re.sub(r"[?&]channel_binding=[^&]+", "", DATABASE_URL)
    if "?" not in DATABASE_URL and "&" in DATABASE_URL:
        DATABASE_URL = DATABASE_URL.replace("&", "?", 1)

    # Trên Windows (local dev), libpq có thể thiếu SNI nên cần endpoint option.
    # Trên Linux/Render, libpq đã hỗ trợ SNI chuẩn 100%, không can thiệp options để tránh xung đột SNI.
    if os.name == "nt" and "neon.tech" in DATABASE_URL and "options=" not in DATABASE_URL:
        m = re.search(r"@([a-z0-9\-]+)\.[a-z0-9\-\.]*neon\.tech", DATABASE_URL)
        if m:
            endpoint_id = m.group(1)
            sep = "&" if "?" in DATABASE_URL else "?"
            DATABASE_URL += f"{sep}options=endpoint%3D{endpoint_id}"

    is_postgres = DATABASE_URL.startswith("postgresql")
    try:
        temp_engine = create_engine(
            DATABASE_URL,
            pool_pre_ping=True,   # tự kết nối lại khi Supabase/Neon đóng connection idle
            pool_recycle=300,
            connect_args={"connect_timeout": 5} if is_postgres else {},
        )
        with temp_engine.connect() as test_conn:
            test_conn.execute(text("SELECT 1"))
        engine = temp_engine
    except Exception as db_err:
        print(f"[Database Warning] Could not connect to primary DATABASE_URL ({db_err}). Falling back to local SQLite lifequest.db!")
        DB_PATH = os.path.join(BACKEND_DIR, "lifequest.db")
        SQLALCHEMY_DATABASE_URL = f"sqlite:///{DB_PATH}"
        engine = create_engine(SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False})
else:
    DB_PATH = os.path.join(BACKEND_DIR, "lifequest.db")
    SQLALCHEMY_DATABASE_URL = f"sqlite:///{DB_PATH}"
    engine = create_engine(SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def ensure_schema_columns(db_engine):
    """Bổ sung an toàn các cột và index mới trên cả SQLite và PostgreSQL mà không làm mất dữ liệu."""
    from sqlalchemy import inspect as sqla_inspect

    inspector = sqla_inspect(db_engine)
    is_sqlite = db_engine.dialect.name == "sqlite"

    columns_to_add = [
        ("daily_matrix_tasks", "order_index", "INTEGER DEFAULT 0"),
        ("daily_matrix_tasks", "user_id", "INTEGER"),
        ("study_goals", "celestial_name", "VARCHAR"),
        ("study_goals", "user_id", "INTEGER"),
        ("study_goals", "goal_type", "VARCHAR DEFAULT 'hours'"),
        ("study_goals", "target_date", "DATE"),
        ("study_goals", "parent_id", "INTEGER"),
        ("study_goals", "planet_type", "VARCHAR DEFAULT 'earth'"),
        ("study_goals", "planet_data", "TEXT"),
        ("notification_settings", "app_public_url", "VARCHAR"),
        ("notification_settings", "last_morning_sent_date", "VARCHAR"),
        ("notification_settings", "last_evening_sent_date", "VARCHAR"),
        ("notification_settings", "last_deadline_nudge_date", "VARCHAR"),
        ("notification_settings", "telegram_deadline_reminder_enabled", "BOOLEAN DEFAULT TRUE"),
        ("notification_settings", "user_id", "INTEGER"),
        ("notification_settings", "telegram_school_daily_enabled", "BOOLEAN DEFAULT TRUE"),
        ("notification_settings", "school_daily_reminder_time", "VARCHAR DEFAULT '06:15'"),
        ("notification_settings", "last_school_daily_sent_date", "VARCHAR"),
        ("notification_settings", "telegram_pre_class_enabled", "BOOLEAN DEFAULT TRUE"),
        ("notification_settings", "pre_class_reminder_minutes", "INTEGER DEFAULT 60"),
        ("notification_settings", "ai_persona_memory", "TEXT"),
        ("notification_settings", "extra_gemini_keys", "TEXT"),
        ("notification_settings", "telegram_channel_routes", "TEXT"),
        ("notification_settings", "ios_shortcut_token", "VARCHAR"),
        ("daily_matrix_tasks", "scheduled_time", "VARCHAR"),
        ("daily_matrix_tasks", "alarm_synced_at", "TIMESTAMP"),
        ("daily_matrix_tasks", "reminded_at", "TIMESTAMP"),
        ("players", "user_id", "INTEGER"),
        ("study_session_logs", "user_id", "INTEGER"),
        ("users", "is_admin", "BOOLEAN DEFAULT FALSE"),
        ("cheer_logs", "is_read", "BOOLEAN DEFAULT FALSE"),
        ("reward_items", "user_id", "INTEGER"),
        ("reward_redemptions", "user_id", "INTEGER"),
        ("time_capsules", "user_id", "INTEGER"),
        ("financial_jars", "user_id", "INTEGER"),
        ("jar_transactions", "user_id", "INTEGER"),
        ("tet_earning_plans", "user_id", "INTEGER"),
        ("tet_earning_plans", "plan_name", "VARCHAR DEFAULT 'Kế Hoạch Tài Chính'"),
        ("tet_earning_plans", "shift_enabled", "BOOLEAN DEFAULT FALSE"),
        ("tet_earning_plans", "shift_name", "VARCHAR DEFAULT 'Ca kiếm tiền'"),
        ("tet_earning_plans", "primary_skill_focus", "VARCHAR"),
        ("school_class_schedules", "user_id", "INTEGER"),
        ("school_class_schedules", "school_name", "VARCHAR DEFAULT 'Trường Đại Học'"),
        ("school_class_schedules", "class_format", "VARCHAR"),
        ("school_class_schedules", "start_date", "DATE"),
        ("school_class_schedules", "end_date", "DATE"),
        ("bank_webhook_logs", "user_id", "INTEGER"),
        ("phenikaa_sync_settings", "user_id", "INTEGER"),
    ]

    with db_engine.connect() as conn:
        for tbl, col, col_def in columns_to_add:
            try:
                if is_sqlite:
                    cols = {c["name"] for c in inspector.get_columns(tbl)}
                    if col not in cols:
                        conn.execute(text(f"ALTER TABLE {tbl} ADD COLUMN {col} {col_def}"))
                        conn.commit()
                else:
                    conn.execute(text(f"ALTER TABLE {tbl} ADD COLUMN IF NOT EXISTS {col} {col_def}"))
                    conn.commit()
            except Exception:
                conn.rollback()

        for idx_stmt in [
            "CREATE INDEX IF NOT EXISTS ix_study_session_logs_session_date ON study_session_logs (session_date)",
            "CREATE INDEX IF NOT EXISTS ix_study_session_logs_user_id ON study_session_logs (user_id)",
            "CREATE INDEX IF NOT EXISTS ix_daily_matrix_tasks_user_date ON daily_matrix_tasks (user_id, date)",
            "CREATE INDEX IF NOT EXISTS ix_financial_sub_goals_jar_user ON financial_sub_goals (jar_id, user_id)",
        ]:
            try:
                conn.execute(text(idx_stmt))
                conn.commit()
            except Exception:
                conn.rollback()


def get_db():
    db = SessionLocal()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
