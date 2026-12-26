from sqlalchemy import Column, Integer, String, Float, Date, Boolean, ForeignKey, DateTime, Text, JSON, Index
from sqlalchemy.orm import relationship
from datetime import date, datetime
from app.database import Base
from sqlalchemy.orm import declarative_base
LegacyBase = declarative_base()


class Goal(LegacyBase):
    __tablename__ = "goals"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    type = Column(String, nullable=False)
    target_value = Column(Float, default=0)
    current_value = Column(Float, default=0)
    deadline = Column(Date, nullable=True)
    priority = Column(String, default="trung bình")
    progress_percent = Column(Float, default=0)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class RoadmapItem(LegacyBase):
    __tablename__ = "roadmap_items"
    id = Column(Integer, primary_key=True, index=True)
    goal_type = Column(String, nullable=False)
    title = Column(String, nullable=False)
    description = Column(Text, nullable=True)
    order_index = Column(Integer, default=0)
    deadline = Column(Date, nullable=True)
    is_completed = Column(Boolean, default=False)
    icon = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class Course(LegacyBase):
    __tablename__ = "courses"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    description = Column(Text, nullable=True)
    goal_type = Column(String, nullable=False)
    total_hours = Column(Float, default=0)
    completed_hours = Column(Float, default=0)
    created_at = Column(DateTime, default=datetime.utcnow)


class Task(LegacyBase):
    __tablename__ = "tasks"
    id = Column(Integer, primary_key=True, index=True)
    title = Column(String, nullable=False)
    description = Column(Text, nullable=True)
    goal_type = Column(String, nullable=True)
    date = Column(Date, nullable=True)
    start_time = Column(String, nullable=True)
    end_time = Column(String, nullable=True)
    status = Column(String, default="chưa làm")
    priority = Column(String, default="trung bình")
    exp_reward = Column(Integer, default=10)
    created_at = Column(DateTime, default=datetime.utcnow)


class Sprint(LegacyBase):
    __tablename__ = "sprints"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    start_date = Column(Date, nullable=False)
    end_date = Column(Date, nullable=False)
    goal_type = Column(String, nullable=True)
    status = Column(String, default="đang thực hiện")
    created_at = Column(DateTime, default=datetime.utcnow)
    days = relationship("SprintDay", back_populates="sprint", cascade="all, delete-orphan")


class SprintDay(LegacyBase):
    __tablename__ = "sprint_days"
    id = Column(Integer, primary_key=True, index=True)
    sprint_id = Column(Integer, ForeignKey("sprints.id"), nullable=False)
    date = Column(Date, nullable=False)
    activity = Column(String, nullable=False)
    is_compulsory = Column(Boolean, default=False)
    time_range = Column(String, nullable=True)
    note = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    sprint = relationship("Sprint", back_populates="days")


class DailyLog(LegacyBase):
    __tablename__ = "daily_logs"
    id = Column(Integer, primary_key=True, index=True)
    date = Column(Date, nullable=False, unique=True)
    completion_percent = Column(Float, default=0)
    sleep_hours = Column(Float, nullable=True)
    mood_level = Column(Integer, nullable=True)
    energy_level = Column(Integer, nullable=True)
    note = Column(Text, nullable=True)
    activities = Column(Text, nullable=True)  # JSON array: ["work","sports","gym",...]
    created_at = Column(DateTime, default=datetime.utcnow)


class StudyHour(LegacyBase):
    __tablename__ = "study_hours"
    id = Column(Integer, primary_key=True, index=True)
    date = Column(Date, nullable=False)
    goal_type = Column(String, nullable=False)
    hours = Column(Float, default=0)
    created_at = Column(DateTime, default=datetime.utcnow)


class Player(Base):
    __tablename__ = "players"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, nullable=True, index=True)
    level = Column(Integer, default=1)
    exp = Column(Integer, default=0)
    coins = Column(Integer, default=0)
    streak = Column(Integer, default=0)
    last_streak_date = Column(Date, nullable=True)
    mood_keys = Column(Integer, default=3)  # Hạc Giấy Hy Vọng / Chìa Khóa Cảm Xúc để mở thư khi tụt mood
    created_at = Column(DateTime, default=datetime.utcnow)
    achievements = relationship("Achievement", back_populates="player", cascade="all, delete-orphan")


