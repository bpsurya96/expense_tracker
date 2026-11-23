# User Experience & Product Design Specification: ezExpense

## Executive Summary

This document specifies the end-to-end product design, screen layouts, design system, and user journeys for the modernized ezExpense application.

The core design mandate is to **make personal bookkeeping effortless for non-technical users**. A user must never be forced to understand SQLite, Google Sheets, Drive APIs, Python scripts, database columns, cron jobs, or AI prompts. All technical complexity is encapsulated behind a warm, consumer-grade visual interface with clear navigation, reassuring feedback, and simple language.

---

## 1. Design Philosophy & Design System

### 1.1 Aesthetic & Visual Identity
The visual identity evolves the beloved ezBookkeeping warm minimalist theme into a modern design system using Tailwind CSS and shadcn/ui:
- **Base Background**: Warm Cream Canvas (`#fbf9f5`).
- **Surface & Cards**: Crisp Warm White (`#ffffff`) with subtle 1px border (`#ebe4d8`) and soft elevation shadow (`0 2px 8px rgba(0,0,0,0.02)`).
- **Brand Accent**: Terracotta (`#c26d3d`), evoking warmth, craft, and grounded stability.
- **Success Tone**: Sage Forest (`#2d7a4f`) for approved status and healthy budgets.
- **Warning Tone**: Warm Amber (`#d97706`) for pending reviews and near-limit budgets.
- **Error Tone**: Soft Crimson (`#dc2626`) for overspending alerts and mismatches.
- **Typography**: `Plus Jakarta Sans` or `Inter`, emphasizing legibility, rounded numerals, and clear hierarchy.

### 1.2 UX Principles for Non-Technical Users
1. **Plain Language Only**: No developer or database terminology.
   - Use *"Awaiting Your Review"* instead of `"status = PENDING_APPROVAL"`.
   - Use *"Receipt Total"* instead of `"ai_bill_amount"`.
   - Use *"Save to Cloud Backup"* instead of `"sync_logs: SQLITE_TO_SHEETS"`.
2. **Reassuring Feedback & Guardrails**:
   - Every destructive action (e.g. deleting an expense, restoring a backup) displays an explicit confirmation dialog explaining exactly what will happen.
   - Irreversible actions always create automated safety copies first.
3. **Optimistic & Instant UI**:
   - Approving an item immediately moves it from the Inbox to the Approved list with a smooth animation; network sync completes asynchronously.
4. **Helpful Empty States**:
   - When no transactions exist, show welcoming artwork and actionable buttons (`[+ Add Your First Expense]`, `[Connect Telegram]`) rather than empty gray boxes.
5. **Mobile-Friendly Everywhere**:
   - Fully responsive layout: on desktop, a clean sidebar with persistent navigation; on mobile, an intuitive bottom navigation bar and touch-friendly action sheets.

---

## 2. Comprehensive Screen-by-Screen Specifications

```text
┌─────────────────────────────────────────────────────────────────────────────┐
│                           APPLICATION NAVIGATION                            │
├─────────────┬─────────────┬─────────────┬─────────────┬─────────────┬───────┤
│  Dashboard  │  Expenses   │    Inbox    │ AI Assistant│   Reports   │More...│
│    (🏠)     │    (💳)     │  (📥) [3]   │    (🧠)     │    (📊)     │ (⚙️)  │
└─────────────┴─────────────┴─────────────┴─────────────┴─────────────┴───────┘
```

---

### Screen A: Home Dashboard

**Goal**: Deliver a 5-second snapshot of personal finances, budget health, and pending actions without cognitive overload.

#### 1. Top Greeting & Action Header
- Warm personalized greeting: *"Good evening, Surya • November 2026"*
- Quick action button: `[+ Add Expense]` (opens instant expense modal).
- Month selector pill: Quick switcher between current month and previous months.

#### 2. Hero KPI Cards (4-Column Grid)
- **Card 1: Total Spent This Month**: Large formatted currency (e.g., `₹24,850`), with a sub-metric comparison: *"₹2,100 less than last month at this time"*.
- **Card 2: Remaining Budget**: Visual progress bar showing remaining balance (e.g., `₹15,150 left of ₹40,000`). Color shifts from Sage Green (<75%) to Amber (75-90%) to Crimson (>100%).
- **Card 3: Pending Approval**: Eye-catching alert badge (e.g., `3 items need review`) with a one-click button: `[Review Inbox →]`.
- **Card 4: System Health & Backup**: Reassuring status badge: `✅ All data backed up` • *"Last backup: Today at 02:00 AM"*.

