"""
SQLAlchemy 2.0 Declarative Models
Maps to all 9 existing tables in SQLite with 100% schema parity, plus Budget model.
"""

from sqlalchemy import (
    Column, String, Float, Integer, Text, ForeignKey
)
from sqlalchemy.orm import relationship

from backend.core.database import Base

class Transaction(Base):
    __tablename__ = "transactions"

    txn_id = Column(String, primary_key=True, index=True)
    sms_timestamp = Column(String, nullable=True)
    transaction_date = Column(String, nullable=True, index=True)
    raw_sms = Column(Text, nullable=True)
    payment_mode = Column(String, nullable=True)
    sms_amount = Column(Float, nullable=True)
    final_amount = Column(Float, nullable=True)
    merchant = Column(String, nullable=True, index=True)
    bill_amount = Column(Float, nullable=True)
    category = Column(String, nullable=True, index=True)
    description = Column(Text, nullable=True)
    user_note = Column(Text, nullable=True)
    bill_file_id = Column(String, nullable=True)
    bill_link = Column(Text, nullable=True)
    is_spend = Column(Integer, default=1)
    parse_check = Column(String, nullable=True)
    status = Column(String, default="WAITING_INPUT", index=True)
    telegram_msg_id = Column(String, nullable=True)
    source = Column(String, default="android_sms")
    spreadsheet_id = Column(String, nullable=True)
    month_key = Column(String, nullable=True, index=True)
    created_at = Column(String, nullable=True)
    updated_at = Column(String, nullable=True)
    approved_at = Column(String, nullable=True)
    rejected_at = Column(String, nullable=True)

    # Relationships
    bill_items = relationship("BillItem", back_populates="transaction", cascade="all, delete-orphan")


class BillItem(Base):
    __tablename__ = "bill_items"

    item_id = Column(String, primary_key=True, index=True)
    txn_id = Column(String, ForeignKey("transactions.txn_id", ondelete="CASCADE"), nullable=False, index=True)
    item_name = Column(String, nullable=False, index=True)
    micro_category = Column(String, nullable=True, index=True)
    quantity = Column(Float, default=1.0)
    unit = Column(String, default="pcs")
    line_price = Column(Float, nullable=False)
    bill_link = Column(Text, nullable=True)
    created_at = Column(String, nullable=True)

    transaction = relationship("Transaction", back_populates="bill_items")


class AIExtractionLog(Base):
    __tablename__ = "ai_extraction_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    txn_id = Column(String, nullable=False, index=True)
    model_name = Column(String, nullable=False, index=True)
    model_version = Column(String, nullable=True)
    extraction_version = Column(String, default="v1")
    prompt_version = Column(String, default="v1")
    input_reference = Column(Text, nullable=True)
    input_payload = Column(Text, nullable=True)
    raw_response = Column(Text, nullable=True)
    structured_output = Column(Text, nullable=True)
    confidence_score = Column(Float, nullable=True)
    execution_status = Column(String, nullable=False, index=True)
    error_message = Column(Text, nullable=True)
    execution_time_ms = Column(Integer, nullable=True)
    token_usage = Column(Text, nullable=True)
    created_at = Column(String, nullable=False)


class AIQueryLog(Base):
    __tablename__ = "ai_query_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    query_id = Column(String, unique=True, nullable=False)
    user_question = Column(Text, nullable=False)
    model_name = Column(String, nullable=True)
    model_version = Column(String, nullable=True)
    prompt_version = Column(String, default="v1")
    generated_sql = Column(Text, nullable=True)
    query_parameters = Column(Text, nullable=True)
    execution_status = Column(String, nullable=False, index=True)
    execution_time_ms = Column(Integer, nullable=True)
    result_count = Column(Integer, nullable=True)
    result_snapshot = Column(Text, nullable=True)
    error_message = Column(Text, nullable=True)
    created_at = Column(String, nullable=False, index=True)


class ApprovalHistory(Base):
    __tablename__ = "approval_history"

    id = Column(Integer, primary_key=True, autoincrement=True)
    txn_id = Column(String, nullable=False, index=True)
    previous_status = Column(String, nullable=True)
    new_status = Column(String, nullable=False)
    approval_action = Column(String, nullable=False)
    comments = Column(Text, nullable=True)
    created_at = Column(String, nullable=False)


class SyncLog(Base):
    __tablename__ = "sync_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    txn_id = Column(String, nullable=True, index=True)
    operation = Column(String, nullable=False)
    direction = Column(String, nullable=False)
    status = Column(String, nullable=False)
    retry_count = Column(Integer, default=0)
    error_message = Column(Text, nullable=True)
    created_at = Column(String, nullable=False)
    completed_at = Column(String, nullable=True)


class MonthlySheetHistory(Base):
    __tablename__ = "monthly_sheet_history"

    id = Column(Integer, primary_key=True, autoincrement=True)
    month_key = Column(String, unique=True, nullable=False, index=True)
    active_spreadsheet_id = Column(String, nullable=False)
    backup_spreadsheet_id = Column(String, nullable=True)
    new_spreadsheet_id = Column(String, nullable=True)
    sqlite_backup_path = Column(String, nullable=True)
    pending_copied_count = Column(Integer, default=0)
    error_details = Column(Text, nullable=True)
    is_active = Column(Integer, default=0)
    rollover_status = Column(String, nullable=False)
    created_at = Column(String, nullable=False)
    completed_at = Column(String, nullable=True)
    bills_backup_path = Column(String, nullable=True)
    bills_backup_drive_id = Column(String, nullable=True)
    sqlite_backup_drive_id = Column(String, nullable=True)
    backup_manifest = Column(Text, nullable=True)


class CategoryRule(Base):
    __tablename__ = "category_rules"

    id = Column(Integer, primary_key=True, autoincrement=True)
    keyword_or_vpa = Column(String, unique=True, nullable=False, index=True)
    default_category = Column(String, nullable=False)
    auto_ignore = Column(Integer, default=0)
    enabled = Column(Integer, default=1)
    created_at = Column(String, nullable=False)
    updated_at = Column(String, nullable=False)


class ApplicationLog(Base):
    __tablename__ = "application_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    event_type = Column(String, nullable=False)
    module = Column(String, nullable=False, index=True)
    message = Column(Text, nullable=False)
    severity = Column(String, default="INFO", index=True)
    payload = Column(Text, nullable=True)
    created_at = Column(String, nullable=False)


class Budget(Base):
    __tablename__ = "budgets"

    id = Column(Integer, primary_key=True, autoincrement=True)
    month_key = Column(String, nullable=False, index=True)  # YYYY-MM
    category = Column(String, nullable=False, index=True)
    amount_limit = Column(Float, nullable=False)
    created_at = Column(String, nullable=False)
    updated_at = Column(String, nullable=False)


class AppSetting(Base):
    __tablename__ = "app_settings"

    key = Column(String, primary_key=True)
    value = Column(String, nullable=False)
    updated_at = Column(String, nullable=False)