class Achievement(Base):
    __tablename__ = "achievements"
    id = Column(Integer, primary_key=True, index=True)
    player_id = Column(Integer, ForeignKey("players.id"), nullable=False)
    code = Column(String, nullable=False)
    name = Column(String, nullable=False)
    description = Column(Text, nullable=True)
    icon = Column(String, nullable=True)
    unlocked_at = Column(DateTime, default=datetime.utcnow)
    created_at = Column(DateTime, default=datetime.utcnow)
    player = relationship("Player", back_populates="achievements")


class Level(Base):
    __tablename__ = "levels"
    id = Column(Integer, primary_key=True, index=True)
    level = Column(Integer, unique=True, nullable=False)
    exp_required = Column(Integer, default=0)
    title = Column(String, nullable=False)


class Vocabulary(LegacyBase):
    __tablename__ = "vocabulary"
    id = Column(Integer, primary_key=True, index=True)
    word = Column(String, nullable=False)
    meaning = Column(String, nullable=False)
    example = Column(Text, nullable=True)
    category = Column(String, nullable=True)
    type = Column(String, default="word")
    created_at = Column(DateTime, default=datetime.utcnow)


class IPA(LegacyBase):
    __tablename__ = "ipa"
    id = Column(Integer, primary_key=True, index=True)
    symbol = Column(String, nullable=False, unique=True)
    description = Column(Text, nullable=True)
    example_word = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class BacklogItem(LegacyBase):
    __tablename__ = "backlog_items"
    id = Column(Integer, primary_key=True, index=True)
    title = Column(String, nullable=False)
    description = Column(Text, nullable=True)
    category = Column(String, nullable=True)
    priority = Column(String, default="trung bình")
    status = Column(String, default="trong kho")
    created_at = Column(DateTime, default=datetime.utcnow)


class BrainMemory(LegacyBase):
    __tablename__ = "brain_memory"
    id = Column(Integer, primary_key=True, index=True)
    goal_type = Column(String, nullable=False)
    module = Column(String, nullable=True)
    lesson = Column(String, nullable=True)
    checkpoint = Column(String, nullable=True)
    position_json = Column(Text, nullable=True)
    progress_percent = Column(Float, default=0)
    mastery_level = Column(Float, default=0)
    last_studied = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class V1LearningHistory(LegacyBase):
    __tablename__ = "v1_learning_history"
    id = Column(Integer, primary_key=True, index=True)
    goal_type = Column(String, nullable=False)
    activity_type = Column(String, nullable=True)
    title = Column(String, nullable=True)
    module = Column(String, nullable=True)
    lesson = Column(String, nullable=True)
    duration_minutes = Column(Integer, default=0)
    score = Column(Float, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class CurrentPosition(LegacyBase):
    __tablename__ = "current_positions"
    id = Column(Integer, primary_key=True, index=True)
    goal_type = Column(String, nullable=False, unique=True)
    current_module = Column(String, nullable=True)
    current_lesson = Column(String, nullable=True)
    current_chapter = Column(String, nullable=True)
    current_test = Column(String, nullable=True)
    current_section = Column(String, nullable=True)
    progress_percent = Column(Float, default=0)
    difficulty_level = Column(Integer, default=1)
    mastery_score = Column(Float, default=0)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class RoadmapLesson(LegacyBase):
    __tablename__ = "roadmap_lessons"
    id = Column(Integer, primary_key=True, index=True)
    goal_type = Column(String, nullable=False)
    module_name = Column(String, nullable=True)
    lesson_name = Column(String, nullable=True)
    order_index = Column(Integer, default=0)
    description = Column(Text, nullable=True)
    difficulty = Column(Integer, default=1)
    energy_cost = Column(Integer, default=10)
    exp_reward = Column(Integer, default=10)
    estimated_minutes = Column(Integer, default=30)
    prerequisites = Column(Text, nullable=True)
    is_completed = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)


