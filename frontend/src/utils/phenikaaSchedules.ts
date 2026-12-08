export interface SchoolScheduleItem {
  id: number
  school_name?: string
  course_code?: string | null
  course_name: string
  day_of_week: number
  day_name: string
  start_period?: number | null
  end_period?: number | null
  start_time: string
  end_time: string
  room?: string | null
  lecturer?: string | null
  semester?: string | null
  class_format?: string | null
  start_date?: string | null
  end_date?: string | null
  is_active: boolean
}

export type SchoolAttendanceStatus = 'pending' | 'attended' | 'absent' | 'cancelled'

export interface SchoolAttendanceItem {
  id: number
  schedule_id: number
  class_date: string
  status: SchoolAttendanceStatus
  checked_in_at?: string | null
  override_room?: string | null
  override_time?: string | null
  note?: string | null
}

export interface SchoolAttendanceSummary {
  start_date: string
  end_date: string
  items: SchoolAttendanceItem[]
  attended_count: number
  absent_count: number
  cancelled_count: number
  total_scheduled: number
  attendance_rate: number
}

export const OFFICIAL_PHENIKAA_K17_SCHEDULE: SchoolScheduleItem[] = [
  {
    id: 101,
    school_name: 'Đại học Phenikaa',
    course_code: 'CSE702031',
    course_name: 'Lập trình phân tích dữ liệu với python (Lý thuyết)',
    day_of_week: 2,
    day_name: 'Thứ 2',
    start_time: '15:35',
    end_time: '18:15',
    room: 'A4-203',
    lecturer: 'Thầy Bùi Anh Tuấn',
    semester: 'Học kỳ 2 (2026-2027)',
    is_active: true,
  },
  {
    id: 102,
    school_name: 'Đại học Phenikaa',
    course_code: 'CSE702031-TH',
    course_name: 'Lập trình phân tích dữ liệu với python (Thực hành)',
    day_of_week: 4,
    day_name: 'Thứ 4',
    start_time: '09:50',
    end_time: '12:30',
    room: 'A6-201.202 (PC)',
    lecturer: 'Thầy Bùi Anh Tuấn',
    semester: 'Học kỳ 2 (2026-2027)',
    is_active: true,
  },
  {
    id: 103,
    school_name: 'Đại học Phenikaa',
    course_code: 'CSE702060',
    course_name: 'Trực quan hoá dữ liệu (Lý thuyết)',
    day_of_week: 4,
    day_name: 'Thứ 4',
    start_time: '15:35',
    end_time: '18:15',
    room: 'A8-201',
    lecturer: 'Thầy Đào Thiện Thành',
    semester: 'Học kỳ 2 (2026-2027)',
    is_active: true,
  },
  {
    id: 104,
    school_name: 'Đại học Phenikaa',
    course_code: 'CSE702049',
    course_name: 'Quản trị dự án CNTT (Lý thuyết)',
    day_of_week: 5,
    day_name: 'Thứ 5',
    start_time: '07:00',
    end_time: '09:40',
    room: 'A4-502 (TH)',
    lecturer: 'Thầy Nguyễn Văn Hùng',
    semester: 'Học kỳ 2 (2026-2027)',
    is_active: true,
  },
  {
    id: 105,
    school_name: 'Đại học Phenikaa',
    course_code: 'CSE702049-EL',
    course_name: 'Quản trị dự án CNTT (E-learning)',
    day_of_week: 5,
    day_name: 'Thứ 5',
    start_time: '18:00',
    end_time: '20:30',
    room: 'ONLINE-Elearning',
    lecturer: 'Coursera / Elearning',
    semester: 'Học kỳ 2 (2026-2027)',
    is_active: true,
  },
  {
    id: 106,
    school_name: 'Đại học Phenikaa',
    course_code: 'CSE702046',
    course_name: 'Phân tích nghiệp vụ kinh doanh (Lý thuyết)',
    day_of_week: 6,
    day_name: 'Thứ 6',
    start_time: '12:45',
    end_time: '15:25',
    room: 'A2-609.610',
    lecturer: 'Thầy Nguyễn Hoàng Anh',
    semester: 'Học kỳ 2 (2026-2027)',
    is_active: true,
  },
  {
    id: 107,
    school_name: 'Đại học Phenikaa',
    course_code: 'CSE702060-TH',
    course_name: 'Trực quan hoá dữ liệu (Thực hành)',
    day_of_week: 6,
    day_name: 'Thứ 6',
    start_time: '15:35',
    end_time: '18:15',
    room: 'A6-305 (PC)',
    lecturer: 'Thầy Đào Thiện Thành',
    semester: 'Học kỳ 2 (2026-2027)',
    is_active: true,
  },
]

export const DEFAULT_FINANCIAL_JARS = [
  {
    id: 1,
    name: 'Hũ Tiêu Tết',
    jar_type: 'TET' as const,
    target_amount: 15000000,
    current_balance: 0,
    progress_percent: 0,
    icon: '🧧',
    color: '#EF4444',
    note: 'Quỹ mua sắm, mừng tuổi & đón Tết Nguyên Đán sung túc.',
    created_at: new Date().toISOString(),
    updated_at: new Date().toISOString(),
  },
  {
    id: 2,
    name: 'Hũ Sinh Hoạt Hàng Ngày',
    jar_type: 'LIVING' as const,
    target_amount: 5000000,
    current_balance: 0,
    progress_percent: 0,
    icon: '🍲',
    color: '#F59E0B',
    note: 'Tiền đổ xăng, ăn trưa, cà phê và chi tiêu sinh hoạt hàng ngày.',
    created_at: new Date().toISOString(),
    updated_at: new Date().toISOString(),
  },
  {
    id: 3,
    name: 'Hũ Phát Triển Kỹ Năng',
    jar_type: 'SKILL' as const,
    target_amount: 3000000,
    current_balance: 0,
    progress_percent: 0,
    icon: '🚀',
    color: '#3B82F6',
    note: 'Học khoá học IT, chứng chỉ và sách phát triển bản thân.',
    created_at: new Date().toISOString(),
    updated_at: new Date().toISOString(),
  },
  {
    id: 4,
    name: 'Hũ Dự Phòng Khẩn Cấp',
    jar_type: 'EMERGENCY' as const,
    target_amount: 5000000,
    current_balance: 0,
    progress_percent: 0,
    icon: '🛡️',
    color: '#10B981',
    note: 'Quỹ dự phòng phát sinh đột xuất, đau ốm, sửa xe.',
    created_at: new Date().toISOString(),
    updated_at: new Date().toISOString(),
  },
]

export const DEFAULT_TET_PLAN = {
  id: 1,
  plan_name: 'Kế Hoạch Nạp Hũ Tết 2027',
  tet_target_amount: 15000000,
  current_savings: 0,
  tet_date: '2027-02-06',
  days_remaining: 77,
  daily_target_needed: 200000,
  shift_enabled: false,
  shift_name: 'Ca kiếm tiền (10h-14h)',
  daily_shift_start: '10:00',
  daily_shift_end: '14:00',
  home_arrival_time: '15:00',
  primary_skill_focus: 'Lập trình Python & Web Fullstack',
  today_earned: 0,
  is_target_met_today: false,
  is_active: true,
}
