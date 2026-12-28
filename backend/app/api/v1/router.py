from fastapi import APIRouter

from app.api.v1 import (
    admin,
    agents,
    auth,
    dashboard,
    devices,
    documents,
    health,
    lab_reports,
    ml,
    notifications,
    stream,
    users,
)

api_router = APIRouter()
api_router.include_router(agents.router)
api_router.include_router(agents.admin)
api_router.include_router(lab_reports.router)
api_router.include_router(documents.documents)
api_router.include_router(documents.rag)
api_router.include_router(health.router)
api_router.include_router(devices.router)
api_router.include_router(ml.activity)
api_router.include_router(ml.falls)
api_router.include_router(ml.anomaly)
api_router.include_router(ml.models)
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(dashboard.router)
api_router.include_router(admin.router)
api_router.include_router(notifications.router)
api_router.include_router(notifications.care)
api_router.include_router(stream.router)
