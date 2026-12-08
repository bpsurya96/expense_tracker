"""
SQLAlchemy 2.0 Declarative Models
Maps to all 9 existing tables in SQLite with 100% schema parity, plus Budget model.
"""

from sqlalchemy import (
    Column, String, Float, Integer, Text, ForeignKey
)
from sqlalchemy.orm import relationship

from backend.core.database import Base


class Category(Base):
    __tablename__ = "categories"

    category_id = Column(String, primary_key=True, index=True)
    category_name = Column(String, nullable=False)
    normalized_name = Column(String, unique=True, nullable=False, index=True)
    is_system = Column(Integer, nullable=False, default=0)
    is_active = Column(Integer, nullable=False, default=1, index=True)
    created_at = Column(String, nullable=False)
    updated_at = Column(String, nullable=False)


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
    category_id = Column(String, ForeignKey("categories.category_id", onupdate="CASCADE"), nullable=True, index=True)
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
    receipt_items_total = Column(Float, nullable=True)
    receipt_fees_total = Column(Float, nullable=True)
    receipt_discount_total = Column(Float, nullable=True)
    receipt_mismatch_amount = Column(Float, nullable=True)
    receipt_mismatch_flag = Column(Integer, default=0)
    receipt_id = Column(String, nullable=True, index=True)
    receipt_number = Column(String, nullable=True)
    receipt_image_path = Column(Text, nullable=True)
    bank_name = Column(String, nullable=True)
    masked_account = Column(String, nullable=True)
    sms_txn_type = Column(String, nullable=True)
    sms_txn_time = Column(String, nullable=True)

    # Relationships
    bill_items = relationship("BillItem", back_populates="transaction", cascade="all, delete-orphan")


class BillItem(Base):
    __tablename__ = "bill_items"

    item_id = Column(String, primary_key=True, index=True)
    txn_id = Column(String, ForeignKey("transactions.txn_id", ondelete="CASCADE"), nullable=False, index=True)
    item_name = Column(String, nullable=False, index=True)
    original_description = Column(Text, nullable=True)
    normalized_name = Column(String, nullable=True, index=True)
    product_id = Column(String, ForeignKey("products.product_id", ondelete="SET NULL"), nullable=True, index=True)
    brand = Column(String, nullable=True)
    variant = Column(String, nullable=True)
    category = Column(String, nullable=False, default="Misc", index=True)
    category_id = Column(String, ForeignKey("categories.category_id", onupdate="CASCADE"), nullable=True, index=True)
    quantity = Column(Float, default=1.0)
    unit = Column(String, default="pcs")
    normalized_quantity = Column(Float, nullable=True)
    normalized_unit = Column(String, nullable=True)
    unit_price = Column(Float, nullable=True)
    original_amount = Column(Float, nullable=True)
    item_discount = Column(Float, default=0.0)
    item_tax = Column(Float, nullable=True)
    line_price = Column(Float, nullable=False)
    item_type = Column(String, default="PRODUCT", index=True)
    ai_confidence = Column(Float, nullable=True)
    extraction_source = Column(String, default="ai_receipt")
    uncertain_flag = Column(Integer, default=0)
    verified_by_user = Column(Integer, default=0)
    receipt_id = Column(String, nullable=True, index=True)
    bill_link = Column(Text, nullable=True)
    pack_size = Column(String, nullable=True)
    match_confidence = Column(Float, nullable=True)
    match_reason = Column(Text, nullable=True)
    matching_candidates_json = Column(Text, nullable=True)
    created_at = Column(String, nullable=True)
    updated_at = Column(String, nullable=True)

    transaction = relationship("Transaction", back_populates="bill_items")
    product = relationship("Product", back_populates="bill_items")