class AIConversation(LegacyBase):
    __tablename__ = "ai_conversations"
    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(String, nullable=False, index=True)
    role = Column(String, nullable=False)
    message = Column(Text, nullable=False)
    context_json = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class Prediction(LegacyBase):
    __tablename__ = "predictions"
    id = Column(Integer, primary_key=True, index=True)
    goal_type = Column(String, nullable=False, unique=True)
    current_pace_hours_per_day = Column(Float, default=0)
    predicted_completion_date = Column(Date, nullable=True)
    confidence_score = Column(String, default="medium")
    recommendation = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class WeeklyReport(LegacyBase):
    __tablename__ = "weekly_reports"
    id = Column(Integer, primary_key=True, index=True)
    week_start = Column(Date, nullable=False)
    week_end = Column(Date, nullable=False)
    total_hours = Column(Float, default=0)
    top_subject = Column(String, nullable=True)
    neglected_subjects = Column(Text, nullable=True)
    progress_summary = Column(Text, nullable=True)
    strengths = Column(Text, nullable=True)
    weaknesses = Column(Text, nullable=True)
    plan_next_week = Column(Text, nullable=True)
    life_score = Column(Float, default=0)
    created_at = Column(DateTime, default=datetime.utcnow)


class UserStatistic(LegacyBase):
    __tablename__ = "user_statistics"
    id = Column(Integer, primary_key=True, index=True)
    date = Column(Date, nullable=False, unique=True)
    total_hours = Column(Float, default=0)
    tasks_completed = Column(Integer, default=0)
    exp_earned = Column(Integer, default=0)
    life_score = Column(Float, default=0)
    streak = Column(Integer, default=0)
    created_at = Column(DateTime, default=datetime.utcnow)


class SmartNotification(LegacyBase):
    __tablename__ = "smart_notifications"
    id = Column(Integer, primary_key=True, index=True)
    title = Column(String, nullable=False)
    message = Column(Text, nullable=True)
    notification_type = Column(String, nullable=True)
    is_read = Column(Boolean, default=False)
    scheduled_at = Column(DateTime, nullable=True)
    read_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class LifeScoreHistory(LegacyBase):
    __tablename__ = "life_score_history"
    id = Column(Integer, primary_key=True, index=True)
    date = Column(Date, nullable=False)
    score = Column(Float, default=0)
    ielts_score = Column(Float, default=0)
    gpa_score = Column(Float, default=0)
    devops_score = Column(Float, default=0)
    streak_bonus = Column(Float, default=0)
    achievement_bonus = Column(Float, default=0)
    level_bonus = Column(Float, default=0)
    created_at = Column(DateTime, default=datetime.utcnow)


class PlanSetupSession(LegacyBase):
    __tablename__ = "plan_setup_sessions"
    id = Column(Integer, primary_key=True, index=True)
    chat_session_id = Column(String, default="default", index=True)
    step = Column(String, default="subject")
    data = Column(JSON, default={})
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class StudyGoal(Base):
    __tablename__ = "study_goals"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, nullable=True, index=True)
    title = Column(String, nullable=False)
    celestial_name = Column(String, nullable=True)  # Tên chiêm tinh: Polaris, Sirius, Vega...
    goal_type = Column(String, default="hours")      # 'hours' (theo giờ) hoặc 'deadline' (theo ngày thi)
    target_hours = Column(Float, default=100.0)
    current_hours = Column(Float, default=0.0)
    target_date = Column(Date, nullable=True)        # Ngày thi hoặc hạn chót hoàn thành
    parent_id = Column(Integer, ForeignKey("study_goals.id"), nullable=True) # Mục tiêu cha nếu là mục tiêu con
    planet_type = Column(String, default="earth")    # earth, mars, jupiter, venus, moon, saturn
    planet_data = Column(Text, nullable=True)        # JSON lưu các công trình đã xây dựng trên hành tinh
    color = Column(String, default="#E24A4A")
    category = Column(String, default="Học tập")
    is_completed = Column(Boolean, default=False)
    completed_at = Column(DateTime, nullable=True)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    sessions = relationship("StudySessionLog", back_populates="goal", cascade="all, delete-orphan")


class StudySessionLog(Base):
    __tablename__ = "study_session_logs"
    __table_args__ = (
        Index("idx_study_session_user_date", "user_id", "session_date"),
    )
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, nullable=True, index=True)
    goal_id = Column(Integer, ForeignKey("study_goals.id"), nullable=True)
    duration_minutes = Column(Integer, default=25)
    duration_hours = Column(Float, default=0.42)
    session_date = Column(Date, nullable=False, default=date.today, index=True)
    topic_note = Column(Text, nullable=True)
    source = Column(String, default="pomodoro")  # 'pomodoro' or 'manual'
    created_at = Column(DateTime, default=datetime.utcnow)

    goal = relationship("StudyGoal", back_populates="sessions")


