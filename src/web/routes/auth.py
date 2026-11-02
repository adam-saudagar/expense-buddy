from fastapi import APIRouter, Form, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse

from src.web.deps import excel_service
from src.web.templates import templates

router = APIRouter(tags=["auth"])


@router.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    """Renders login page. Redirects to dashboard if already logged in."""
    if request.session.get("viewer"):
        return RedirectResponse(url="/", status_code=303)
    return templates.TemplateResponse(request=request, name="login.html")


@router.post("/login")
async def login_action(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
):
    """
    HTMX login handler:
    - Validates against Viewers table in Excel.
    - If valid: sets session and instructs HTMX to redirect to '/' via HX-Redirect.
    - If invalid: returns partial HTML error banner into '#error-container'.
    """
    if not excel_service.is_authenticated():
        return templates.TemplateResponse(
            request=request,
            name="partials/login_error.html",
            context={
                "error_message": "Microsoft 365 is not connected yet. Please run '/setup' in Discord to complete first-time authentication.",
            },
            status_code=200,
        )

    canonical_user = excel_service.authenticate_viewer(username, password)
    if canonical_user:
        request.session["viewer"] = canonical_user
        return Response(content="", headers={"HX-Redirect": "/"})

    return templates.TemplateResponse(
        request=request,
        name="partials/login_error.html",
        context={
            "error_message": "Invalid username or password. Please verify your credentials.",
        },
        status_code=200,
    )


@router.post("/logout")
@router.get("/logout")
async def logout_action(request: Request):
    """Clears session and redirects to login."""
    request.session.clear()
    return RedirectResponse(url="/login", status_code=303)