class ReceiptRecord(Base):
    __tablename__ = "receipts"

    receipt_id = Column(String, primary_key=True, index=True)
    txn_id = Column(String, ForeignKey("transactions.txn_id", ondelete="SET NULL"), nullable=True, index=True)
    status = Column(String, nullable=False, default="EXTRACTED_PREVIEW")
    file_paths = Column(Text, nullable=True)
    original_filename = Column(String, nullable=True)
    mime_type = Column(String, nullable=True)
    content_hash = Column(String, nullable=True, index=True)
    raw_extracted_text = Column(Text, nullable=True)
    original_ai_json = Column(Text, nullable=True)
    confirmed_json = Column(Text, nullable=True)

    merchant_name = Column(String, nullable=True)
    merchant_address = Column(Text, nullable=True)
    receipt_number = Column(String, nullable=True)
    invoice_date = Column(String, nullable=True)
    invoice_time = Column(String, nullable=True)
    gstin = Column(String, nullable=True)
    payment_method = Column(String, nullable=True)
    linked_account_or_card = Column(String, nullable=True)
    transaction_category = Column(String, nullable=True)
    category_id = Column(String, ForeignKey("categories.category_id", onupdate="CASCADE"), nullable=True, index=True)

    subtotal = Column(Float, nullable=True)
    total_discount = Column(Float, nullable=True)
    taxable_amount = Column(Float, nullable=True)
    cgst = Column(Float, nullable=True)
    sgst = Column(Float, nullable=True)
    igst = Column(Float, nullable=True)
    other_taxes = Column(Float, nullable=True)
    tax_inclusive = Column(Integer, nullable=True)
    delivery_charge = Column(Float, nullable=True)
    handling_charge = Column(Float, nullable=True)
    packaging_charge = Column(Float, nullable=True)
    platform_fee = Column(Float, nullable=True)
    other_charges = Column(Float, nullable=True)
    round_off = Column(Float, nullable=True)
    grand_total = Column(Float, nullable=True)
    amount_paid = Column(Float, nullable=True)
    balance_due = Column(Float, nullable=True)

    discount_breakdown_json = Column(Text, nullable=True)
    item_discounts_total = Column(Float, default=0.0)
    receipt_discounts_total = Column(Float, default=0.0)
    computed_expected_total = Column(Float, nullable=True)
    reconciliation_diff = Column(Float, nullable=True)
    reconciliation_ok = Column(Integer, default=1)
    ai_confidence = Column(Float, nullable=True)
    review_required = Column(Integer, default=0)
    flags_json = Column(Text, nullable=True)
    ocr_status = Column(String, nullable=True)
    ocr_json = Column(Text, nullable=True)
    field_sources_json = Column(Text, nullable=True)
    reconciliation_details_json = Column(Text, nullable=True)
    created_at = Column(String, nullable=False)
    updated_at = Column(String, nullable=False)
    confirmed_at = Column(String, nullable=True)


class Product(Base):
    __tablename__ = "products"

    product_id = Column(String, primary_key=True, index=True)
    canonical_name = Column(String, nullable=False, index=True)
    variant = Column(String, nullable=False, default="")
    brand = Column(String, nullable=False, default="")
    category = Column(String, nullable=False, default="Misc", index=True)
    category_id = Column(String, ForeignKey("categories.category_id", onupdate="CASCADE"), nullable=True, index=True)
    default_unit = Column(String, nullable=False, default="pcs")
    pack_size = Column(String, nullable=False, default="")
    needs_review = Column(Integer, default=0)
    embedding_json = Column(Text, nullable=True)
    embedding_model = Column(String, nullable=True)
    embedding_updated_at = Column(String, nullable=True)
    created_at = Column(String, nullable=False)
    updated_at = Column(String, nullable=False)

    bill_items = relationship("BillItem", back_populates="product")
    aliases = relationship("ProductAlias", back_populates="product", cascade="all, delete-orphan")


class ProductAlias(Base):
    __tablename__ = "product_aliases"

    id = Column(Integer, primary_key=True, autoincrement=True)
    alias_text = Column(String, nullable=False)
    normalized_alias = Column(String, unique=True, nullable=False, index=True)
    product_id = Column(String, ForeignKey("products.product_id", ondelete="CASCADE"), nullable=False, index=True)
    brand = Column(String, nullable=True)
    variant = Column(String, nullable=True)
    category = Column(String, nullable=True, index=True)
    category_id = Column(String, ForeignKey("categories.category_id", onupdate="CASCADE"), nullable=True, index=True)
    source = Column(String, default="system")
    confidence = Column(Float, default=1.0)
    usage_count = Column(Integer, default=1)
    created_at = Column(String, nullable=False)
    updated_at = Column(String, nullable=False)

    product = relationship("Product", back_populates="aliases")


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
    category_id = Column(String, ForeignKey("categories.category_id", onupdate="CASCADE"), nullable=True, index=True)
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


class MonthlyBudget(Base):
    __tablename__ = "monthly_budgets"

    id = Column(Integer, primary_key=True, autoincrement=True)
    month_key = Column(String, unique=True, nullable=False, index=True)  # YYYY-MM
    budget_amount = Column(Float, nullable=False)
    notes = Column(Text, nullable=True)
    created_at = Column(String, nullable=False)
    updated_at = Column(String, nullable=False)


class AppSetting(Base):
    __tablename__ = "app_settings"

    key = Column(String, primary_key=True)
    value = Column(String, nullable=False)
    updated_at = Column(String, nullable=False)


class AIModelUsageLog(Base):
    __tablename__ = "ai_model_usage_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    request_id = Column(String, nullable=False, index=True)
    agent_name = Column(String, nullable=False, index=True)
    model_role = Column(String, nullable=False, index=True)
    actual_model_name = Column(String, nullable=False, index=True)
    configured_model_name = Column(String, nullable=True)
    task_type = Column(String, nullable=False)
    requested_at = Column(String, nullable=False)
    completed_at = Column(String, nullable=False, index=True)
    duration_ms = Column(Integer, nullable=False)
    success = Column(Integer, nullable=False)
    error_category = Column(String, nullable=True)
    error_message = Column(Text, nullable=True)
    retry_count = Column(Integer, default=0)
    input_tokens = Column(Integer, nullable=True)
    output_tokens = Column(Integer, nullable=True)
    fallback_used = Column(Integer, default=0)
