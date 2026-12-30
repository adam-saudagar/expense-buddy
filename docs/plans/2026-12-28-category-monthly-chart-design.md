# Category Monthly Expense Trend Chart — Design

## Problem

When drilling into a category on the analytics page, the user sees a transaction list grouped by description. There is no visualisation of how that category's spending has trended over months — whether "Groceries" is creeping up or "Transport" is dropping off.

## Solution

Add a 12-month bar chart showing the selected category's total expense per month, rendered above the transaction table in the drill-down partial.

## Design Decisions (Brainstorm)

| Question | Decision |
|---|---|
| Time window | Last 12 months — independent of the main page's date filter |
| Chart type | Bar chart (one bar per month) |
| Position | Above the transaction table, inside the drill-down card |

## Data Flow

1. User clicks a category row or donut slice → `loadCategoryDrilldown(categoryName)` fires.
2. HTMX loads `GET /analytics/partials/category-transactions?category=...&range=...`.
3. The route handler computes the transaction list (existing) **and** the monthly series via a new `compute_category_monthly_series()` function.
4. Both are passed to the partial template.
5. The partial renders a `<canvas>` element and inline JS that creates a Chart.js bar chart from the monthly data, then renders the transaction table below.

## Files to Change

### `src/models/analytics.py` — New dataclass
- `CategoryMonthlySeries`: months, labels, expense list, total.

### `src/web/analytics_service.py` — New function
- `compute_category_monthly_series(category, transactions, months_limit=12)` → filters transactions by category + kind=expense, aggregates by `YYYY-MM`, returns `CategoryMonthlySeries`.

### `src/web/routes/analytics.py` — Add data to existing partial
- In `partial_category_transactions`, compute the monthly series and pass as template context.

### `src/web/templates/partials/analytics_drilldown.html` — Chart canvas + JS
- Add a `<canvas id="categoryMonthlyChart">` above the groups/transactions section.
- Add inline JS to render the bar chart from the embedded JSON data.

## Invariants

- The chart covers the **last 12 months** of available data, computed from all transactions (not filtered by the main page's range). This gives a consistent long-term trend regardless of the active date filter.
- If the category has no expenses in the last 12 months, show an empty-state message ("No monthly data") instead of a blank chart.
- The chart re-renders on every drill-down load (HTMX replaces the entire partial content).
- Chart.js 4 UMD is already loaded on the analytics page — no additional dependency.

## Verification

- Start the web portal, open analytics, click a category → drill-down shows the monthly chart above the transaction list.
- Switch the main date range and click another category → chart still shows last 12 months.
- No Chart.js console errors.
- Existing tests still pass.