class RewardItem(Base):
    __tablename__ = "reward_items"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, nullable=True, index=True)
    title = Column(String, nullable=False)
    pearl_cost = Column(Float, default=1.0)
    icon = Column(String, default="🎁")
    category = Column(String, default="giải trí")
    description = Column(Text, nullable=True)
    is_custom = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)


class RewardRedemption(Base):
    __tablename__ = "reward_redemptions"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, nullable=True, index=True)
    reward_id = Column(Integer, ForeignKey("reward_items.id"), nullable=True)
    reward_title = Column(String, nullable=False)
    reward_icon = Column(String, default="🎁")
    pearls_spent = Column(Float, default=1.0)
    note = Column(Text, nullable=True)
    redeemed_at = Column(DateTime, default=datetime.utcnow)


class TimeCapsule(Base):
    __tablename__ = "time_capsules"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, nullable=True, index=True)
    goal_id = Column(Integer, ForeignKey("study_goals.id"), nullable=True)
    milestone_hours = Column(Float, nullable=False, default=0.0)
    title = Column(String, default="Thư gửi tương lai")
    message_content = Column(Text, nullable=False)
    unlock_date = Column(DateTime, nullable=True)
    unlock_days = Column(Integer, nullable=True)
    unlock_type = Column(String, default="hours")  # 'hours', 'days', 'both'
    mood_tag = Column(String, nullable=True)  # 'khi_met_moi', 'tiep_lua', 'ly_do_bat_dau', 'chuc_mung', 'tam_su'
    is_unlocked = Column(Boolean, default=False)
    unlocked_at = Column(DateTime, nullable=True)
    unlocked_by_key = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)


class ConstellationAchievement(Base):
    __tablename__ = "constellation_achievements"
    id = Column(Integer, primary_key=True, index=True)
    code = Column(String, unique=True, index=True)  # triangulum, sagittarius, aquila, scutum, corona, draco
    title = Column(String, nullable=False)
    archetype = Column(String, nullable=False)      # Tam Giác, Mũi Tên, Đại Bàng, Khiên Thép, Vương Miện, Rồng Thần
    icon = Column(String, default="✨")
    required_completed_goals = Column(Integer, default=1) # Số mục tiêu hoàn thành cần đạt
    shape_pattern = Column(String, default="triangle")   # triangle, arrow, eagle, shield, crown, dragon
    ai_interpretation = Column(Text, nullable=False)     # Lời giải thích triết lý từ AI
    narration_script = Column(Text, nullable=False)      # Bản đọc giọng nói cho Web Speech API
    associated_goal_titles = Column(Text, nullable=True) # Danh sách các mục tiêu đã tạo nên chòm sao
    is_unlocked = Column(Boolean, default=False)
    unlocked_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class UserConstellationUnlock(Base):
    """Theo dõi chòm sao đã khai mở cho TỪNG người dùng (user_id NULL = khách).
    Bảng toàn cục ConstellationAchievement chỉ lưu định nghĩa chòm sao; trạng thái unlock
    phải tách theo user để tránh việc 'khai mở' bị chia sẻ giữa các người dùng."""
    __tablename__ = "user_constellation_unlocks"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, nullable=True, index=True)  # NULL = khách (guest)
    constellation_id = Column(Integer, ForeignKey("constellation_achievements.id"), nullable=False, index=True)
    unlocked_at = Column(DateTime, default=datetime.utcnow)


class DailyMatrixTask(Base):
    __tablename__ = "daily_matrix_tasks"
    __table_args__ = (
        Index("idx_matrix_user_date", "user_id", "date"),
    )
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, nullable=True, index=True)
    title = Column(String, nullable=False)
    description = Column(Text, nullable=True)
    date = Column(Date, nullable=False, default=date.today, index=True)
    scheduled_time = Column(String, nullable=True)  # Giờ hẹn cụ thể dạng "HH:MM" (VD: "07:30", "20:15")
    alarm_synced_at = Column(DateTime, nullable=True)  # Đã đồng bộ sang Báo thức iPhone (Apple Shortcuts)
    reminded_at = Column(DateTime, nullable=True)  # Đã nhắc đúng giờ qua Telegram
    quadrant = Column(Integer, nullable=False, default=2)  # 1: Q1 (Làm ngay), 2: Q2 (Lên lịch), 3: Q3 (Ủy quyền/nhanh), 4: Q4 (Hạn chế/bỏ)
    goal_id = Column(Integer, ForeignKey("study_goals.id"), nullable=True)
    is_completed = Column(Boolean, default=False)
    completed_at = Column(DateTime, nullable=True)
    reflection_note = Column(Text, nullable=True)  # Ghi chú tự đánh giá cá nhân hóa (lý do chưa xong, hoặc hoàn thành nhưng thiếu giờ...)
    order_index = Column(Integer, default=0)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    goal = relationship("StudyGoal")


