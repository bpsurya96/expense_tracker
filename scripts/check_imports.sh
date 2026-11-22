#!/usr/bin/env bash
cd ~/projects/Expense_tracker
source .venv/bin/activate
python3 -c "
import ollama, pydantic, gspread, PIL, requests
from google.oauth2.service_account import Credentials
from googleapiclient.discovery import build
print('All imports OK')
print('ollama:', ollama.__version__)
print('pydantic:', pydantic.__version__)
print('gspread:', gspread.__version__)
print('Pillow:', PIL.__version__)
"

