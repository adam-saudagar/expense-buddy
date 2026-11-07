# Admin Financial Analytics Dashboard — Implementation Plan

This document outlines the detailed architecture, data flow, and phased implementation plan for the **Admin Financial Analytics Dashboard** in Expense Buddy.

---

## 1. Feature Specifications

All analytics are computed and displayed normalized in **EUR (€)**. Non-EUR accounts and transactions are converted using the live exchange rates in the workbook's `Currency` table (`Exchange Rate (to Base)` where EUR = 1.0).

### 1.1 Core Features

1. **Current Remaining Budget & Burn Gauge**
   - **Metric & Visual**: Displays current monthly budget allowance, total spend to date, remaining budget balance, and days remaining in the billing month.
   - **Calculations**: Evaluated from the latest monthly budget allowance and cumulative expenses in EUR for the current month.
   - **Status Indicators**:
     - Color-coded badge: Green (Safe / On Track), Amber (Warning / High Burn), Red (Over Budget).

2. **Interactive Expense Categories Pie / Donut Chart with Drill-Down**
   - **Visual**: Responsive Chart.js Donut chart with modern dark-mode palette, hovering highlights, and category legends.
   - **Time Filters**:
     - **Quick Month Selectors**: Pills for recent months (e.g. *Nov 2026*, *Oct 2026*, *Sep 2026*, etc.).
     - **Standard Ranges**: *Last 7 Days*, *Last 30 Days*, *Last 3 Months*, *Last 6 Months*, *This Year (YTD)*, *All Time*.
     - **Custom Date Range**: From date to date picker.
   - **Interactive Drill-Down**: Clicking any slice in the chart triggers an asynchronous HTMX load into an adjacent `#category-transactions` container showing the exact transactions that contributed to that category in the selected timeframe.

3. **Net Worth Over Time Timeline with Timestamp Drill-Down**
   - **Visual**: Smooth gradient line/area chart tracking Net Worth in EUR chronologically.
   - **Methodology**:
     - Evaluates initial account balances in EUR from the `Accounts` table.
     - Sequentially applies all chronological transactions (income, expense, and transfers). Payable is a liability; Current, Receivable, and Saving are assets. Net worth is the sum of all balances, so payable debt reduces net worth.
     - Aggregates daily/periodic snapshots.
   - **Interactive Timestamp Selection**: Clicking any point or date on the timeline triggers an HTMX fetch displaying the specific transactions that occurred on that date/timestamp.

---

### 1.2 Additional Analytics Features

4. **Budget Burn-Rate & Projected Month-End Run-Rate Forecast**
   - **Daily Allowable vs. Actual**: Compares target daily spend (`remaining_budget / days_left`) vs. actual average daily spend (`month_spend_to_date / days_passed`).
   - **Forecast**: Projects month-end total spend and expected surplus/deficit if spending continues at the current pace.
   - **Runway Metric**: Days of budget remaining at current burn rate.

5. **Monthly Cash Flow & Savings Rate (Income vs. Expense vs. Net Saved)**
   - **Visual**: Grouped bar chart comparing Total Monthly Income (EUR) vs. Total Monthly Expense (EUR) across the past 6–12 months, with a superimposed line for **Savings Rate %**:
     $$\text{Savings Rate} = \frac{\text{Total Income} - \text{Total Expense}}{\text{Total Income}} \times 100\%$$
   - **Impact**: Provides immediate visibility into monthly net savings velocity and identifies deficit months.

6. **Category Month-over-Month (MoM) Trend & Anomaly Detection**
   - **Metric**: Compares category spending in the currently selected month against the previous month and a rolling 3-month baseline.
   - **Visual**: Summary card listing:
     - Top rising categories (e.g., `Dining Out: +42% vs 3-mo avg ⚠️`).
     - Top declining categories (e.g., `Groceries: -15% ✅`).
     - High-spending anomaly badge flagging any category exceeding 1.5× its recent baseline.

7. **Fixed Needs vs. Discretionary Wants Breakdown (50/30/20 Framework)**
   - **Classification Mapping**: Categorizes expenses into:
     - **Needs (50%)**: Essential baseline costs (Rent, Utilities, Insurance, Healthcare, Basic Groceries).
     - **Wants (30%)**: Discretionary spending (Dining out, Entertainment, Shopping, Travel, Hobbies).
     - **Savings & Debt (20%)**: Net transfers to savings and debt reduction.
   - **Visual**: Horizontal segmented bar displaying actual percentage distribution vs. the target 50/30/20 guideline with actionable feedback.

---

## 2. Modules & Files Created or Modified

```text
src/
├── services/
│   └── excel_service.py              # MODIFIED: Add exchange rates cache & EUR transaction helpers
├── web/
│   ├── analytics_service.py          # NEW: Core computational engine for financial metrics
│   ├── routes/
│   │   ├── analytics.py              # NEW: Dedicated APIRouter for analytics endpoints & partials
│   │   └── dashboard.py              # MODIFIED: Add navigation tab linking to /analytics for admin
│   ├── templates/
│   │   ├── analytics.html            # NEW: Admin Analytics master layout and charts view
│   │   ├── dashboard.html            # MODIFIED: Add header navigation tab (Ledger vs. Analytics)
│   │   └── partials/
│   │       ├── analytics_drilldown.html    # NEW: HTMX partial for category/date transaction list
│   │       └── analytics_kpis.html         # NEW: HTMX partial for dynamic KPI cards refresh
tests/
└── unit/
    └── test_analytics.py             # NEW: Isolated unit tests for EUR conversions & analytics metrics
```

### Module Purpose Breakdown