#### 3. Monthly Spending Wave Trend
- Smooth spline area chart (Recharts) plotting cumulative daily spend for the current month against the previous month.
- Hover tooltip shows exact daily expenditure and merchant highlights.

#### 4. Category Spending Breakdown & Ranking
- Horizontal progress bars for top spending categories:
  - 🛒 Groceries: ₹11,200 (45%)
  - 🍽️ Food & Dining: ₹5,400 (22%)
  - 🚗 Travel & Fuel: ₹3,100 (12%)
  - 💡 Utilities: ₹2,800 (11%)
  - 📦 Shopping: ₹2,350 (10%)
- Clicking any category filters the transactions view instantly.

#### 5. Recent Activity Feed
- List of the 5 most recent transactions with merchant logos/emojis, category badge, payment mode (`UPI` / `Card`), date, and amount.
- Quick link: *"View all 42 transactions →"*

#### 6. Smart AI Insights Widget
- A compact, high-value card showing a proactive observation generated by the Financial Insights Agent:
  > *"💡 **Insight**: You spent ₹3,200 on quick-commerce deliveries (Zepto & Blinkit) this week, which is 25% higher than your weekly average. [See Breakdown]"*

---

### Screen B: Expenses (Ledger & Management)

**Goal**: Complete, frictionless control over historical and current expenses with search, multi-faceted filtering, and manual creation.

#### 1. Filter & Search Toolbar
- **Search Bar**: Instant typeahead searching across merchants, notes, and parsed receipt items (e.g. searching *"Milk"* reveals Zepto orders containing milk).
- **Date Range Picker**: Quick filters (`This Month`, `Last Month`, `Last 90 Days`, `Custom Range`).
- **Category Dropdown**: Multi-select category filter.
- **Payment Mode Filter**: `All`, `UPI`, `Card`, `Cash`, `NetBanking`.
- **Has Receipt Filter**: Toggle to see expenses with attached bills.

#### 2. Transaction Ledger (Date-Grouped)
- Grouped by date (e.g. `Today - Monday, Nov 23`, `Yesterday - Sunday, Nov 22`).
- Each row displays:
  - Merchant name (cleaned, e.g. *"Blinkit"*, not raw bank SMS text).
  - Category pill with emoji (e.g. `🛒 Groceries`).
  - Payment mode tag (`UPI`).
  - Brief description or user note.
  - Receipt thumbnail icon if a bill is attached (clicking opens receipt viewer).
  - Amount in bold (₹796.00).
  - Action menu (`···`): Edit, View Receipt, Delete.

#### 3. Add / Edit Expense Modal (User-Friendly Form)
- **Amount**: Large numeric input with currency symbol (`₹`).
- **Date**: Defaults to today, quick button for yesterday.
- **Merchant**: Typeahead input with autofill suggestions from past merchants.
- **Category**: Visual grid of category buttons with icons.
- **Payment Mode**: Toggle group (`UPI`, `Credit Card`, `Debit Card`, `Cash`).
- **Note**: Optional text description.
- **Receipt Upload**: Drag-and-drop zone for photos/PDFs. Shows instant thumbnail preview with an option: *"Auto-fill fields from receipt using AI"*.

#### 4. Receipt & Line-Item Inspector Drawer
- Clicking any transaction with an attached receipt slides out a side drawer:
  - High-resolution receipt image preview (with zoom and pan).
  - Google Drive storage location.
  - Parsed Line Items Table:
    - *Item Name* (e.g. "Amul Taaza Milk 500ml")
    - *Category* ("Dairy")
    - *Quantity & Unit* ("2 pcs")
    - *Price* ("₹72.00")
  - Verification check: Grand total comparison (`Receipt: ₹796.00` vs `Bank Debit: ₹796.00` • `Match ✅`).

---

### Screen C: Inbox and Approval Triage

**Goal**: Make approving automated bank SMS expenses effortless, rapid, and transparent.

#### 1. Triage Summary Bar
- Displays pending count: *"3 transactions awaiting your confirmation"*.
- One-click bulk action: `[✅ Approve All 3 Clean Transactions]`.