class NotificationSetting(Base):
    __tablename__ = "notification_settings"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, nullable=True, index=True)
    web_notifications_enabled = Column(Boolean, default=True)
    pomodoro_end_enabled = Column(Boolean, default=True)
    break_end_enabled = Column(Boolean, default=True)
    inactivity_reminder_minutes = Column(Integer, default=60)
    morning_reminder_time = Column(String, default="08:00")
    evening_reminder_time = Column(String, default="21:30")
    telegram_bot_token = Column(String, nullable=True)
    telegram_chat_id = Column(String, nullable=True)
    telegram_enabled = Column(Boolean, default=False)
    telegram_interval_hours = Column(Integer, default=0)  # 0: chỉ sáng & tối; 1, 2, 3, 4: nhắc định kỳ mỗi N giờ
    telegram_task_reminder_enabled = Column(Boolean, default=True)  # Liệt kê chi tiết việc hoàn thành / chưa xong
    telegram_deadline_reminder_enabled = Column(Boolean, default=True)  # Nhắc nhở quên deadline lúc 15:00 & đính kèm hạn chót
    last_interval_sent_at = Column(DateTime, nullable=True)  # Thời điểm gửi tin nhắc định kỳ gần nhất
    app_public_url = Column(String, nullable=True)
    # Lưu ngày đã gửi gần nhất để không gửi trùng khi Render restart / cold start
    last_morning_sent_date = Column(String, nullable=True)
    last_evening_sent_date = Column(String, nullable=True)
    last_deadline_nudge_date = Column(String, nullable=True)
    # Thông báo Lịch Học Phenikaa theo ngày & trước giờ học 1 tiếng
    telegram_school_daily_enabled = Column(Boolean, default=True)
    school_daily_reminder_time = Column(String, default="06:15")
    last_school_daily_sent_date = Column(String, nullable=True)
    telegram_pre_class_enabled = Column(Boolean, default=True)
    pre_class_reminder_minutes = Column(Integer, default=60)
    ai_persona_memory = Column(Text, nullable=True)  # Ghi nhớ cá nhân hóa riêng của từng user từ các cuộc tâm sự
    extra_gemini_keys = Column(Text, nullable=True)  # Các Gemini API Key phụ xoay vòng hạn mức (lưu trên DB Cloud)
    telegram_channel_routes = Column(Text, nullable=True)  # JSON định tuyến Telegram Topics/Nhóm: {"lich": {"chat_id": ..., "thread_id": ...}, ...}
    ios_shortcut_token = Column(String, nullable=True)  # Mã bảo mật riêng cho Apple Shortcuts kéo báo thức iPhone
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class AIBreakdownLog(Base):
    __tablename__ = "ai_breakdown_logs"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, nullable=True, index=True)
    batch_id = Column(String, unique=True, index=True, nullable=False)
    title = Column(String, nullable=False)
    target_date = Column(Date, nullable=True)
    explanation = Column(Text, nullable=True)
    created_task_ids = Column(Text, nullable=False, default="[]")
    created_goal_id = Column(Integer, ForeignKey("study_goals.id"), nullable=True)
    task_count = Column(Integer, default=0)
    is_reverted = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    reverted_at = Column(DateTime, nullable=True)


