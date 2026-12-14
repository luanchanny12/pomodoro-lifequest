"""
Daemon chạy trực tiếp Trợ lý AI Telegram (Gemini 2.5 Flash) theo cơ chế Long-Polling thời gian thực.
- Tự động gỡ Webhook cũ trên Render nếu Render chưa cập nhật bản build AI mới.
- Nhường quyền tự động ngay khi Render Cloud đã lên bản build AI mới.
"""
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from dotenv import load_dotenv

BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(BACKEND_DIR)
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

load_dotenv(os.path.join(PROJECT_ROOT, ".env"))
load_dotenv(os.path.join(BACKEND_DIR, ".env"))

from app.database import Base, SessionLocal, engine, ensure_schema_columns  # noqa: E402
import app.models  # noqa: E402,F401
import app.models_auth  # noqa: E402,F401
from app.models import NotificationSetting  # noqa: E402
from app.routers.focus.telegram_chat import (  # noqa: E402
    delete_telegram_webhook_for_token,
    get_telegram_webhook_info_raw,
    is_remote_ai_backend_ready,
    process_telegram_update_payload,
    register_telegram_bot_commands,
)
from app.routers.notifications import check_and_send_scheduled_reminders  # noqa: E402
from app.services.telegram_ai_service import check_and_complete_due_telegram_pomodoros  # noqa: E402


def main() -> None:
    Base.metadata.create_all(bind=engine)
    ensure_schema_columns(engine)

    offsets = {}
    last_wh_check = 0.0
    last_pomo_check = 0.0
    last_sched_check = 0.0
    active_tokens = []

    print("[Telegram AI Companion 3.7.0] Starting Multimodal Voice/Photo + Pomodoro + Evening Check-in daemon...", flush=True)

    while True:
        now_ts = time.time()
        # Quét phiên Pomodoro hết giờ mỗi 5 giây để báo nghỉ giải lao & cộng Ngọc Pha Lê đúng giờ
        if now_ts - last_pomo_check >= 5.0:
            last_pomo_check = now_ts
            p_db = SessionLocal()
            try:
                done_cnt = check_and_complete_due_telegram_pomodoros(p_db)
                if done_cnt > 0:
                    print(f"[Telegram AI] Completed {done_cnt} due Telegram Pomodoro timer(s)!", flush=True)
            except Exception as p_exc:
                print(f"[Telegram AI] Pomodoro timer check warning: {p_exc}", flush=True)
            finally:
                p_db.close()

        # Quét thông báo định kỳ (Chốt ngày 22h, nhắc trước giờ học 1 tiếng...) mỗi 50 giây
        if now_ts - last_sched_check >= 50.0:
            last_sched_check = now_ts
            s_db = SessionLocal()
            try:
                check_and_send_scheduled_reminders(s_db, force=False)
            except Exception:
                pass
            finally:
                s_db.close()
        if now_ts - last_wh_check > 120 or not active_tokens:
            last_wh_check = now_ts
            db = SessionLocal()
            try:
                settings = (
                    db.query(NotificationSetting)
                    .filter(
                        NotificationSetting.telegram_enabled == True,
                        NotificationSetting.telegram_bot_token.isnot(None),
                        NotificationSetting.telegram_chat_id.isnot(None),
                    )
                    .all()
                )
                tokens_found = []
                for s in settings:
                    tok = (s.telegram_bot_token or "").strip()
                    if not tok or tok in tokens_found:
                        continue
                    try:
                        info = get_telegram_webhook_info_raw(tok)
                        wh_url = (info.get("result") or {}).get("url") or ""
                        if wh_url and "/api/notifications/telegram-webhook" in wh_url:
                            remote_base = wh_url.split("/api/notifications/telegram-webhook")[0]
                            if is_remote_ai_backend_ready(remote_base):
                                print(f"[Telegram AI] Cloud Webhook {wh_url} is up-to-date! Yielding to Cloud.", flush=True)
                                continue
                            print(f"[Telegram AI] Detaching stale Cloud Webhook ({wh_url}) -> switching to live Gemini 2.5 Flash!", flush=True)
                            delete_telegram_webhook_for_token(tok, drop_pending=False)
                        register_telegram_bot_commands(tok)
                        tokens_found.append(tok)
                    except Exception as exc:
                        print(f"[Telegram AI] Token check warning: {exc}", flush=True)
                active_tokens = tokens_found
            finally:
                db.close()

        if not active_tokens:
            time.sleep(10)
            continue

        for tok in list(active_tokens):
            offset = offsets.get(tok, 0)
            allowed = urllib.parse.quote(json.dumps(["message", "callback_query"]))
            qs = f"?timeout=8&allowed_updates={allowed}"
            if offset > 0:
                qs += f"&offset={offset}"
            try:
                req = urllib.request.Request(f"https://api.telegram.org/bot{tok}/getUpdates{qs}")
                with urllib.request.urlopen(req, timeout=15) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                if not data.get("ok"):
                    time.sleep(2)
                    continue
                updates = data.get("result") or []
                if updates:
                    db = SessionLocal()
                    try:
                        for upd in updates:
                            uid_num = upd.get("update_id", 0)
                            if uid_num >= offset:
                                offset = uid_num + 1
                                offsets[tok] = offset
                            print(f"[Telegram AI] Processing update_id={uid_num}...", flush=True)
                            process_telegram_update_payload(upd, db, background_tasks=None)
                    finally:
                        db.close()
            except urllib.error.HTTPError as he:
                if he.code == 409:
                    # Cloud webhook became active
                    last_wh_check = 0.0
                    time.sleep(3)
                else:
                    time.sleep(2)
            except Exception:
                time.sleep(2)


if __name__ == "__main__":
    main()