#### 2. Interactive Approval Cards (Human-in-the-Loop)
Each pending card provides full context:
```text
┌────────────────────────────────────────────────────────────────────────┐
│ 🛒 Blinkit                                                   ₹420.00   │
│ Bank SMS: Debited for ₹420 at BLINKIT via UPI on 23 Nov                │
├────────────────────────────────────────────────────────────────────────┤
│ 💡 AI Suggestion: Groceries (Confidence: High 98%)                     │
│ 📸 Receipt Attached: YYYY-MM-DD_420_Blinkit.jpg [View ↗]              │
│ 🛒 Line Items (3): Milk (₹72), Brown Bread (₹45), Lay's (₹40) + more   │
│                                                                        │
│ Status: Match OK (Receipt total matches bank debit)                    │
├────────────────────────────────────────────────────────────────────────┤
│ [✏️ Edit Details]            [❌ Ignore / Not a Spend]   [✅ Approve Spend] │
└────────────────────────────────────────────────────────────────────────┘
```

#### 3. Clear Mismatch Explanation
- If the printed receipt amount differs from the SMS amount (e.g., ₹450 on bill vs ₹420 on bank SMS due to a coupon), the card displays an Amber alert:
  > *"⚠️ **Amount Discrepancy**: Receipt shows ₹450.00, but your bank was debited ₹420.00 (likely a ₹30 discount). We will record the actual bank debit of ₹420.00."*
- User can toggle which amount to record with a single click.

---

### Screen D: AI Financial Assistant

**Goal**: A conversational partner grounded strictly in verified financial data, avoiding hallucinations and providing clear answers.

#### 1. Conversational Chat Layout
- Clean chat stream with user bubbles and assistant responses.
- Streaming responses with real-time typing indicators.

#### 2. Grounded Answers with Interactive Citations
- When the assistant answers *"You spent ₹4,250 on dining out in November"*, it displays clickable chips referencing the underlying transactions.
- Clicking any transaction chip opens the exact transaction record.

#### 3. Suggested Question Prompts (Starter Chips)
- *"How much did I spend on Groceries this month?"*
- *"Compare this month's spending with last month."*
- *"What were my top 5 biggest expenses recently?"*
- *"Did I receive my electricity bill this month?"*
- *"Am I on track with my monthly budget?"*

#### 4. Auto-Generated Interactive Visualizations
- If a query compares categories or time periods, the assistant embeds a dynamic interactive chart (bar chart, donut, or trend line) directly inside the chat response.

---

### Screen E: Reports & Analytics

**Goal**: Executive-level financial understanding with export capabilities.

#### 1. Scope & Period Selector
- Switch between Monthly, Quarterly, Yearly, or Custom range.

#### 2. Spending Treemap & Category Drilldown
- Interactive hierarchical Treemap:
  - Top level: Category (`Groceries`, `Food`, `Utilities`).
  - Second level: Merchant (`Zepto`, `Blinkit`, `Swiggy`).
  - Third level: Micro-items (`Milk`, `Vegetables`, `Bakery`).

#### 3. Merchant Spending Breakdown
- Ranked list of top merchants with visit count, average spend, and total amount.

#### 4. Export Capabilities (One-Click)
- `[📊 Export to Excel (.xlsx)]`
- `[📑 Export to CSV]`
- `[📄 Download Monthly PDF Summary]`

---

### Screen F: Budget Management

**Goal**: Proactive, stress-free spending limits without complex spreadsheet formulas.

#### 1. Overall Monthly Budget Pace
- Circular or linear pacing gauge showing days elapsed vs budget spent:
  - *"Day 23 of 30 (76% of month elapsed)"*
  - *"Spent: ₹24,850 of ₹35,000 budget (71% utilized)"*
  - Health badge: `On Track 🎯` (under-pacing by ₹1,750).

#### 2. Category Budget Limit Cards
- Cards for each budgeted category with visual progress bars:
  - 🛒 **Groceries**: ₹11,200 / ₹12,000 `(93% - Warning ⚠️)`
  - 🍽️ **Dining**: ₹5,400 / ₹8,000 `(67% - Healthy ✅)`
  - 🛍️ **Shopping**: ₹6,100 / ₹5,000 `(122% - Over Budget 🚨)`
- Quick button on each card: `[Adjust Limit]`.

#### 3. Smart Notifications & Alert Settings
- Toggles to receive Telegram alerts when:
  - Any category reaches 80% of limit.
  - Any single expense exceeds ₹5,000.
  - Month-end budget rollover completes.

---

### Screen G: Backup & Data Management (Zero Technical Jargon)

**Goal**: Make data safety transparent, verifiable, and stress-free.

#### 1. Safe Health Dashboard
```text
┌────────────────────────────────────────────────────────────────────────┐
│ 🛡️ Data Safety & Cloud Backup Status                                   │
├────────────────────────────────────────────────────────────────────────┤
│ ✅ Backup Status: Fully Protected & Verified                           │
│ 📅 Last Successful Backup: Today, 23 Nov 2026 at 02:00 AM IST          │
│ ☁️ Cloud Destination: Google Drive (Backups/2026/11)                   │
│ 💾 Local Copies: 3 Historical Snapshots Available                      │
│                                                                        │
│ [ 📦 Backup Everything Now ]               [ 🔍 Inspect Backup Files ] │
└────────────────────────────────────────────────────────────────────────┘
```

