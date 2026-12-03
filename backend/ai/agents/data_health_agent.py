"""
Agent 6: Backup & Data Health Agent
Read-only auditor that performs deterministic integrity & backup checks first,
and invokes `main_chat` only when asked for plain-English error explanations or troubleshooting.
STRICT RULE: Strictly prohibited from deleting operational data or initiating destructive actions.
"""

import json
from typing import Dict, Any, Optional
from backend.ai.base_agent import BaseAgent, AgentMetadata, AgentRegistry
from backend.ai.contracts import build_agent_response
from backend.services.backup_service import BackupDomainService

_EXPLANATION_MARKERS = ("explain", "why", "troubleshoot", "how to fix", "what went wrong", "error")


@AgentRegistry.register("agent_data_health")
class BackupDataHealthAgent(BaseAgent):
    metadata = AgentMetadata(
        agent_id="agent_data_health",
        name="Backup & Data Health Agent",
        description="Audits backup verification status, explains errors, and checks database integrity. Read-only guardrail.",
        model_role="main_chat",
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

        model_used = "deterministic_health_auditor"
        question = str(payload.get("question") or "").strip()
        q_low = question.lower()
        needs_explanation = any(m in q_low for m in _EXPLANATION_MARKERS)

        if needs_explanation and self.model_adapter is not None:
            safe_status = {
                "status": status.get("status"),
                "last_execution_status": status.get("last_execution_status"),
                "last_backup_time": status.get("last_backup_time"),
                "local_backup_status": status.get("local_backup_status"),
                "db_integrity_status": status.get("db_integrity_status"),
                "drive_backup_status": status.get("drive_backup_status"),
                "receipt_archive_status": status.get("receipt_archive_status"),
                "available_db_snapshots": status.get("available_db_snapshots"),
                "validation_errors": status.get("validation_errors") or [],
            }
            prompt = (
                "Explain this backup and data health status in plain, non-technical English.\n"
                "Do not suggest deleting operational data. Only reference the fields below.\n"
                f"User Question: {question}\n"
                f"Health Status: {json.dumps(safe_status)}"
            )
            res = self.model_adapter.chat_completion(
                messages=[{"role": "user", "content": prompt}],
                role="main_chat",
                temperature=0.2,
                agent_name=self.metadata.agent_id,
                task_type="health_explanation",
            )
            if res.get("ok") and res.get("content"):
                model_used = str(res.get("model") or model_used)
                summary = f"{summary}\n\n**Explanation**:\n{str(res['content']).strip()}"

        return build_agent_response(
            ok=True,
            data=status,
            error=None,
            model_used=model_used,
            confidence=1.0,
            answer=summary,
            status=status,
        )
