from fastapi import FastAPI
from starlette.middleware.sessions import SessionMiddleware

from src.core import config
from src.web.routes import (
    admin_router,
    analytics_router,
    auth_router,
    dashboard_router,
)


def create_app() -> FastAPI:
    """Creates and configures the FastAPI application."""
    application = FastAPI(title="Expense Buddy Viewer Portal")

    # Secret key for session cookie signing
    application.add_middleware(
        SessionMiddleware,
        secret_key=config.SESSION_SECRET,
        max_age=86400 * 7,
    )

    # Register feature routers
    application.include_router(auth_router)
    application.include_router(dashboard_router)
    application.include_router(analytics_router)
    application.include_router(admin_router)

    return application


app = create_app()


def main():
    import uvicorn
    uvicorn.run("src.web.app:app", host=config.WEB_HOST, port=config.WEB_PORT)


if __name__ == "__main__":
    main()
