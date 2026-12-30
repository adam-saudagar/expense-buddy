# Implementation Plan: Category Monthly Expense Chart

## Branch
`feat/category-monthly-chart` (created from clean `main`)

## Steps

### Step 1: Add `CategoryMonthlySeries` dataclass
**File:** `src/models/analytics.py`
- Add a frozen dataclass with fields: `months: List[str]`, `labels: List[str]`, `expense: List[float]`, `total_eur: float`

### Step 2: Add `compute_category_monthly_series()` function
**File:** `src/web/analytics_service.py`
- Filter transactions by category (case-insensitive) and `TransactionKind.EXPENSE`
- Aggregate amount_eur per `YYYY-MM`
- Return a `CategoryMonthlySeries` for the last N months (default 12)
- If no data, return empty lists with total_eur=0.0

### Step 3: Pass monthly series to drill-down template
**File:** `src/web/routes/analytics.py`
- In `partial_category_transactions`, compute `compute_category_monthly_series()` and add `category_monthly_series` to template context
- Also add a `category_name` field for the chart title

### Step 4: Add chart canvas and JS to drill-down partial
**File:** `src/web/templates/partials/analytics_drilldown.html`
- Add a bar chart section above the groups/transactions table
- Include a `<canvas id="categoryMonthlyChart">` and inline JS to render it
- Use the same dark-theme Chart.js styling as the main page
- Handle the empty-data case

## Verification
1. `.venv/bin/python3 -m pytest tests/ -q` — existing tests still pass
2. Start web portal, open analytics, click a category → monthly chart renders above the transaction table
3. Chart shows 12 bars, one per month, with the category name as title
4. No console errors