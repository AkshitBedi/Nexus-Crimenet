"""API v1 router aggregation."""

from fastapi import APIRouter

from app.api.v1.admin import router as admin_router
from app.api.v1.auth import router as auth_router
from app.api.v1.cases import router as cases_router
from app.api.v1.graph import router as graph_router
from app.api.v1.health import router as health_router
from app.api.v1.milestone4 import router as milestone4_router
from app.api.v1.reports import router as reports_router
from app.api.v1.workflow import router as workflow_router

api_v1_router = APIRouter()
api_v1_router.include_router(health_router)
api_v1_router.include_router(auth_router)
api_v1_router.include_router(admin_router)
api_v1_router.include_router(cases_router)
api_v1_router.include_router(graph_router)
api_v1_router.include_router(milestone4_router)
api_v1_router.include_router(reports_router)
api_v1_router.include_router(workflow_router)
