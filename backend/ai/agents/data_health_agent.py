"""
Agent 6: Backup & Data Health Agent
Read-only auditor that inspects backup status, explains issues, and verifies data integrity.
STRICT RULE: Strictly prohibited from deleting operational data or initiating destructive actions.
"""

from typing import Dict, Any, Optional
from backend.ai.base_agent import BaseAgent, AgentMetadata, AgentRegistry
from backend.ai.contracts import build_agent_response
from backend.services.backup_service import BackupDomainService


@AgentRegistry.register("agent_data_health")
class BackupDataHealthAgent(BaseAgent):
    metadata = AgentMetadata(
        agent_id="agent_data_health",
        name="Backup & Data Health Agent",
        description="Audits backup verification status, explains errors, and checks database integrity. Read-only guardrail.",
        model_role="auditor",
        timeout_seconds=15
    )

    def execute(self, payload: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        svc = BackupDomainService()
        status = svc.get_backup_status()

        active_sid = str(status.get("active_spreadsheet_id") or "")
        sid_preview = f"{active_sid[:8]}..." if active_sid else "Not configured"
        summary = (
            "**Data Protection Health Summary**:\n"
            f"• Status: **{status['status']}**\n"
            f"• Last Successful Backup: {status['last_backup_time']}\n"
            f"• Available SQLite Snapshots: {status['available_db_snapshots']}\n"
            f"• Cloud Destination: {status['cloud_destination']}\n"
            f"• Active Spreadsheet ID: `{sid_preview}`"
        )

        return build_agent_response(
            ok=True,
            data=status,
            error=None,
            model_used="deterministic_health_auditor",
            confidence=1.0,
            answer=summary,
            status=status,
        )
