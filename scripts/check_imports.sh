#!/usr/bin/env bash
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$SCRIPT_DIR"
source .venv/bin/activate
python3 -c "
import ollama, pydantic, gspread, PIL, requests, sqlite3, pandas, fastapi, uvicorn, sqlalchemy
from google.oauth2.service_account import Credentials
from googleapiclient.discovery import build
import backend, database, services, analytics
print('✅ All core and modular imports OK')
print('fastapi:', fastapi.__version__)
print('pydantic:', pydantic.__version__)
print('sqlalchemy:', sqlalchemy.__version__)
print('gspread:', gspread.__version__)
print('sqlite3:', sqlite3.sqlite_version)
print('pandas:', pandas.__version__)
"
