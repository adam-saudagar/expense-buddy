from src.web.routes.admin import router as admin_router
from src.web.routes.auth import router as auth_router
from src.web.routes.dashboard import router as dashboard_router
from src.web.routes.analytics import router as analytics_router

__all__ = ["admin_router", "auth_router", "dashboard_router", "analytics_router"]