class FinancialJar(Base):
    """Hũ tài chính cá nhân (Hũ Tết, Hũ Sinh Hoạt, Hũ Kỹ Năng, Hũ Dự Phòng...)."""
    __tablename__ = "financial_jars"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, nullable=True, index=True)
    name = Column(String, nullable=False)
    jar_type = Column(String, default="CUSTOM")  # "TET", "LIVING", "SKILL", "EMERGENCY", "CUSTOM"
    target_amount = Column(Float, default=0.0)
    current_balance = Column(Float, default=0.0)
    icon = Column(String, default="🏺")
    color = Column(String, default="#3B82F6")
    note = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    transactions = relationship("JarTransaction", back_populates="jar", cascade="all, delete-orphan")
    sub_goals = relationship(
        "FinancialSubGoal",
        back_populates="jar",
        cascade="all, delete-orphan",
        order_by="FinancialSubGoal.order_index, FinancialSubGoal.id",
    )


class FinancialSubGoal(Base):
    """Mục tiêu nhỏ (mục tiêu con) nằm trong một Hũ tài chính lớn."""
    __tablename__ = "financial_sub_goals"
    id = Column(Integer, primary_key=True, index=True)
    jar_id = Column(Integer, ForeignKey("financial_jars.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(Integer, nullable=True, index=True)
    title = Column(String, nullable=False)
    target_amount = Column(Float, nullable=False, default=0.0)
    saved_amount = Column(Float, nullable=False, default=0.0)
    icon = Column(String, default="🎯")
    note = Column(Text, nullable=True)
    is_completed = Column(Boolean, default=False)
    completed_at = Column(DateTime, nullable=True)
    order_index = Column(Integer, default=0)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    jar = relationship("FinancialJar", back_populates="sub_goals")


class JarTransaction(Base):
    """Lịch sử giao dịch, biến động tiền vào / ra của từng hũ."""
    __tablename__ = "jar_transactions"
    __table_args__ = (
        Index("idx_jar_tx_user_time", "user_id", "transaction_time"),
    )
    id = Column(Integer, primary_key=True, index=True)
    jar_id = Column(Integer, ForeignKey("financial_jars.id"), nullable=True, index=True)
    user_id = Column(Integer, nullable=True, index=True)
    amount = Column(Float, nullable=False)  # Dương: Nạp tiền; Âm: Tiêu/Chi tiền
    transaction_type = Column(String, default="EXPENSE")  # "INCOME_GIG", "EXPENSE", "TRANSFER", "INITIAL"
    category = Column(String, default="khac")  # "an_uong", "xang_xe", "mua_sam", "hoc_tap", "khac"
    description = Column(String, nullable=True)
    bank_ref = Column(String, nullable=True)
    transaction_time = Column(DateTime, default=datetime.utcnow)
    created_at = Column(DateTime, default=datetime.utcnow)

    jar = relationship("FinancialJar", back_populates="transactions")


class TetEarningPlan(Base):
    """Kế hoạch kiếm tiền & mục tiêu tài chính cá nhân (có thể bật/tắt ca làm việc)."""
    __tablename__ = "tet_earning_plans"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, nullable=True, index=True)
    plan_name = Column(String, default="Kế Hoạch Đón Tết")  # Tên kế hoạch (VD: Kế Hoạch Đón Tết, Quỹ Mua Laptop...)
    tet_target_amount = Column(Float, default=15000000.0)  # Mục tiêu tích lũy (VD: 15.000.000 đ)
    tet_date = Column(Date, nullable=True)  # Ngày hạn chót mục tiêu (VD: Mùng 1 Tết Đinh Mùi 2027-02-06)
    shift_enabled = Column(Boolean, default=False)  # Bật/Tắt ca làm việc (người không đi làm thêm sẽ tắt)
    shift_name = Column(String, default="Ca chạy xe")  # Tên ca (Ca chạy xe, Ca part-time, Ca gia sư...)
    daily_shift_start = Column(String, default="10:00")  # Bắt đầu ca
    daily_shift_end = Column(String, default="14:00")    # Kết thúc ca
    home_arrival_time = Column(String, default="15:00")  # Giờ về nhà nghỉ ngơi và ăn uống
    primary_skill_focus = Column(String, nullable=True)  # Kỹ năng trọng tâm (VD: Fullstack, Tiếng Anh...)
    default_tet_split_percent = Column(Float, default=60.0)     # Mặc định nạp 60% vào Hũ Mục Tiêu
    default_living_split_percent = Column(Float, default=40.0)  # Mặc định nạp 40% vào Hũ Sinh Hoạt
    is_active = Column(Boolean, default=True)
    note = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class GigShiftPlan(Base):
    """Lịch ca chạy theo ngày gắn với mục tiêu chi tiêu sự kiện hoặc góp quỹ tích lũy."""
    __tablename__ = "gig_shift_plans"
    __table_args__ = (
        Index("idx_gig_shift_user_date", "user_id", "shift_date"),
    )
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, nullable=True, index=True)
    shift_date = Column(Date, nullable=False, index=True)
    title = Column(String, nullable=False)
    icon = Column(String, default="🛵")
    start_time = Column(String, default="10:00")
    end_time = Column(String, default="14:00")
    target_amount = Column(Float, default=0.0)
    earned_amount = Column(Float, default=0.0)
    purpose_type = Column(String, default="EXPENSE_EVENT")  # "EXPENSE_EVENT" | "SAVINGS_GOAL"
    linked_jar_id = Column(Integer, ForeignKey("financial_jars.id", ondelete="SET NULL"), nullable=True)
    linked_sub_goal_id = Column(Integer, ForeignKey("financial_sub_goals.id", ondelete="SET NULL"), nullable=True)
    status = Column(String, default="planned")  # "planned" | "completed" | "spent" | "skipped"
    is_expense_settled = Column(Boolean, default=False)
    note = Column(Text, nullable=True)
    completed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class SchoolClassSchedule(Base):
    """Lịch học trường theo thời khóa biểu cá nhân của từng sinh viên."""
    __tablename__ = "school_class_schedules"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, nullable=True, index=True)
    school_name = Column(String, nullable=True, default="Trường Đại Học")  # Tên trường của sinh viên
    course_code = Column(String, nullable=True)
    course_name = Column(String, nullable=False)
    day_of_week = Column(Integer, nullable=False)  # 2..7 (Thứ 2 đến Thứ 7), 8 (Chủ nhật)
    start_period = Column(Integer, nullable=True)
    end_period = Column(Integer, nullable=True)
    start_time = Column(String, default="07:00")
    end_time = Column(String, default="09:15")
    room = Column(String, nullable=True)
    lecturer = Column(String, nullable=True)
    semester = Column(String, nullable=True)
    class_format = Column(String, nullable=True)  # "Lý thuyết", "Thực hành", "E-learning"
    start_date = Column(Date, nullable=True)      # Ngày bắt đầu học phần
    end_date = Column(Date, nullable=True)        # Ngày kết thúc học phần
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class SchoolClassAttendance(Base):
    """Theo dõi điểm danh từng buổi học & trạng thái nhắc trước giờ học."""
    __tablename__ = "school_class_attendances"
    __table_args__ = (
        Index("idx_school_attendance_user_date", "user_id", "class_date"),
        Index("idx_school_attendance_sched_date", "user_id", "schedule_id", "class_date"),
    )
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, nullable=True, index=True)
    schedule_id = Column(Integer, ForeignKey("school_class_schedules.id", ondelete="CASCADE"), nullable=False, index=True)
    class_date = Column(Date, nullable=False, index=True)
    status = Column(String, default="pending")  # "pending" | "attended" | "absent" | "cancelled"
    checked_in_at = Column(DateTime, nullable=True)
    override_room = Column(String, nullable=True)
    override_time = Column(String, nullable=True)
    note = Column(Text, nullable=True)
    reminded_pre_class_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class BankWebhookLog(Base):
    """Lưu vết biến động số dư từ SePay / Casso webhook."""
    __tablename__ = "bank_webhook_logs"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, nullable=True, index=True)
    gateway = Column(String, default="sepay")
    transaction_id = Column(String, nullable=True)
    amount = Column(Float, default=0.0)
    transfer_type = Column(String, default="out")  # "in" hoặc "out"
    content = Column(Text, nullable=True)
    raw_payload = Column(Text, nullable=True)
    is_processed = Column(Boolean, default=False)
    telegram_message_sent = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)


