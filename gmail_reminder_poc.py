# gmail_reminder_poc.py
import os, base64, sqlite3, datetime
from googleapiclient.discovery import build
from google_auth_oauthlib.flow import InstalledAppFlow
from apscheduler.schedulers.background import BackgroundScheduler
from plyer import notification
import spacy
from email.mime.text import MIMEText
import subprocess
from apscheduler.schedulers.base import STATE_RUNNING

# ...existing code...
from google_auth_oauthlib.flow import InstalledAppFlow

SCOPES = ['https://www.googleapis.com/auth/gmail.readonly']
flow = InstalledAppFlow.from_client_secrets_file('credentials.json', SCOPES)
# port=0 lets the OS pick a free loopback port; no redirect URI registration required for Desktop clients
creds = flow.run_local_server(port=0)
# ...existing code...


def _osascript_notify(title: str, message: str):
    # escape double quotes and newlines for AppleScript
    t = title.replace('"', '\\"').replace('\n', ' ')
    m = message.replace('"', '\\"').replace('\n', ' ')
    cmd = f'display notification "{m}" with title "{t}"'
    subprocess.run(["osascript", "-e", cmd], check=False)

def notify_mac(title: str, message: str):
    try:
        # try plyer first
        from plyer import notification
        notification.notify(title=title, message=message)
        return
    except Exception:
        pass
    try:
        # then try pync (terminal-notifier wrapper)
        import pync
        pync.notify(message, title=title)
        return
    except Exception:
        pass
    # fallback to osascript
    _osascript_notify(title, message)



def get_gmail_service():
    flow = InstalledAppFlow.from_client_secrets_file(
        "credentials.json", SCOPES)
    creds = flow.run_local_server(port=0)
    service = build("gmail", "v1", credentials=creds)
    return service


def fetch_recent_emails(service, max_results=5):
    results = service.users().messages().list(userId="me", maxResults=max_results).execute()
    messages = results.get("messages", [])
    texts = []

    for msg in messages:
        msg_data = service.users().messages().get(userId="me", id=msg["id"], format="full").execute()
        snippet = msg_data.get("snippet", "")
        if snippet:
            texts.append(snippet)
    return texts


# ========== NLP Task Extraction ==========
def extract_reminders(text):
    nlp = spacy.load("en_core_web_sm")
    doc = nlp(text)
    reminders = []

    for ent in doc.ents:
        if ent.label_ in ["DATE", "TIME"]:
            reminders.append((text, ent.text))
            print(f"📅 Found possible reminder: {ent.text} in → {text}")
    return reminders


# ========== Database ==========
def save_reminder(task, date):
    conn = sqlite3.connect("reminders.db")
    cursor = conn.cursor()
    cursor.execute("""CREATE TABLE IF NOT EXISTS reminders (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        text TEXT,
        due_date TEXT
    )""")
    cursor.execute("INSERT INTO reminders (text, due_date) VALUES (?, ?)", (task, date))
    conn.commit()
    conn.close()


# ========== Notifications ==========
def remind(task):
    notify_mac("IRemind", task)


# ========== Scheduler ==========
scheduler = BackgroundScheduler()

def schedule_reminder(text, run_time):
    job_id = f"remind-{abs(hash(text+str(run_time)))}"
    # add job only if not already scheduled
    if not scheduler.get_job(job_id):
        scheduler.add_job(remind, 'date', run_date=run_time, args=[text], id=job_id)
    # start scheduler only once
    if scheduler.state != STATE_RUNNING:
        scheduler.start()


# ========== Main ==========
if __name__ == "__main__":
    print("🔐 Authenticating Gmail...")
    service = get_gmail_service()
    print("📬 Fetching latest emails...")
    messages = fetch_recent_emails(service)

    print("🧠 Extracting reminders...")
    for msg in messages:
        reminders = extract_reminders(msg)
        for text, date in reminders:
            save_reminder(text, date)
            # For POC, set run_date a few seconds from now:
            run_time = datetime.datetime.now() + datetime.timedelta(seconds=10)
            schedule_reminder(f"Task: {text}", run_time)

    print("✅ Running scheduler — reminders will pop soon!")
    try:
        while True:
            pass  # Keep script alive
    except KeyboardInterrupt:
        scheduler.shutdown()
