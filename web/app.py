import os
import sys
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, Request, Form, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

# Ensure project root is in sys.path
BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

import config
from services.excel_service import ExcelService

app = FastAPI(title="Expense Buddy Viewer Portal")

# Secret key for session cookie signing
SESSION_SECRET = os.getenv("SESSION_SECRET", "expense-buddy-viewer-portal-secret-key-365")
app.add_middleware(SessionMiddleware, secret_key=SESSION_SECRET, max_age=86400 * 7)

# Jinja2 Templates
TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

# Shared Excel service
excel_service = ExcelService()


@app.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    """
    Renders login page. Redirects to dashboard if already logged in.
    """
    if request.session.get("viewer"):
        return RedirectResponse(url="/", status_code=303)
    return templates.TemplateResponse(request=request, name="login.html")


@app.post("/login")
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
    canonical_user = excel_service.authenticate_viewer(username, password)
    if canonical_user:
        request.session["viewer"] = canonical_user
        # HTMX client-side redirect header
        return Response(content="", headers={"HX-Redirect": "/"})

    return templates.TemplateResponse(
        request=request,
        name="partials/login_error.html",
        context={
            "error_message": "Invalid username or password. Please verify your credentials.",
        },
        status_code=200,
    )


@app.get("/", response_class=HTMLResponse)
async def dashboard_page(request: Request):
    """
    Protected dashboard page for authenticated viewers.
    """
    viewer = request.session.get("viewer")
    if not viewer:
        return RedirectResponse(url="/login", status_code=303)

    return templates.TemplateResponse(
        request=request,
        name="dashboard.html",
        context={
            "viewer": viewer,
        },
    )


@app.post("/logout")
@app.get("/logout")
async def logout_action(request: Request):
    """
    Clears session and redirects to login.
    """
    request.session.clear()
    return RedirectResponse(url="/login", status_code=303)


def main():
    import uvicorn
    uvicorn.run("web.app:app", host="0.0.0.0", port=8000, reload=True)


if __name__ == "__main__":
    main()
