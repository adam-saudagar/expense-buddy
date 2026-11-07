# Payable Dashboard Sign Reversal & Analytics Refactor

## Goal

Remove the payable double-counting in analytics and align the viewer-facing account card with receivables. Payable remains a classification in `PayableTable` and remains a **liability for analytics**, but uses the account sign convention where a **negative balance means outstanding debt** (debt is recorded as an Expense from the payable account, and repayments are transfers into it). Non-admin viewers see payable balances sign-reversed like receivables.

## Confirmed Decisions

- `PayableTable` classification stays; no workbook migration or schema versioning.
- Payable debt is a **negative** balance.
- Non-admin account card: negate the payable balance before display/status. Negative raw balance -> positive shown amount, red `Amount Due`; positive raw balance -> green `Credit / Overpaid`.
- Admin account card: normal account semantics. Positive -> green `Available`; negative -> red `Overdrawn`.
- Net KPI adds each account's raw balance. Non-admin still subtracts only receivables; admin no longer subtracts payables.
- Analytics classification: **Payable is a liability; Current, Receivable, and Saving are assets.** Net worth is the sum of all balances:
  - `assets_eur` = signed sum of non-payable (current / receivable / saving) balances.
  - `liabilities_eur` = negated signed sum of payable balances (positive for debt, negative for credit).
  - `net_eur = assets_eur - liabilities_eur`, which equals the sum of all balances.
- Transaction flow direction for payables: no change. The existing default (expense from payable -> `outgoing`, income to payable -> `incoming`) already matches the sign-reversed payable perspective.

## Files and Changes

### 1. `src/services/excel_service.py` — `get_viewer_accounts`

- Compute a display value for each account:
  - Admin: `display_balance = balance`.
  - Non-admin `payable`: `display_balance = -balance`.
  - All other non-admin types: `display_balance = balance`.
- Use `display_balance` for zero/positive/negative branching and for `color` / `status_label`.
- Admin:
  - `is_positive_good = True` for every type.
  - Remove payable-only status branches. Receivable keeps `Receivable` / `Overpaid`; every other type uses `Available` / `Overdrawn`.
- Non-admin:
  - `is_positive_good = False` for both `recievable` and `payable`.
  - `recievable` and `payable` both use `Amount Due` when display balance is positive and `Credit / Overpaid` when negative.
  - Other types keep `Available` / `Overdrawn`.
- Return raw `current_balance` unchanged (used by KPI totals and analytics) plus a new `display_balance` field for the account card.

### 2. `src/web/templates/partials/accounts_grid.html`

- In the current balance block, render `acc.display_balance` instead of `acc.current_balance`.
- Keep the existing Payable icon and type badge: the account is still classified as payable, only its balance presentation changes.

### 3. `src/web/helpers.py` — `compute_currency_totals`

- Remove the admin `payable` deduction so admin adds every raw balance.
- Keep non-admin behavior: subtract `recievable`, add every other type as-is (including a negative payable balance).
- Update the docstring to describe the new perspective rules.

### 4. `src/web/analytics_service.py` — `compute_net_worth_series`

- Keep `acc_types` so each account is classified by `account_type`.
- Replace `calculate_total_net` with a classification-based split:
  - Convert each balance to EUR first.
  - `payable`: add `-bal_eur` to `liabilities_eur` (negative payable debt -> positive liability; positive credit -> negative liability).
  - `current` / `recievable` / `saving` / any other type: add `bal_eur` to `assets_eur`.
  - `net_eur = assets_eur - liabilities_eur`, which equals the sum of all balances.
- Keep the chronological transaction replay unchanged (expense subtracts from `from_account`, income adds to `to_account`, transfer moves `amount` / `target_amount`).
- Update the function docstring and comments to state that payable is a liability, and current/receivable/saving are assets.

### 5. `tests/unit/test_analytics.py` — `test_compute_net_worth_series`

- Keep the fixture account typed `payable` but make its initial and current balances negative (`-500.0`, `-300.0`) to prove payable is still classified as a liability while the negative balance represents debt.
- Expected values:
  - After 2026-11-03: non-payable assets `3500`, payable liabilities `500`, net `3000`.
  - Current: non-payable assets `3700`, payable liabilities `300`, net `3400`.
  - Assert `current_assets` and `current_liabilities` explicitly.

### 6. Documentation updates

- `README.md`: replace the payable bullet with the new sign convention and viewer/admin behavior; remove `To Receive` from the badge list.
- `.kilo/skills/expense-buddy/SKILL.md`: update the web perspective rules for non-admin and admin payable handling. Keep `PayableTable` in the table list.
- `.agents/skills/expense-buddy/SKILL.md`: mirror the same skill update.
- `docs/plans/admin_analytics_plan.md`: update the net-worth methodology line to the classification-based model (payable liability; current/receivable/saving assets; net = sum of all balances).

## Data Flow and Edge Cases

- Non-admin payable raw `-500`: `display_balance` is `500`, card is red `Amount Due`; KPI adds `-500` so the viewer net drops; analytics counts `500` in liabilities.
- Non-admin payable raw `500` (credit/prepaid): `display_balance` is `-500`, card is green `Credit / Overpaid`; KPI adds `500`; analytics records a `-500` liability (credit) and net worth rises by `500`.
- Zero payable balance: neutral `Settled`.
- Multi-currency: unchanged; analytics converts each balance to EUR before the classification split.
- Admin payable raw `-500`: card shows `-€500` red `Overdrawn`; net worth drops by the debt.
- Mixed payable accounts summing to a net credit: the liability value is negative, keeping `net_worth = sum of all balances`.
- Existing `format_currency` hides negative signs for non-admin, so `display_balance` only needs to drive color/status and the rendered magnitude.

## Validation

```bash
.venv/bin/python3 -m unittest discover -s tests/unit
```

Optional live classification check (PayableTable is still recognized):

```bash
PYTHONPATH=. .venv/bin/python3 tests/integration/test_account_types.py
```

Manual checks:

- Non-admin viewer with a payable account at `-500`: red `Amount Due`, KPI net reduced.
- Admin: payable account at `-500` shows red `Overdrawn`, analytics net worth lower and liabilities `500`.
- A payable account at `+100` shows green `Credit / Overpaid` for the viewer; analytics treats it as a negative liability so net worth still equals the sum of balances.

## Risks

- `current_balance` must stay raw; only `display_balance` is negated for non-admin payables. Changing `current_balance` would corrupt KPI totals and analytics.
- The payable type badge remains visible even though status labels no longer say `Payable`.
- No migration is included; existing workbook rows and `PayableTable` data are untouched.