class PhenikaaSyncSetting(Base):
    """Cấu hình và trạng thái tự động đồng bộ thời khóa biểu Phenikaa định kỳ 2 tuần/lần."""
    __tablename__ = "phenikaa_sync_settings"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, nullable=True, index=True)
    student_id = Column(String, nullable=True, default=None)
    auto_sync_enabled = Column(Boolean, default=False)
    sync_interval_days = Column(Integer, default=14)  # 14 ngày (2 tuần)
    last_synced_at = Column(DateTime, default=datetime.utcnow)
    next_sync_date = Column(Date, nullable=True)
    session_data = Column(Text, nullable=True)
    last_sync_status = Column(String, default="PENDING")  # SUCCESS, PENDING, NEEDS_REAUTH
    last_changes_summary = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class TelegramChatMessage(Base):
    """Lưu lịch sử trò chuyện AI trên Telegram, hành động gợi ý/hoàn tác và chống trùng update_id."""
    __tablename__ = "telegram_chat_messages"
    __table_args__ = (
        Index("idx_tg_chat_user_created", "user_id", "created_at"),
        Index("idx_tg_chat_cid_id", "chat_id", "id"),
    )
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, nullable=True, index=True)
    chat_id = Column(String, nullable=False, index=True)
    telegram_update_id = Column(Integer, nullable=True, unique=True, index=True)
    role = Column(String, nullable=False)  # "user" | "assistant"
    content = Column(Text, nullable=False)
    action_meta = Column(Text, nullable=True)  # JSON lưu trạng thái action (EXECUTE / SUGGEST / UNDONE)
    created_at = Column(DateTime, default=datetime.utcnow)


