import sys
import traceback
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from backend.workers.sync_worker import SyncWorker

def test():
    w = SyncWorker()
    try:
        wb, drive = w.get_clients()
        print("Success! Got workbook:", wb)
    except Exception as e:
        print("Exception type:", type(e).__name__)
        print("Exception repr:", repr(e))
        print("Exception str:", str(e))
        print("\nFull Traceback:")
        traceback.print_exc()

if __name__ == "__main__":
    test()