#### 2. One-Click "Backup Everything Now" Workflow
1. User clicks `[Backup Everything Now]`.
2. A reassuring modal displays a live checklist with checkmarks:
   - `[✔] Creating local database snapshot...`
   - `[✔] Checking database integrity (PRAGMA quick_check)...`
   - `[✔] Archiving receipt photos into verified ZIP package...`
   - `[✔] Uploading backup copy to Google Drive...`
   - `[✔] Verified SHA-256 checksums match.`
3. Modal displays: *"Backup complete! Your financial records are 100% secure."*

#### 3. Guided Disaster Recovery Wizard (With Pre-Flight Safety)
- Step 1: Select month to restore (`November 2026`).
- Step 2: Choose target components (`Database Records`, `Receipt Photos`, `Spreadsheet Ledger`).
- Step 3: Run **Safe Dry-Run Inspection**: Checks row counts and backup integrity without touching active data.
- Step 4: System creates an **automated pre-restore safety copy** of current data.
- Step 5: Restore completes cleanly with a confirmation report.

---

### Screen H: Settings

**Goal**: Simple, modular configuration with technical details safely tucked into an advanced toggle.

#### 1. General Preferences
- Primary Currency: Dropdown (default: `₹ - Indian Rupee (INR)`).
- Date Format: `DD/MM/YYYY` or `YYYY-MM-DD`.
- Week Starts On: `Monday` or `Sunday`.

#### 2. Manage Spending Categories
- List of active categories with color pickers and emoji icons.
- Add new custom category button (`[+ Add Category]`).

#### 3. Integrations Status Cards
- **Telegram Bot**: `Connected ✅` • Chat ID `******` • `[Send Test Message]`.
- **Google Drive**: `Connected ✅` • Folder `Bills/` • `[Verify Connection]`.
- **Google Sheets**: `Active ✅` • Current Sheet: `Expense_Tracker_2026_11`.

#### 4. AI & Model Configuration
- Simplified dropdown:
  - *Standard Mode (Fast & Light - 3B Model)*
  - *Advanced Reasoning Mode (Recommended - 7B Model)*
- Status badge: `Ollama Local Service Connected (localhost:11434)`.

---

## 3. End-to-End User Journeys

### Journey 1: Receiving a Bank SMS & Instant Telegram / Web Triage
1. User pays ₹796 at DMART using UPI on phone.
2. Android bank SMS arrives; MacroDroid forwards JSON to Google Apps Script.
3. Apps Script appends row to Google Sheet `Inbox Queue` as `WAITING_INPUT`.
4. Telegram Bot sends a card: *"₹796 paid to DMART. Reply with receipt photo or note (or do nothing)."*
5. User takes photo of paper receipt and replies in Telegram.
6. Local worker polls, resizes image, runs Ollama receipt vision, extracts 8 line items, files bill in Google Drive, and marks row `PENDING_APPROVAL`.
7. User opens the ezExpense web app. The **Inbox** badge shows `[1]`.
8. User clicks `[Approve Spend]`. Row moves instantly to `Approved`.

### Journey 2: Adding a Cash Expense with Receipt
1. User pays ₹350 cash for pharmacy medicine.
2. User opens ezExpense mobile browser and taps `[+ Add Expense]`.
3. User snaps a photo of the pharmacy bill.
4. AI Receipt Agent reads merchant ("Apollo Pharmacy"), amount ("₹350"), and items ("Paracetamol", "Bandage").
5. Form auto-fills in 2 seconds. User reviews and taps `[Save Expense]`.

### Journey 3: Asking the AI Assistant a Natural Language Question
1. User taps the **AI Assistant** tab.
2. User types: *"How much did I spend on groceries this month compared to last month?"*
3. The Agent Supervisor selects the Financial Insights Agent.
4. Agent runs verified read-only SQL queries on `transactions` for both months.
5. Assistant replies with grounded facts:
   > *"In November 2026, you spent **₹11,200** on Groceries across 14 transactions. In October 2026, you spent **₹9,850** across 12 transactions. Your grocery spending has **increased by ₹1,350 (13.7%)**, primarily due to larger orders at DMART. [View Transactions]"*
6. Embedded bar chart visually displays the comparison.
