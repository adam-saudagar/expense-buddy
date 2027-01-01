from typing import Optional
from urllib.parse import urlencode

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from src.models.transaction import TransactionKind
from src.services.errors import RepositoryError
from src.web.deps import repository
from src.web.templates import templates

router = APIRouter(tags=["admin"])


def _require_admin(request: Request) -> Optional[RedirectResponse]:
    """
    Input: the incoming request whose session cookie may carry a viewer.
    Output: None for the admin session, otherwise a 303 redirect to /login when signed
    out or to / when signed in as a non-admin viewer.
    """
    viewer = request.session.get("viewer")
    if not viewer:
        return RedirectResponse(url="/login", status_code=303)
    if str(viewer).strip().lower() != "admin":
        return RedirectResponse(url="/", status_code=303)
    return None


def _redirect(
    notice: Optional[str] = None, error: Optional[str] = None
) -> RedirectResponse:
    """
    Input: an optional success notice or error message to show on the admin page.
    Output: a 303 redirect back to /admin carrying the message as query parameters.
    """
    params = {}
    if notice:
        params["notice"] = notice
    if error:
        params["error"] = error
    suffix = f"?{urlencode(params)}" if params else ""
    return RedirectResponse(url=f"/admin{suffix}", status_code=303)


@router.get("/admin", response_class=HTMLResponse)
async def admin_page(
    request: Request,
    notice: Optional[str] = None,
    error: Optional[str] = None,
):
    """Admin master-data page: renders accounts, categories, rates, viewers, aliases."""
    denied = _require_admin(request)
    if denied:
        return denied
    return templates.TemplateResponse(
        request=request,
        name="admin.html",
        context={
            "viewer": request.session.get("viewer"),
            "is_admin": True,
            "notice": notice,
            "error": error,
            "accounts": repository.get_viewer_accounts("admin"),
            "expense_categories": repository.list_categories(TransactionKind.EXPENSE),
            "income_categories": repository.list_categories(TransactionKind.INCOME),
            "transfer_categories": repository.list_categories(TransactionKind.TRANSFER),
            "currencies": repository.list_currencies(),
            "viewers": repository.list_viewers(),
            "aliases": repository.get_description_aliases(),
            "account_kinds": ["current", "receivable", "payable", "saving"],
        },
    )


@router.post("/admin/accounts")
async def create_account(
    request: Request,
    name: str = Form(...),
    currency: str = Form("EUR"),
    kind: str = Form(...),
    description: str = Form(""),
    viewer: str = Form(""),
):
    """Input: add-account form fields. Output: redirect with flash notice or error."""
    denied = _require_admin(request)
    if denied:
        return denied
    try:
        repository.add_account(
            name, currency, kind, description=description, viewer=viewer or None
        )
    except RepositoryError as exc:
        return _redirect(error=str(exc))
    return _redirect(notice=f"Account {name.strip()} added.")


@router.post("/admin/accounts/{account_id}/update")
async def update_account(
    request: Request,
    account_id: int,
    name: str = Form(...),
    currency: str = Form("EUR"),
    kind: str = Form(...),
    description: str = Form(""),
    viewer: str = Form(""),
):
    """Input: edit-account form fields. Output: redirect with flash notice or error."""
    denied = _require_admin(request)
    if denied:
        return denied
    try:
        repository.update_account(
            account_id,
            name=name,
            currency=currency,
            kind=kind,
            description=description,
            viewer=viewer or None,
        )
    except RepositoryError as exc:
        return _redirect(error=str(exc))
    return _redirect(notice=f"Account {name.strip()} updated.")


@router.post("/admin/accounts/{account_id}/delete")
async def delete_account(request: Request, account_id: int):
    """Input: account id from the delete button. Output: redirect with notice or error."""
    denied = _require_admin(request)
    if denied:
        return denied
    try:
        repository.delete_account(account_id)
    except RepositoryError as exc:
        return _redirect(error=str(exc))
    return _redirect(notice="Account deleted.")


