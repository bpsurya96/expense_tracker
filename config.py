"""
Expense Tracker — Configuration
Fill in your credentials before running the worker.
"""

# === Google Service Account ===
SERVICE_ACCOUNT_FILE = "/home/bpsurya96/projects/Expense_tracker/service_account.json"

# === Google Sheet ===
SHEET_ID = "1ByFJ9kqETVFrJiLktHx9H1ztC26UvZjXey8HIufZ4nQ"

# === Google Drive Folder IDs ===
BILLS_ROOT_FOLDER_ID = "14An1CZrXMP9NraIKLa_oJNYxcdqAEO90"       # The "Bills" folder
BILLS_INBOX_FOLDER_ID = "1-frXZkvtBodGGORRklNSNvMQ4HMgk4LC"     # The "Inbox" subfolder inside Bills

# === Google Apps Script Web App URL ===
APPS_SCRIPT_URL = "https://script.google.com/macros/s/AKfycbxWlsW0JbbHiyEl0VVRTosAobl1s0U-qMAtEmcBjqEdERBMxA6Djw_IkoQVRLv1D_Ir8Q/exec"

# === Shared Secret (must match Apps Script CONFIG.SMS_SECRET) ===
SMS_SECRET = "exp_sec_9f7a2d8b4c1e0a"

# === Ollama ===
OLLAMA_MODEL = "qwen3.5:4b"

# === Worker Tuning ===
POLL_INTERVAL_SECONDS = 180       # Check Drive/Sheets every 3 minutes
AUTO_TIMEOUT_HOURS = 24           # Auto-parse un-replied SMS after 24 h
STUCK_LOCK_MINUTES = 10           # Recover rows interrupted by sudden shutdown

