from pydantic import BaseModel, Field, confloat, field_validator
from typing import Optional, List, Dict, Any, Union
import datetime


class GoalCreate(BaseModel):
    name: str
    type: str
    target_value: confloat(allow_inf_nan=False, ge=0.0, le=1000000.0) = 0.0
    current_value: confloat(allow_inf_nan=False, ge=0.0, le=1000000.0) = 0.0
    deadline: Optional[datetime.date] = None
    priority: str = "trung bình"

class GoalUpdate(BaseModel):
    name: Optional[str] = None
    target_value: Optional[confloat(allow_inf_nan=False, ge=0.0, le=1000000.0)] = None
    current_value: Optional[confloat(allow_inf_nan=False, ge=0.0, le=1000000.0)] = None
    deadline: Optional[datetime.date] = None
    priority: Optional[str] = None
    progress_percent: Optional[confloat(allow_inf_nan=False, ge=0.0, le=100.0)] = None

class GoalResponse(BaseModel):
    id: int
    name: str
    type: str
    target_value: float
    current_value: float
    deadline: Optional[datetime.date] = None
    priority: str
    progress_percent: float
    created_at: datetime.datetime
    updated_at: datetime.datetime
    class Config:
        from_attributes = True




class RoadmapItemCreate(BaseModel):
    goal_type: str
    title: str
    description: Optional[str] = None
    order_index: int = 0
    deadline: Optional[datetime.date] = None
    icon: Optional[str] = None