@router.post("/admin/categories")
async def create_category(
    request: Request,
    kind: str = Form(...),
    name: str = Form(...),
):
    """Input: add-category form fields. Output: redirect with flash notice or error."""
    denied = _require_admin(request)
    if denied:
        return denied
    try:
        repository.add_category(kind, name)
    except RepositoryError as exc:
        return _redirect(error=str(exc))
    return _redirect(notice=f"Category {name.strip()} added.")


@router.post("/admin/categories/{category_id}/rename")
async def rename_category(
    request: Request,
    category_id: int,
    name: str = Form(...),
):
    """Input: rename-category form fields. Output: redirect with notice or error."""
    denied = _require_admin(request)
    if denied:
        return denied
    try:
        repository.rename_category(category_id, name)
    except RepositoryError as exc:
        return _redirect(error=str(exc))
    return _redirect(notice=f"Category renamed to {name.strip()}.")


@router.post("/admin/categories/{category_id}/delete")
async def delete_category(request: Request, category_id: int):
    """Input: category id from the delete button. Output: redirect with notice or error."""
    denied = _require_admin(request)
    if denied:
        return denied
    try:
        repository.delete_category(category_id)
    except RepositoryError as exc:
        return _redirect(error=str(exc))
    return _redirect(notice="Category deleted.")


@router.post("/admin/currencies")
async def set_currency_rate(
    request: Request,
    code: str = Form(...),
    rate: str = Form(...),
):
    """Input: currency code and rate form fields. Output: redirect with notice or error."""
    denied = _require_admin(request)
    if denied:
        return denied
    try:
        repository.set_currency_rate(code, rate)
    except RepositoryError as exc:
        return _redirect(error=str(exc))
    return _redirect(notice=f"Exchange rate for {code.strip().upper()} saved.")


@router.post("/admin/currencies/{code}/delete")
async def delete_currency(request: Request, code: str):
    """Input: currency code from the delete button. Output: redirect with notice or error."""
    denied = _require_admin(request)
    if denied:
        return denied
    try:
        repository.delete_currency(code)
    except RepositoryError as exc:
        return _redirect(error=str(exc))
    return _redirect(notice=f"Currency {code.upper()} deleted.")


@router.post("/admin/viewers")
async def create_viewer(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
):
    """Input: add-viewer form fields. Output: redirect with notice or error."""
    denied = _require_admin(request)
    if denied:
        return denied
    try:
        repository.add_viewer(username, password)
    except RepositoryError as exc:
        return _redirect(error=str(exc))
    return _redirect(notice=f"Viewer {username.strip()} added.")


@router.post("/admin/viewers/password")
async def reset_viewer_password(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
):
    """Input: reset-password form fields. Output: redirect with notice or error."""
    denied = _require_admin(request)
    if denied:
        return denied
    try:
        repository.set_viewer_password(username, password)
    except RepositoryError as exc:
        return _redirect(error=str(exc))
    return _redirect(notice=f"Password updated for {username.strip()}.")


@router.post("/admin/viewers/delete")
async def delete_viewer(request: Request, username: str = Form(...)):
    """Input: delete-viewer form field. Output: redirect with notice or error."""
    denied = _require_admin(request)
    if denied:
        return denied
    try:
        repository.delete_viewer(username)
    except RepositoryError as exc:
        return _redirect(error=str(exc))
    return _redirect(notice=f"Viewer {username.strip()} deleted.")


@router.post("/admin/aliases")
async def save_alias(
    request: Request,
    description: str = Form(...),
    group_name: str = Form(...),
):
    """Input: alias form fields. Output: redirect with notice or error."""
    denied = _require_admin(request)
    if denied:
        return denied
    try:
        repository.set_alias(description, group_name)
    except RepositoryError as exc:
        return _redirect(error=str(exc))
    return _redirect(notice=f"Alias {description.strip()} saved.")


@router.post("/admin/aliases/delete")
async def delete_alias(request: Request, description: str = Form(...)):
    """Input: alias description from the delete button. Output: redirect with notice/error."""
    denied = _require_admin(request)
    if denied:
        return denied
    try:
        repository.delete_alias(description)
    except RepositoryError as exc:
        return _redirect(error=str(exc))
    return _redirect(notice=f"Alias {description.strip()} deleted.")
