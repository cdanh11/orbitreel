from fastapi import APIRouter

from app.api.routes import (
    automation,
    captions,
    channels,
    clips,
    commerce,
    dashboard,
    distribution,
    doctor,
    flow_studio,
    jobs,
    mcn,
    music,
    outputs,
    projects,
    research,
    schedules,
    storybook,
    youtube,
)

api_router = APIRouter(prefix="/api")
api_router.include_router(doctor.router)
api_router.include_router(channels.router)
api_router.include_router(captions.router)
api_router.include_router(music.router)
api_router.include_router(clips.router)
api_router.include_router(jobs.router)
api_router.include_router(outputs.router)
api_router.include_router(projects.router)
api_router.include_router(automation.router)
api_router.include_router(mcn.router)
api_router.include_router(youtube.router)
api_router.include_router(research.router)
api_router.include_router(commerce.router)
api_router.include_router(distribution.router)
api_router.include_router(dashboard.router)
api_router.include_router(schedules.router)
api_router.include_router(storybook.router)
api_router.include_router(flow_studio.router)