class RoadmapItemUpdate(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    order_index: Optional[int] = None
    deadline: Optional[datetime.date] = None
    is_completed: Optional[bool] = None
    icon: Optional[str] = None

class RoadmapItemResponse(BaseModel):
    id: int
    goal_type: str
    title: str
    description: Optional[str] = None
    order_index: int
    deadline: Optional[datetime.date] = None
    is_completed: bool
    icon: Optional[str] = None
    created_at: datetime.datetime
    class Config:
        from_attributes = True




class CourseCreate(BaseModel):
    name: str
    description: Optional[str] = None
    goal_type: str
    total_hours: float = 0

class CourseUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    total_hours: Optional[float] = None
    completed_hours: Optional[float] = None

class CourseResponse(BaseModel):
    id: int
    name: str
    description: Optional[str] = None
    goal_type: str
    total_hours: float
    completed_hours: float
    created_at: datetime.datetime
    class Config:
        from_attributes = True




class TaskCreate(BaseModel):
    title: str
    description: Optional[str] = None
    goal_type: Optional[str] = None
    date: Optional[datetime.date] = None
    start_time: Optional[str] = None
    end_time: Optional[str] = None
    priority: str = "trung bình"
    exp_reward: int = 10

class TaskUpdate(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    goal_type: Optional[str] = None
    date: Optional[datetime.date] = None
    start_time: Optional[str] = None
    end_time: Optional[str] = None
    status: Optional[str] = None
    priority: Optional[str] = None
    exp_reward: Optional[int] = None

class TaskResponse(BaseModel):
    id: int
    title: str
    description: Optional[str] = None
    goal_type: Optional[str] = None
    date: Optional[datetime.date] = None
    start_time: Optional[str] = None
    end_time: Optional[str] = None
    status: str
    priority: str
    exp_reward: int
    created_at: datetime.datetime
    class Config:
        from_attributes = True




class SprintCreate(BaseModel):
    name: str
    start_date: datetime.date
    end_date: datetime.date
    goal_type: Optional[str] = None
    status: str = "đang thực hiện"

class SprintUpdate(BaseModel):
    name: Optional[str] = None
    start_date: Optional[datetime.date] = None
    end_date: Optional[datetime.date] = None
    goal_type: Optional[str] = None
    status: Optional[str] = None

class SprintResponse(BaseModel):
    id: int
    name: str
    start_date: datetime.date
    end_date: datetime.date
    goal_type: Optional[str] = None
    status: str
    created_at: datetime.datetime
    days: list = []
    class Config:
        from_attributes = True




class SprintDayCreate(BaseModel):
    sprint_id: int
    date: datetime.date
    activity: str
    is_compulsory: bool = False
    time_range: Optional[str] = None
    note: Optional[str] = None

class SprintDayUpdate(BaseModel):
    activity: Optional[str] = None
    is_compulsory: Optional[bool] = None
    time_range: Optional[str] = None
    note: Optional[str] = None

class SprintDayResponse(BaseModel):
    id: int
    sprint_id: int
    date: datetime.date
    activity: str
    is_compulsory: bool
    time_range: Optional[str] = None
    note: Optional[str] = None
    created_at: datetime.datetime
    class Config:
        from_attributes = True




class DailyLogCreate(BaseModel):
    date: datetime.date
    completion_percent: float = 0
    sleep_hours: Optional[float] = None
    mood_level: Optional[int] = None
    energy_level: Optional[int] = None
    note: Optional[str] = None
    activities: Optional[str] = None

class DailyLogUpdate(BaseModel):
    completion_percent: Optional[float] = None
    sleep_hours: Optional[float] = None
    mood_level: Optional[int] = None
    energy_level: Optional[int] = None
    note: Optional[str] = None
    activities: Optional[str] = None

class DailyLogResponse(BaseModel):
    id: int
    date: datetime.date
    completion_percent: float
    sleep_hours: Optional[float] = None
    mood_level: Optional[int] = None
    energy_level: Optional[int] = None
    note: Optional[str] = None
    activities: Optional[str] = None
    created_at: datetime.datetime
    class Config:
        from_attributes = True




class StudyHourCreate(BaseModel):
    date: datetime.date
    goal_type: str
    hours: float = 0

class StudyHourUpdate(BaseModel):
    hours: Optional[float] = None

class StudyHourResponse(BaseModel):
    id: int
    date: datetime.date
    goal_type: str
    hours: float
    created_at: datetime.datetime
    class Config:
        from_attributes = True




class PlayerResponse(BaseModel):
    id: int
    level: int
    exp: int
    coins: int
    streak: int
    last_streak_date: Optional[datetime.date] = None
    created_at: datetime.datetime
    class Config:
        from_attributes = True




class AchievementResponse(BaseModel):
    id: int
    player_id: int
    code: str
    name: str
    description: Optional[str] = None
    icon: Optional[str] = None
    unlocked_at: datetime.datetime
    class Config:
        from_attributes = True




class LevelResponse(BaseModel):
    id: int
    level: int
    exp_required: int
    title: str
    class Config:
        from_attributes = True




class VocabularyCreate(BaseModel):
    word: str
    meaning: str
    example: Optional[str] = None
    category: Optional[str] = None
    type: Optional[str] = "word"

class VocabularyUpdate(BaseModel):
    word: Optional[str] = None
    meaning: Optional[str] = None
    example: Optional[str] = None
    category: Optional[str] = None
    type: Optional[str] = None

class VocabularyResponse(BaseModel):
    id: int
    word: str
    meaning: str
    example: Optional[str] = None
    category: Optional[str] = None
    type: Optional[str] = "word"
    created_at: datetime.datetime
    class Config:
        from_attributes = True



class VocabularyBulkItem(BaseModel):
    word: str
    meaning: str
    example: Optional[str] = None
    category: Optional[str] = None
    type: Optional[str] = "word"

class VocabularyBulkCreate(BaseModel):
    items: List[VocabularyBulkItem]

class VocabularyImportResult(BaseModel):
    total: int
    imported: int
    errors: List[str]


class IPACreate(BaseModel):
    symbol: str
    description: Optional[str] = None
    example_word: Optional[str] = None

class IPAUpdate(BaseModel):
    description: Optional[str] = None
    example_word: Optional[str] = None

class IPAResponse(BaseModel):
    id: int
    symbol: str
    description: Optional[str] = None
    example_word: Optional[str] = None
    created_at: datetime.datetime
    class Config:
        from_attributes = True




class BacklogItemCreate(BaseModel):
    title: str
    description: Optional[str] = None
    category: Optional[str] = None
    priority: str = "trung bình"

class BacklogItemUpdate(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    category: Optional[str] = None
    priority: Optional[str] = None
    status: Optional[str] = None

class BacklogItemResponse(BaseModel):
    id: int
    title: str
    description: Optional[str] = None
    category: Optional[str] = None
    priority: str
    status: str
    created_at: datetime.datetime
    class Config:
        from_attributes = True




class BrainMemoryCreate(BaseModel):
    goal_type: str
    module: Optional[str] = None
    lesson: Optional[str] = None
    checkpoint: Optional[str] = None
    position_json: Optional[str] = None
    progress_percent: float = 0
    mastery_level: float = 0

class BrainMemoryResponse(BaseModel):
    id: int
    goal_type: str
    module: Optional[str] = None
    lesson: Optional[str] = None
    checkpoint: Optional[str] = None
    position_json: Optional[str] = None
    progress_percent: float
    mastery_level: float
    last_studied: Optional[datetime.datetime] = None
    created_at: datetime.datetime
    updated_at: datetime.datetime
    class Config:
        from_attributes = True




class LearningHistoryCreate(BaseModel):
    goal_type: str
    activity_type: str = "học"
    title: str = ""
    module: Optional[str] = None
    lesson: Optional[str] = None
    duration_minutes: int = 0
    score: Optional[float] = None

class LearningHistoryResponse(BaseModel):
    id: int
    goal_type: str
    activity_type: Optional[str] = None
    title: Optional[str] = None
    module: Optional[str] = None
    lesson: Optional[str] = None
    duration_minutes: int
    score: Optional[float] = None
    created_at: datetime.datetime
    class Config:
        from_attributes = True




class CurrentPositionCreate(BaseModel):
    goal_type: str
    current_module: Optional[str] = None
    current_lesson: Optional[str] = None
    current_chapter: Optional[str] = None
    current_test: Optional[str] = None
    current_section: Optional[str] = None
    difficulty_level: int = 1

class CurrentPositionUpdate(BaseModel):
    current_module: Optional[str] = None
    current_lesson: Optional[str] = None
    current_chapter: Optional[str] = None
    current_test: Optional[str] = None
    current_section: Optional[str] = None
    progress_percent: Optional[float] = None
    difficulty_level: Optional[int] = None
    mastery_score: Optional[float] = None

class CurrentPositionResponse(BaseModel):
    id: int
    goal_type: str
    current_module: Optional[str] = None
    current_lesson: Optional[str] = None
    current_chapter: Optional[str] = None
    current_test: Optional[str] = None
    current_section: Optional[str] = None
    progress_percent: float
    difficulty_level: int
    mastery_score: float
    created_at: datetime.datetime
    updated_at: datetime.datetime
    class Config:
        from_attributes = True




class RoadmapLessonCreate(BaseModel):
    goal_type: str
    module_name: Optional[str] = None
    lesson_name: Optional[str] = None
    order_index: int = 0
    description: Optional[str] = None
    difficulty: int = 1
    energy_cost: int = 10
    exp_reward: int = 10
    estimated_minutes: int = 30
    prerequisites: Optional[str] = None

class RoadmapLessonUpdate(BaseModel):
    module_name: Optional[str] = None
    lesson_name: Optional[str] = None
    order_index: Optional[int] = None
    description: Optional[str] = None
    difficulty: Optional[int] = None
    energy_cost: Optional[int] = None
    exp_reward: Optional[int] = None
    estimated_minutes: Optional[int] = None
    prerequisites: Optional[str] = None
    is_completed: Optional[bool] = None

class RoadmapLessonResponse(BaseModel):
    id: int
    goal_type: str
    module_name: Optional[str] = None
    lesson_name: Optional[str] = None
    order_index: int
    description: Optional[str] = None
    difficulty: int
    energy_cost: int
    exp_reward: int
    estimated_minutes: int
    prerequisites: Optional[str] = None
    is_completed: bool
    created_at: datetime.datetime
    class Config:
        from_attributes = True




class AIConversationCreate(BaseModel):
    role: str = "user"
    message: str
    context_json: Optional[str] = None

class AIConversationResponse(BaseModel):
    id: int
    session_id: str
    role: str
    message: str
    context_json: Optional[str] = None
    created_at: datetime.datetime
    class Config:
        from_attributes = True




class PredictionResponse(BaseModel):
    id: int
    goal_type: str
    current_pace_hours_per_day: float
    predicted_completion_date: Optional[datetime.date] = None
    confidence_score: str
    recommendation: Optional[str] = None
    created_at: datetime.datetime
    class Config:
        from_attributes = True




class WeeklyReportResponse(BaseModel):
    id: int
    week_start: datetime.date
    week_end: datetime.date
    total_hours: float
    top_subject: Optional[str] = None
    neglected_subjects: Optional[str] = None
    progress_summary: Optional[str] = None
    strengths: Optional[str] = None
    weaknesses: Optional[str] = None
    plan_next_week: Optional[str] = None
    life_score: float
    created_at: datetime.datetime
    class Config:
        from_attributes = True




class UserStatisticCreate(BaseModel):
    date: datetime.date
    total_hours: float = 0
    tasks_completed: int = 0
    exp_earned: int = 0
    life_score: float = 0
    streak: int = 0

class UserStatisticResponse(BaseModel):
    id: int
    date: datetime.date
    total_hours: float
    tasks_completed: int
    exp_earned: int
    life_score: float
    streak: int
    created_at: datetime.datetime
    class Config:
        from_attributes = True



class UserStatisticsSummary(BaseModel):
    total_hours_7d: float = 0
    total_tasks_7d: int = 0
    avg_daily_hours: float = 0
    avg_completion: float = 0
    best_day: Optional[str] = None
    current_streak: int = 0
    total_exp: int = 0


class SmartNotificationCreate(BaseModel):
    title: str
    message: Optional[str] = None
    notification_type: Optional[str] = None
    scheduled_at: Optional[datetime.datetime] = None

class SmartNotificationResponse(BaseModel):
    id: int
    title: str
    message: Optional[str] = None
    notification_type: Optional[str] = None
    is_read: bool
    scheduled_at: Optional[datetime.datetime] = None
    read_at: Optional[datetime.datetime] = None
    created_at: datetime.datetime
    class Config:
        from_attributes = True




class LifeScoreHistoryCreate(BaseModel):
    date: datetime.date
    score: float = 0
    ielts_score: float = 0
    gpa_score: float = 0
    devops_score: float = 0

class LifeScoreHistoryResponse(BaseModel):
    id: int
    date: datetime.date
    score: float
    ielts_score: float
    gpa_score: float
    devops_score: float
    streak_bonus: float
    achievement_bonus: float
    level_bonus: float
    created_at: datetime.datetime
    class Config:
        from_attributes = True




class AIPlannerRequest(BaseModel):
    date: Optional[datetime.date] = None
    energy_level: int = 5
    sleep_hours: float = 7
    mood: int = 5

class PlanBlock(BaseModel):
    start_time: str
    end_time: str
    goal_type: str
    title: str
    description: str = ""
    difficulty: int = 1
    energy_cost: int = 10
    exp_reward: int = 10

class AIPlannerResponse(BaseModel):
    summary: str = ""
    reason: str = ""
    priority: list = []
    blocks: List[PlanBlock] = []
    energy: int = 100
    predicted_completion: str = ""


class Plan14DaysRequest(BaseModel):
    goal: str

class Plan14DaysResponse(BaseModel):
    success: bool
    summary: str = ""
    goal_type: str = ""
    goal_name: str = ""
    tasks_created: int = 0
    slots_created: int = 0
    error: str = ""

class ChatRequest(BaseModel):
    message: str
    session_id: str = "default"

class ChatResponse(BaseModel):
    reply: str
    session_id: str = "default"


class DailyReviewResponse(BaseModel):
    rating: int = 5
    completion_percent: float = 0
    strengths: list = []
    weaknesses: list = []
    suggestions: list = []


class LifeScoreResponse(BaseModel):
    score: float = 0
    ielts: float = 0
    gpa: float = 0
    devops: float = 0
    streak: float = 0
    achievement: float = 0
    level: float = 0


# ==========================================
# Pomodoro Focus Hub & Goal Tracking Schemas
# ==========================================

class StudyGoalCreate(BaseModel):
    title: str
    celestial_name: Optional[str] = None
    goal_type: Optional[str] = "hours"  # 'hours' or 'deadline'
    target_hours: confloat(allow_inf_nan=False, ge=0.1, le=100000.0) = 100.0
    current_hours: confloat(allow_inf_nan=False, ge=0.0, le=100000.0) = 0.0
    target_date: Optional[datetime.date] = None
    parent_id: Optional[int] = None
    planet_type: Optional[str] = "earth"
    planet_data: Optional[str] = None
    color: str = "#E24A4A"
    category: str = "Học tập"
    notes: Optional[str] = None

class StudyGoalUpdate(BaseModel):
    title: Optional[str] = None
    celestial_name: Optional[str] = None
    goal_type: Optional[str] = None
    target_hours: Optional[confloat(allow_inf_nan=False, ge=0.1, le=100000.0)] = None
    current_hours: Optional[confloat(allow_inf_nan=False, ge=0.0, le=100000.0)] = None
    target_date: Optional[datetime.date] = None
    parent_id: Optional[int] = None
    planet_type: Optional[str] = None
    planet_data: Optional[str] = None
    color: Optional[str] = None
    category: Optional[str] = None
    is_completed: Optional[bool] = None
    notes: Optional[str] = None

class PlanetBuildUpdateRequest(BaseModel):
    planet_data: str

class StudyGoalResponse(BaseModel):
    id: int
    title: str
    celestial_name: Optional[str] = "Polaris"
    goal_type: Optional[str] = "hours"
    target_hours: float = 0.0
    current_hours: float = 0.0
    target_date: Optional[datetime.date] = None
    parent_id: Optional[int] = None
    parent_title: Optional[str] = None
    planet_type: Optional[str] = "earth"
    planet_data: Optional[str] = None
    sub_goals_count: int = 0
    days_left: Optional[int] = None
    hours_per_day_needed: Optional[float] = None
    color: Optional[str] = "#E24A4A"
    category: Optional[str] = "Học tập"
    is_completed: bool = False
    completed_at: Optional[datetime.datetime] = None
    notes: Optional[str] = None
    created_at: Optional[datetime.datetime] = None
    updated_at: Optional[datetime.datetime] = None
    progress_percent: float = 0.0
    remaining_hours: float = 0.0

    class Config:
        from_attributes = True



class StudySessionLogCreate(BaseModel):
    goal_id: Optional[int] = None
    duration_minutes: int = Field(..., ge=1, le=1440)
    session_date: Optional[datetime.date] = None
    topic_note: Optional[str] = None
    source: str = "manual"  # 'manual' | 'pomodoro'

class StudySessionLogUpdate(BaseModel):
    goal_id: Optional[int] = None
    duration_minutes: Optional[int] = Field(None, ge=1, le=1440)
    session_date: Optional[datetime.date] = None
    topic_note: Optional[str] = None
    source: Optional[str] = None

class StudySessionLogResponse(BaseModel):
    id: int
    goal_id: Optional[int] = None
    goal_title: Optional[str] = None
    goal_color: Optional[str] = None
    duration_minutes: int = 0
    duration_hours: float = 0.0
    session_date: Optional[datetime.date] = None
    topic_note: Optional[str] = None
    source: Optional[str] = "manual"
    created_at: Optional[datetime.datetime] = None

    class Config:
        from_attributes = True



class DailyFocusStat(BaseModel):
    date: str
    hours: float
    minutes: int

class FocusStatsResponse(BaseModel):
    total_hours: float
    today_hours: float
    week_hours: float
    total_sessions: int
    pomodoro_sessions: int
    completed_goals: int
    active_goals: int
    last_7_days: List[DailyFocusStat]


# ==========================================
# Dopamine, Rewards & Galaxy Schemas
# ==========================================

class RewardItemCreate(BaseModel):
    title: str
    pearl_cost: float
    icon: str = "🎁"
    category: str = "giải trí"
    description: Optional[str] = None

class RewardItemResponse(BaseModel):
    id: int
    title: str
    pearl_cost: float
    icon: str
    category: str
    description: Optional[str] = None
    is_custom: bool
    created_at: Optional[datetime.datetime] = None

    class Config:
        from_attributes = True



class RewardRedeemRequest(BaseModel):
    reward_id: int
    note: Optional[str] = None

class RewardRedemptionResponse(BaseModel):
    id: int
    reward_id: Optional[int] = None
    reward_title: str
    reward_icon: str
    pearls_spent: float
    note: Optional[str] = None
    redeemed_at: Optional[datetime.datetime] = None

    class Config:
        from_attributes = True



class PearlsBalanceResponse(BaseModel):
    total_earned_pearls: float
    spent_pearls: float
    available_pearls: float

class TopicPlanetResponse(BaseModel):
    goal_id: int
    name: str                       # Tên chiêm tinh (Polaris, Sirius, Vega...)
    real_title: str                 # Tên mục tiêu thực tế ("1000h Tiếng Anh")
    is_completed: bool              # Đã hoàn thành (DONE) chưa
    current_hours: float
    target_hours: float
    progress_percent: float
    session_count: int
    level: int                      # 1 to 5
    color: str
    category: Optional[str] = "Học tập"
    notes: Optional[str] = None
    last_studied: Optional[str] = None
    is_recent: bool = False
    goal_type: Optional[str] = "hours"
    target_date: Optional[datetime.date] = None
    parent_id: Optional[int] = None
    planet_type: Optional[str] = "earth"
    planet_data: Optional[str] = "[]"
    sub_goals_count: int = 0

class ConstellationAchievementResponse(BaseModel):
    id: int
    code: str
    title: str
    archetype: Optional[str] = "Học giả"
    icon: Optional[str] = "Sparkles"
    required_completed_goals: int = 1
    shape_pattern: Optional[str] = "triangle"
    ai_interpretation: Optional[str] = ""
    narration_script: Optional[str] = ""
    associated_goal_titles: Optional[str] = None
    is_unlocked: bool = False
    unlocked_at: Optional[datetime.datetime] = None
    progress_percent: float = 0.0

    class Config:
        from_attributes = True



class ConstellationCheckResponse(BaseModel):
    newly_unlocked: Optional[ConstellationAchievementResponse] = None
    total_unlocked: int
    total_constellations: int

class TopicGalaxyResponse(BaseModel):
    planets: List[TopicPlanetResponse]
    total_goals: int
    completed_goals: int
    sun_stats: Dict[str, Any] = {}
    constellation_links: List[List[str]] = []
    active_archetype: Optional[str] = None

class TimeWarpOracleResponse(BaseModel):
    goal_id: Optional[int] = None
    goal_title: Optional[str] = None
    goal_type: Optional[str] = "hours"
    target_hours: float
    current_hours: float
    remaining_hours: float
    average_daily_hours: float
    projected_finish_date: Optional[str] = None
    days_remaining: Optional[int] = None
    target_date: Optional[str] = None
    days_until_deadline: Optional[int] = None
    hours_per_day_needed: Optional[float] = None
    total_user_sessions: int = 0
    hours_warped_recent: float = 0.0
    scenarios: Optional[dict] = None

class TimeCapsuleCreate(BaseModel):
    goal_id: Optional[int] = None
    milestone_hours: Optional[float] = 0.0
    unlock_days: Optional[int] = None
    unlock_type: Optional[str] = "hours"  # 'hours', 'days', 'both'
    mood_tag: Optional[str] = None
    title: str = "Thư gửi tương lai"
    message_content: str


class TimeCapsuleResponse(BaseModel):
    id: int
    goal_id: Optional[int] = None
    milestone_hours: float = 0.0
    unlock_date: Optional[datetime.datetime] = None
    unlock_days: Optional[int] = None
    unlock_type: str = "hours"
    mood_tag: Optional[str] = None
    title: str
    message_content: str
    is_unlocked: bool
    unlocked_at: Optional[datetime.datetime] = None
    unlocked_by_key: bool = False
    created_at: Optional[datetime.datetime] = None

    class Config:
        from_attributes = True


class TimeCapsuleResealRequest(BaseModel):
    unlock_days: Optional[int] = 30


class MoodBalanceResponse(BaseModel):
    mood_keys: int
    total_capsules: int
    unlocked_capsules: int

class DailyMatrixTaskCreate(BaseModel):
    title: str
    description: Optional[str] = None
    date: Optional[datetime.date] = None
    quadrant: int = 2  # 1: Q1, 2: Q2, 3: Q3, 4: Q4 (clamp về [1,4] thay vì reject)
    goal_id: Optional[int] = None
    reflection_note: Optional[str] = None

    @field_validator("quadrant", mode="after")
    @classmethod
    def _clamp_quadrant(cls, v: int) -> int:
        return max(1, min(4, v))


class DailyMatrixTaskUpdate(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    date: Optional[datetime.date] = None
    quadrant: Optional[int] = None
    goal_id: Optional[int] = None
    is_completed: Optional[bool] = None
    reflection_note: Optional[str] = None
    order_index: Optional[int] = None

    @field_validator("quadrant", mode="after")
    @classmethod
    def _clamp_quadrant(cls, v: Optional[int]) -> Optional[int]:
        if v is None:
            return None
        return max(1, min(4, v))


class DailyMatrixTaskReflectionUpdate(BaseModel):
    reflection_note: str


class DailyMatrixTaskResponse(BaseModel):
    id: int
    title: str
    description: Optional[str] = None
    date: Optional[datetime.date] = None
    quadrant: int = 1
    goal_id: Optional[int] = None
    goal_title: Optional[str] = None
    goal_color: Optional[str] = None
    is_completed: bool = False
    completed_at: Optional[datetime.datetime] = None
    reflection_note: Optional[str] = None
    order_index: Optional[int] = 0
    created_at: Optional[datetime.datetime] = None
    updated_at: Optional[datetime.datetime] = None

    class Config:
        from_attributes = True


class MonthlyMatrixSummaryResponse(BaseModel):
    year: int
    month: int
    total_tasks: int
    completed_tasks: int
    completion_rate: float
    q1_count: int
    q1_completed: int
    q2_count: int
    q2_completed: int
    q3_count: int
    q3_completed: int
    q4_count: int
    q4_completed: int
    q1_percent: float
    q2_percent: float
    q3_percent: float
    q4_percent: float
    total_big_goals_active: int
    total_big_goals_completed: int
    reflection_logs: List[Dict[str, Any]] = []


class AIBuddyPromptResponse(BaseModel):
    message: str
    action_type: str  # 'start_pomodoro', 'open_matrix', 'plan_tomorrow', 'celebrate'
    action_label: str
    action_target: Optional[str] = None
    suggested_goal_id: Optional[int] = None
    mood: str = "friendly"  # 'friendly', 'urgent', 'celebrating', 'cozy'

class NotificationSettingsResponse(BaseModel):
    id: int
    web_notifications_enabled: bool = True
    pomodoro_end_enabled: bool = True
    break_end_enabled: bool = True
    inactivity_reminder_minutes: int = 60
    morning_reminder_time: str = "08:00"
    evening_reminder_time: str = "21:30"
    telegram_bot_token: Optional[str] = None
    telegram_chat_id: Optional[str] = None
    telegram_enabled: bool = False
    telegram_interval_hours: int = 0
    telegram_task_reminder_enabled: Optional[bool] = True
    telegram_deadline_reminder_enabled: Optional[bool] = True
    telegram_school_daily_enabled: Optional[bool] = True
    school_daily_reminder_time: Optional[str] = "06:15"
    telegram_pre_class_enabled: Optional[bool] = True
    pre_class_reminder_minutes: Optional[int] = 60
    telegram_channel_routes: Optional[str] = None
    app_public_url: Optional[str] = None
    updated_at: datetime.datetime

    class Config:
        from_attributes = True


class NotificationSettingsUpdate(BaseModel):
    web_notifications_enabled: Optional[bool] = None
    pomodoro_end_enabled: Optional[bool] = None
    break_end_enabled: Optional[bool] = None
    inactivity_reminder_minutes: Optional[int] = None
    morning_reminder_time: Optional[str] = None
    evening_reminder_time: Optional[str] = None
    telegram_bot_token: Optional[str] = None
    telegram_chat_id: Optional[str] = None
    telegram_enabled: Optional[bool] = None
    telegram_interval_hours: Optional[int] = None
    telegram_task_reminder_enabled: Optional[bool] = None
    telegram_deadline_reminder_enabled: Optional[bool] = None
    telegram_school_daily_enabled: Optional[bool] = None
    school_daily_reminder_time: Optional[str] = None
    telegram_pre_class_enabled: Optional[bool] = None
    pre_class_reminder_minutes: Optional[int] = None
    app_public_url: Optional[str] = None


class TelegramTestRequest(BaseModel):
    bot_token: str
    chat_id: str
    message: Optional[str] = None


class TelegramSummaryTestRequest(BaseModel):
    mode: str = "evening"  # 'morning', 'evening', 'interval'


class WindowsToastRequest(BaseModel):
    title: str
    message: str


class TelegramWebhookStatusResponse(BaseModel):
    configured: bool
    webhook_active: bool
    webhook_url: str = ""
    pending_update_count: int = 0
    ai_ready: bool = False
    ai_model: str = "gemini-2.5-flash"
    bot_username: Optional[str] = None
    last_error_message: Optional[str] = None


# =====================================================================
# AI Breakdown, Schedule Proposal, NotebookLM Studio & Batch Rollback Schemas
# =====================================================================

class NotebookLMSourceItem(BaseModel):
    name: str
    content: str
    source_type: Optional[str] = "document"  # 'pdf', 'docx', 'notes', 'syllabus', 'exam'
    words_count: Optional[int] = 0
    page_count: Optional[int] = 1


class NotebookLMStudyGuide(BaseModel):
    briefing_summary: str
    core_concepts: List[Dict[str, str]] = []  # [{"concept": "...", "explanation": "...", "source": "..."}]
    exam_questions: List[str] = []
    difficulty_assessment: Optional[str] = None
    audio_overview_script: Optional[str] = None  # Dialog script for Podcast overview


class AIBreakdownTaskItem(BaseModel):
    title: str
    date: str  # YYYY-MM-DD
    quadrant: int = 1
    duration_minutes: int = 60
    notes: Optional[str] = None
    source_reference: Optional[str] = None  # e.g. "Slide Chương 2 trang 10-18"
    key_question: Optional[str] = None      # e.g. "B2B khác B2C ở những điểm pháp lý nào?"


class AIBreakdownPreviewRequest(BaseModel):
    title: str
    target_date: str  # YYYY-MM-DD
    total_hours: Optional[float] = 4.0
    notes_or_syllabus: Optional[str] = None
    daily_hours: Optional[float] = 1.5
    quadrant: Optional[int] = 1
    sources: Optional[List[NotebookLMSourceItem]] = None


class AIBreakdownProposalResponse(BaseModel):
    title: str
    target_date: str
    explanation: str
    days_count: int
    tasks: List[AIBreakdownTaskItem]
    study_guide: Optional[NotebookLMStudyGuide] = None
    sources_summary: Optional[str] = None


class AskSourcesRequest(BaseModel):
    subject: str
    question: str
    sources: List[NotebookLMSourceItem]


class AskSourcesResponse(BaseModel):
    answer: str
    citations: List[str] = []
    suggested_followups: List[str] = []


class AIApplyBreakdownRequest(BaseModel):
    title: str
    target_date: str
    explanation: Optional[str] = None
    tasks: List[AIBreakdownTaskItem]
    create_parent_goal: Optional[bool] = False


class AIRollbackRequest(BaseModel):
    batch_id: str


class AIBreakdownLogResponse(BaseModel):
    id: int
    batch_id: str
    title: str
    target_date: Optional[datetime.date] = None
    explanation: Optional[str] = None
    task_count: int
    is_reverted: bool
    created_at: Optional[datetime.datetime] = None
    reverted_at: Optional[datetime.datetime] = None


class BulkImportTasksRequest(BaseModel):
    title: Optional[str] = "Import Lịch Ngoài"
    tasks: List[AIBreakdownTaskItem]


class ParseScheduleTextRequest(BaseModel):
    text: str
    target_date: Optional[str] = None


# --- Financial Jars, Tet Earning Plan & School Schedule Schemas ---

class FinancialSubGoalCreate(BaseModel):
    title: str
    target_amount: float = 0.0
    saved_amount: float = 0.0
    is_completed: bool = False
    icon: Optional[str] = "🎯"
    note: Optional[str] = None


class FinancialSubGoalUpdate(BaseModel):
    jar_id: Optional[int] = None
    title: Optional[str] = None
    target_amount: Optional[float] = None
    saved_amount: Optional[float] = None
    is_completed: Optional[bool] = None
    icon: Optional[str] = None
    note: Optional[str] = None
    order_index: Optional[int] = None


class FinancialSubGoalAllocateRequest(BaseModel):
    amount: float
    note: Optional[str] = None


class JarTransferRequest(BaseModel):
    from_jar_id: int
    to_jar_id: int
    amount: float
    note: Optional[str] = None


class FinancialSubGoalResponse(BaseModel):
    id: int
    jar_id: int
    user_id: Optional[int] = None
    title: str
    target_amount: float
    saved_amount: float
    icon: Optional[str] = "🎯"
    note: Optional[str] = None
    is_completed: bool = False
    completed_at: Optional[datetime.datetime] = None
    order_index: int = 0
    progress_percent: float = 0.0
    created_at: Optional[datetime.datetime] = None
    updated_at: Optional[datetime.datetime] = None


class FinancialJarCreate(BaseModel):
    name: str
    jar_type: Optional[str] = "CUSTOM"  # TET, LIVING, SKILL, EMERGENCY, CUSTOM
    target_amount: Optional[float] = 0.0
    current_balance: Optional[float] = 0.0
    icon: Optional[str] = "🏺"
    color: Optional[str] = "#3B82F6"
    note: Optional[str] = None


class FinancialJarUpdate(BaseModel):
    name: Optional[str] = None
    target_amount: Optional[float] = None
    current_balance: Optional[float] = None
    icon: Optional[str] = None
    color: Optional[str] = None
    note: Optional[str] = None


class FinancialJarResponse(BaseModel):
    id: int
    user_id: Optional[int] = None
    name: str
    jar_type: str
    target_amount: float
    current_balance: float
    icon: Optional[str] = None
    color: Optional[str] = None
    note: Optional[str] = None
    progress_percent: float = 0.0
    sub_goals: List[FinancialSubGoalResponse] = []
    sub_goals_target_total: float = 0.0
    sub_goals_completed_amount: float = 0.0
    unallocated_target_amount: float = 0.0
    effective_achieved_amount: float = 0.0
    created_at: Optional[datetime.datetime] = None
    updated_at: Optional[datetime.datetime] = None


class JarTransactionCreate(BaseModel):
    jar_id: Optional[int] = None
    amount: float  # Dương: nạp tiền, Âm: chi tiêu (hoặc nếu type là EXPENSE, tự động trừ)
    transaction_type: str = "EXPENSE"  # INCOME_GIG, EXPENSE, TRANSFER, INITIAL
    category: str = "khac"  # an_uong, xang_xe, mua_sam, hoc_tap, khac
    description: Optional[str] = None
    transaction_time: Optional[datetime.datetime] = None
    allow_negative: Optional[bool] = False
    cumulative_only: Optional[bool] = False


class DailyIncomeRequest(BaseModel):
    amount: float
    jar_id: Optional[int] = None
    category: str = "thu_nhap"
    description: Optional[str] = None
    transaction_time: Optional[datetime.datetime] = None


class JarTransactionResponse(BaseModel):
    id: int
    jar_id: Optional[int] = None
    jar_name: Optional[str] = None
    amount: float
    transaction_type: str
    category: str
    description: Optional[str] = None
    balance_after: Optional[float] = None
    transaction_time: Optional[datetime.datetime] = None
    created_at: Optional[datetime.datetime] = None


class JarTransactionUpdateRequest(BaseModel):
    amount: Optional[float] = None
    category: Optional[str] = None
    description: Optional[str] = None


class WalletBalanceSyncRequest(BaseModel):
    actual_balance: float
    note: Optional[str] = None


class CashflowCategoryStat(BaseModel):
    category: str
    label: str
    amount: float = 0.0
    percent: float = 0.0
    count: int = 0


class MonthlyFixedBillCreate(BaseModel):
    title: str
    icon: Optional[str] = "📌"
    monthly_amount: float
    due_day: Optional[int] = 1
    is_paid_this_month: Optional[bool] = False
    note: Optional[str] = None


class MonthlyFixedBillUpdate(BaseModel):
    title: Optional[str] = None
    icon: Optional[str] = None
    monthly_amount: Optional[float] = None
    due_day: Optional[int] = None
    is_paid_this_month: Optional[bool] = None
    auto_remind: Optional[bool] = None
    note: Optional[str] = None


class MonthlyFixedBillReserveRequest(BaseModel):
    amount: Optional[float] = None  # Bỏ trống = tự trích đủ phần còn thiếu của kỳ sắp tới


class MonthlyFixedBillResponse(BaseModel):
    id: int
    title: str
    icon: str = "📌"
    monthly_amount: float
    due_day: int = 1
    is_paid_this_month: bool = False
    target_cycle_ym: str                 # Kỳ đang gom tiền / sắp đóng (VD "2026-12" hoặc "2027-01")
    reserved_amount: float = 0.0         # Tiền đã cất riêng chờ đóng cho kỳ target_cycle_ym
    remaining_to_reserve: float = 0.0    # Phần còn thiếu để gom đủ 100% kỳ target_cycle_ym
    next_due_date: str                   # Ngày đến hạn tiếp theo "YYYY-MM-DD" (VD "2027-01-01")
    days_until_due: int = 0
    last_paid_month: Optional[str] = None
    auto_remind: bool = True
    note: Optional[str] = None


class DailyCashflowResponse(BaseModel):
    date: str
    period: str = "day"
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    opening_balance: float = 0.0
    closing_balance: float = 0.0
    today_income: float = 0.0
    gig_income: float = 0.0
    today_expense: float = 0.0
    allocated_to_savings: float = 0.0
    balance_adjustment: float = 0.0
    today_net: float = 0.0
    living_jar_id: Optional[int] = None
    living_jar_balance: float = 0.0
    fixed_bills: List[MonthlyFixedBillResponse] = []
    fixed_bills_reserved_total: float = 0.0
    fixed_bills_unpaid_this_month_total: float = 0.0
    fixed_bills_upcoming_needed_total: float = 0.0
    free_spendable_balance: float = 0.0
    # Đối chiếu Thu - Chi cộng dồn (không bao giờ âm) gắn cạnh Hũ Tết
    tet_jar_name: str = "Hũ Tiêu Tết"
    tet_jar_earned_total: float = 0.0
    tet_jar_target_amount: float = 0.0
    total_earned_all_time: float = 0.0
    month_income_total: float = 0.0
    month_expense_total: float = 0.0
    all_time_expense_total: float = 0.0
    grand_total_combined: float = 0.0
    net_remaining_vs_tet: float = 0.0
    category_breakdown: List[CashflowCategoryStat] = []
    transactions: List[JarTransactionResponse] = []


class GigDepositRequest(BaseModel):
    amount: float
    description: Optional[str] = "Thu nhập ca chạy 10h-14h"
    tet_percent: Optional[float] = 60.0
    living_percent: Optional[float] = 40.0


class GigDepositResponse(BaseModel):
    total_amount: float
    tet_deposited: float
    living_deposited: float
    message: str
    daily_target: float
    daily_achieved: float
    is_target_met: bool


class GigShiftPlanCreate(BaseModel):
    shift_date: datetime.date
    title: str
    icon: Optional[str] = "🛵"
    start_time: str = "10:00"
    end_time: str = "14:00"
    target_amount: float = 0.0
    purpose_type: str = "EXPENSE_EVENT"  # "EXPENSE_EVENT" | "SAVINGS_GOAL"
    linked_jar_id: Optional[int] = None
    linked_sub_goal_id: Optional[int] = None
    auto_create_goal_title: Optional[str] = None
    auto_create_goal_target: Optional[float] = None
    auto_create_parent_jar_id: Optional[int] = None
    note: Optional[str] = None


class GigShiftPlanUpdate(BaseModel):
    shift_date: Optional[datetime.date] = None
    title: Optional[str] = None
    icon: Optional[str] = None
    start_time: Optional[str] = None
    end_time: Optional[str] = None
    target_amount: Optional[float] = None
    purpose_type: Optional[str] = None
    linked_jar_id: Optional[int] = None
    linked_sub_goal_id: Optional[int] = None
    status: Optional[str] = None
    note: Optional[str] = None


class GigShiftCompleteRequest(BaseModel):
    earned_amount: float
    surplus_destination_jar_id: Optional[int] = None
    settle_expense_now: bool = False
    note: Optional[str] = None


class GigShiftSettleExpenseRequest(BaseModel):
    spent_amount: Optional[float] = None
    note: Optional[str] = None


class GigShiftPlanResponse(BaseModel):
    id: int
    user_id: Optional[int] = None
    shift_date: datetime.date
    day_name: str = ""
    title: str
    icon: str = "🛵"
    start_time: str
    end_time: str
    target_amount: float = 0.0
    earned_amount: float = 0.0
    progress_percent: float = 0.0
    purpose_type: str = "EXPENSE_EVENT"
    linked_jar_id: Optional[int] = None
    linked_jar_name: Optional[str] = None
    linked_sub_goal_id: Optional[int] = None
    linked_sub_goal_title: Optional[str] = None
    linked_goal_progress_percent: Optional[float] = None
    status: str = "planned"
    is_expense_settled: bool = False
    note: Optional[str] = None
    school_conflicts: List[str] = []
    completed_at: Optional[datetime.datetime] = None
    created_at: Optional[datetime.datetime] = None
    updated_at: Optional[datetime.datetime] = None


class JarTemplateApplyRequest(BaseModel):
    template_type: str = "tet_gig"  # "tet_gig", "six_jars", "simple_three", "empty"


class TetEarningPlanUpdate(BaseModel):
    plan_name: Optional[str] = None
    tet_target_amount: Optional[float] = None
    tet_date: Optional[str] = None  # YYYY-MM-DD
    shift_enabled: Optional[bool] = None
    shift_name: Optional[str] = None
    daily_shift_start: Optional[str] = None
    daily_shift_end: Optional[str] = None
    home_arrival_time: Optional[str] = None
    primary_skill_focus: Optional[str] = None
    default_tet_split_percent: Optional[float] = None
    default_living_split_percent: Optional[float] = None
    is_active: Optional[bool] = None
    note: Optional[str] = None


class TetEarningPlanResponse(BaseModel):
    id: int
    plan_name: str = "Kế Hoạch Tài Chính"
    tet_target_amount: float
    current_savings: float
    tet_date: Optional[str] = None
    days_remaining: int
    daily_target_needed: float
    shift_enabled: bool = False
    shift_name: str = "Ca kiếm tiền"
    daily_shift_start: str
    daily_shift_end: str
    home_arrival_time: str
    primary_skill_focus: Optional[str] = None
    today_earned: float
    is_target_met_today: bool
    is_active: bool
    note: Optional[str] = None


class SchoolScheduleItemCreate(BaseModel):
    school_name: Optional[str] = "Đại học Phenikaa"
    course_code: Optional[str] = None
    course_name: str
    day_of_week: int  # 2..7 (Thứ 2 đến Thứ 7), 8 (Chủ nhật)
    start_period: Optional[int] = None
    end_period: Optional[int] = None
    start_time: str = "07:00"
    end_time: str = "09:40"
    room: Optional[str] = None
    lecturer: Optional[str] = None
    semester: Optional[str] = None
    class_format: Optional[str] = None
    start_date: Optional[datetime.date] = None
    end_date: Optional[datetime.date] = None


class SchoolScheduleItemUpdate(BaseModel):
    school_name: Optional[str] = None
    course_code: Optional[str] = None
    course_name: Optional[str] = None
    day_of_week: Optional[int] = None
    start_period: Optional[int] = None
    end_period: Optional[int] = None
    start_time: Optional[str] = None
    end_time: Optional[str] = None
    room: Optional[str] = None
    lecturer: Optional[str] = None
    semester: Optional[str] = None
    class_format: Optional[str] = None
    start_date: Optional[datetime.date] = None
    end_date: Optional[datetime.date] = None
    is_active: Optional[bool] = None


class SchoolScheduleItemResponse(BaseModel):
    id: int
    school_name: Optional[str] = "Đại học Phenikaa"
    course_code: Optional[str] = None
    course_name: str
    day_of_week: int
    day_name: str
    start_period: Optional[int] = None
    end_period: Optional[int] = None
    start_time: str
    end_time: str
    room: Optional[str] = None
    lecturer: Optional[str] = None
    semester: Optional[str] = None
    class_format: Optional[str] = None
    start_date: Optional[datetime.date] = None
    end_date: Optional[datetime.date] = None
    is_active: bool


class SchoolAttendanceToggleRequest(BaseModel):
    schedule_id: int
    class_date: datetime.date
    status: Optional[str] = None  # "attended" | "absent" | "cancelled" | "pending" (None = toggle attended)
    override_room: Optional[str] = None
    override_time: Optional[str] = None
    note: Optional[str] = None


class SchoolAttendanceItemResponse(BaseModel):
    id: int
    schedule_id: int
    class_date: datetime.date
    status: str
    checked_in_at: Optional[datetime.datetime] = None
    override_room: Optional[str] = None
    override_time: Optional[str] = None
    note: Optional[str] = None


class SchoolAttendanceSummaryResponse(BaseModel):
    start_date: datetime.date
    end_date: datetime.date
    items: List[SchoolAttendanceItemResponse] = []
    attended_count: int = 0
    absent_count: int = 0
    cancelled_count: int = 0
    total_scheduled: int = 0
    attendance_rate: float = 0.0


class SchoolPasteImportRequest(BaseModel):
    raw_text: str
    replace_existing: bool = False
    school_name: Optional[str] = "Đại học Phenikaa"
    semester: Optional[str] = "Học kỳ 2 (2026-2027)"


class DualCoachAdviceResponse(BaseModel):
    financial_advice: str
    study_skill_advice: str
    daily_schedule_summary: List[Dict[str, Any]] = []
    motivation_quote: str


class SepayWebhookPayload(BaseModel):
    id: Optional[Union[int, str]] = None
    gateway: Optional[str] = None
    transactionDate: Optional[str] = None
    accountNumber: Optional[str] = None
    subAccount: Optional[str] = None
    code: Optional[str] = None
    content: Optional[str] = None
    transferType: Optional[str] = None  # "in" hoặc "out"
    transferAmount: Optional[float] = None
    accumulated: Optional[float] = None
    referenceCode: Optional[str] = None
    description: Optional[str] = None


class PhenikaaSyncStatusResponse(BaseModel):
    auto_sync_enabled: bool
    sync_interval_days: int
    last_synced_at: Optional[datetime.datetime] = None
    next_sync_date: Optional[datetime.date] = None
    days_until_next_sync: int
    is_due: bool
    last_sync_status: str
    last_changes_summary: Optional[str] = None
    student_id: str


class PhenikaaSyncConfigRequest(BaseModel):
    auto_sync_enabled: Optional[bool] = None
    sync_interval_days: Optional[int] = None
    student_id: Optional[str] = None


class PhenikaaSyncTriggerResponse(BaseModel):
    success: bool
    message: str
    synced_count: int
    changes_detected: List[str] = []
    next_sync_date: Optional[datetime.date] = None



