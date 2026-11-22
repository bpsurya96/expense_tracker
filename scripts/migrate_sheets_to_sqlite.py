#!/usr/bin/env python3
"""
CLI Runner for Google Sheets to SQLite Migration
"""

import sys
import json
from pathlib import Path

repo_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(repo_root))

from services.migration_service import MigrationService

def main():
    print("============================================================")
    print("Starting Google Sheets to SQLite Migration (Phase 4)")
    print("============================================================")
    svc = MigrationService()
    report = svc.run_migration(restructure_sheets=True)
    print("\nMigration Completed! Report:")
    print(json.dumps(report, indent=2))

if __name__ == "__main__":
    main()