class TelegramPomodoroTimer(Base):
    """Phiên bấm giờ Pomodoro / Học tự do chạy trực tiếp ngay trong khung chat Telegram."""
    __tablename__ = "telegram_pomodoro_timers"
    __table_args__ = (
        Index("idx_tg_pomo_status_ends", "status", "ends_at"),
    )
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, nullable=True, index=True)
    chat_id = Column(String, nullable=False, index=True)
    topic = Column(String, nullable=False)
    goal_id = Column(Integer, ForeignKey("study_goals.id", ondelete="SET NULL"), nullable=True)
    duration_minutes = Column(Integer, nullable=False, default=25)
    started_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    ends_at = Column(DateTime, nullable=False, index=True)
    status = Column(String, nullable=False, default="running")  # "running" | "completed" | "cancelled"
    telegram_message_id = Column(Integer, nullable=True)
    session_log_id = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class MonthlyFixedBill(Base):
    """Khoản chi phí cố định bắt buộc hằng tháng (VD: 135k AI hạn 1/1, 120k 4G hạn 15...)."""
    __tablename__ = "monthly_fixed_bills"
    __table_args__ = (
        Index("idx_fixed_bills_user_active", "user_id", "is_active"),
    )
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, nullable=True, index=True)
    title = Column(String, nullable=False)
    icon = Column(String, default="📌")
    monthly_amount = Column(Float, nullable=False, default=0.0)
    due_day = Column(Integer, nullable=True, default=1)  # Ngày đến hạn hằng tháng (1..31)
    reserved_amount = Column(Float, default=0.0)         # Tiền đã cất giữ riêng từ Ví để chờ đóng
    reserved_month = Column(String, nullable=True)       # Kỳ "YYYY-MM" đang được giữ tiền
    last_paid_month = Column(String, nullable=True)      # Kỳ "YYYY-MM" gần nhất đã thanh toán xong
    auto_remind = Column(Boolean, default=True)
    is_active = Column(Boolean, default=True)
    note = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class StudyReviewCard(Base):
    """Thẻ Học Lặp Lại Ngắt Quãng (Spaced Repetition SM-2 + Active Recall) đa môn học."""
    __tablename__ = "study_review_cards"
    __table_args__ = (
        Index("idx_srs_user_due", "user_id", "next_review_date"),
        Index("idx_srs_user_subject", "user_id", "subject"),
    )
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, nullable=True, index=True)
    subject = Column(String, nullable=False, default="Tổng hợp")
    card_type = Column(String, nullable=False, default="concept")  # "concept" | "vocab"
    front = Column(Text, nullable=False)
    back = Column(Text, nullable=False)
    hint = Column(Text, nullable=True)
    repetitions = Column(Integer, nullable=False, default=0)
    interval_days = Column(Integer, nullable=False, default=1)
    ease_factor = Column(Float, nullable=False, default=2.5)
    next_review_date = Column(Date, nullable=False, default=date.today, index=True)
    last_reviewed_at = Column(DateTime, nullable=True)
    total_reviews = Column(Integer, nullable=False, default=0)
    lapses = Column(Integer, nullable=False, default=0)
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)









