import sys
from pathlib import Path
repo_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(repo_root))

import gspread
from google.oauth2.service_account import Credentials
from config import SERVICE_ACCOUNT_FILE, SHEET_ID

def main():
    creds = Credentials.from_service_account_file(
        SERVICE_ACCOUNT_FILE,
        scopes=["https://www.googleapis.com/auth/spreadsheets", "https://www.googleapis.com/auth/drive"]
    )
    gc = gspread.authorize(creds)
    wb = gc.open_by_key(SHEET_ID)
    print(f"Spreadsheet Title: {wb.title}")
    print(f"Spreadsheet ID: {wb.id}")
    for ws in wb.worksheets():
        all_vals = ws.get_all_values()
        header = all_vals[0] if all_vals else []
        row_count = len(all_vals)
        print(f"\nTab: '{ws.title}' | Total Rows: {row_count} | Total Cols: {len(header)}")
        print(f"  Header: {header[:15]}")
        if row_count > 1:
            print(f"  Sample Row 1: {all_vals[1][:15]}")

if __name__ == "__main__":
    main()