1. **`src/services/excel_service.py`**:
   - `get_exchange_rates(force_refresh=False) -> Dict[str, float]`: Reads and caches the `Currency` table with a 5-minute TTL. Converts any currency to EUR (`eur_amount = amount / rate`).
   - Ensures `get_viewer_transactions` and account balance retrievals expose normalized EUR values for admin.

2. **`src/web/analytics_service.py`**:
   - Pure, deterministic calculation functions:
     - `normalize_to_eur(amount, currency, rates) -> float`
     - `compute_budget_overview(transactions, current_date) -> dict`
     - `compute_category_breakdown(transactions, start_date, end_date) -> dict`
     - `compute_net_worth_series(accounts, transactions, account_types, rates) -> list`
     - `compute_monthly_cashflow_series(transactions, months=12) -> list`
     - `compute_mom_anomalies(transactions, selected_month) -> list`
     - `compute_50_30_20_split(transactions, start_date, end_date) -> dict`

3. **`src/web/routes/analytics.py`**:
   - `GET /analytics`: Renders `analytics.html`. Enforces admin session guard (`viewer.lower() == "admin"`).
   - `GET /analytics/partials/category-transactions`: Returns `partials/analytics_drilldown.html` filtered by category and date range.
   - `GET /analytics/partials/date-transactions`: Returns `partials/analytics_drilldown.html` filtered by specific transaction date.
   - `GET /analytics/api/chart-data`: Provides pre-computed JSON datasets for Chart.js rendering upon filter changes.

4. **`src/web/templates/analytics.html`**:
   - Master analytics view extending `base.html` with Chart.js v4.
   - Glassmorphic dark-mode cards with KPI stats, donut chart, net worth timeline, cashflow bars, and 50/30/20 breakdown.
   - Client-side event listeners on chart clicks that trigger HTMX swaps into the drill-down pane.

5. **`tests/unit/test_analytics.py`**:
   - Fast, isolated unit tests validating currency normalization, net worth chronology, cash flow calculations, and 50/30/20 splits using synthetic fixtures.

---

## 3. Data Flow

```mermaid
flowchart TD
    Excel[(Office 365 Excel Tables)] -->|Currency, Accounts, Transactions, Classifications| ExcelService[ExcelService]
    ExcelService -->|Cached raw rows & exchange rates| AnalyticsService[AnalyticsService]
    
    subgraph Analytics Calculations in EUR
        AnalyticsService --> B1[Budget & Daily Burn Rate]
        AnalyticsService --> B2[Category Aggregates by Range]
        AnalyticsService --> B3[Chronological Net Worth Series]
        AnalyticsService --> B4[Cash Flow & Savings Rate]
        AnalyticsService --> B5[MoM Anomalies & Spikes]
        AnalyticsService --> B6[50/30/20 Needs vs Wants Split]
    end

    B1 & B2 & B3 & B4 & B5 & B6 --> AnalyticsRouter["FastAPI Route: /analytics"]
    
    AnalyticsRouter -->|Full Page SSR| AnalyticsHTML["analytics.html (Chart.js + HTMX)"]
    AnalyticsRouter -->|HTMX Partial Swaps| DrilldownHTML["partials/analytics_drilldown.html"]
    
    UserClick[User Clicks Pie Slice / Date Node] -->|HTMX Trigger| AnalyticsRouter
```

---

## 4. Multi-Step Implementation Plan

### Step 1: Currency Normalization & Excel Service Helpers
- Add `get_exchange_rates()` in `src/services/excel_service.py` to cache rates from the `Currency` table.
- Add helper methods to extract budget parameters (`Budget Allowance2`, `Budget Left`, and `Expense in EUR2`).
- Verify exchange rates and column indices without touching production transaction writing methods.

### Step 2: Core Analytics Computation Engine (`analytics_service.py`)
- Implement `src/web/analytics_service.py` containing modular calculation functions.
- Handle multi-currency normalization to EUR for expenses, income, transfers, and account balances.
- Build category aggregation, net worth chronological replay, monthly cashflow, burn rate, MoM comparisons, and 50/30/20 classification.
- Add unit tests in `tests/unit/test_analytics.py` with generic synthetic fixtures to verify mathematical accuracy.

### Step 3: Web Routes & HTMX Drill-Down Endpoints
- Implement `src/web/routes/analytics.py` and register it in `src/web/app.py`.
- Enforce strict admin authorization (redirect non-admins to `/`).
- Implement endpoints for:
  - Main analytics page (`/analytics`).
  - HTMX drill-down partials (`/analytics/partials/category-transactions`, `/analytics/partials/date-transactions`).

### Step 4: UI Design, Chart.js Integration & Interactivity
- Create `src/web/templates/analytics.html` with:
  - Top navigation bar toggle between **Ledger (`/`)** and **Analytics (`/analytics`)**.
  - KPI summary bar (Remaining Budget, Burn Rate, Net Worth EUR, Savings Rate %).
  - Donut chart with quick month selection pills and date range dropdown.
  - Interactive Net Worth timeline.
  - Monthly Cashflow & Savings Rate chart.
  - 50/30/20 Progress Bar and MoM Anomaly badges.
  - Dedicated drill-down transaction pane populated via HTMX when clicking chart elements.
- Update `src/web/templates/dashboard.html` with the top navigation bar so admin can seamlessly switch between ledger and analytics.

### Step 5: Verification & End-to-End Testing
- Run all unit tests (`test_analytics.py`, `test_web_helpers.py`, `test_utils.py`, `test_formatting.py`).
- Test interactive browser flows:
  - Switching date ranges and quick month pills.
  - Clicking category pie segments to inspect drill-down transactions.
  - Clicking timeline points to inspect date-specific transactions.
  - Verifying EUR conversions and alignment with live Excel data.
