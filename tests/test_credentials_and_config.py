"""
Unit Tests for Credentials Security and Configuration Validation
"""

import os
import sys
import unittest
from pathlib import Path

# Add project root to sys.path
repo_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(repo_root))

from config import validate_config, REPO_ROOT

class TestCredentialsAndConfig(unittest.TestCase):
    def test_env_example_has_no_real_secrets(self):
        """Verifies that .env.example contains only placeholders, no real credentials."""
        env_example_path = REPO_ROOT / ".env.example"
        self.assertTrue(env_example_path.exists(), ".env.example must exist")

        with open(env_example_path, "r", encoding="utf-8") as f:
            content = f.read()

        # Check for leaked real values
        self.assertNotIn("9009972039", content, "Leaked Telegram Bot token detected in .env.example!")
        self.assertNotIn("755598262", content, "Leaked Telegram Chat ID detected in .env.example!")
        self.assertNotIn("exp_sec_9f7a2d8b4c1e0a", content, "Leaked SMS secret detected in .env.example!")
        self.assertNotIn("1ByFJ9kqETVFrJiLktHx9H1ztC26UvZjXey8HIufZ4nQ", content, "Leaked Sheet ID detected in .env.example!")
        self.assertNotIn("AKfycbxWlsW0JbbHiyEl0VVRTosAobl1s0U", content, "Leaked Web App URL detected in .env.example!")

    def test_apps_script_has_no_hardcoded_secrets(self):
        """Verifies that scripts/apps_script.js has no hardcoded fallback tokens or IDs."""
        script_path = REPO_ROOT / "scripts" / "apps_script.js"
        self.assertTrue(script_path.exists())

        with open(script_path, "r", encoding="utf-8") as f:
            content = f.read()

        self.assertNotIn("9009972039", content, "Hardcoded bot token in apps_script.js!")
        self.assertNotIn("755598262", content, "Hardcoded chat ID in apps_script.js!")
        self.assertNotIn("exp_sec_9f7a2d8b4c1e0a", content, "Hardcoded SMS secret in apps_script.js!")
        self.assertNotIn("1ByFJ9kqETVFrJiLktHx9H1ztC26UvZjXey8HIufZ4nQ", content, "Hardcoded Sheet ID in apps_script.js!")

    def test_validate_config_detects_missing(self):
        """Tests that validate_config identifies missing required keys without raising exception or leaking values."""
        missing = validate_config(required_keys=["NON_EXISTENT_KEY_XYZ", "ANOTHER_MISSING_KEY"])
        self.assertIn("NON_EXISTENT_KEY_XYZ", missing)
        self.assertIn("ANOTHER_MISSING_KEY", missing)

if __name__ == "__main__":
    unittest.main()
