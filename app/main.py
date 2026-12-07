import asyncio
import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI

from app.api.routes import router
from app.api.admin import router as admin_router
from app.api.web_auth import router as web_auth_router
from app.api.web_pages import register_web_pages
from app.api.briefings import router as briefing_router
from app.api.notification_test import router as notification_test_router
from app.api.securities import router as securities_router
from app.api.charts import router as charts_router
from app.api.paper_trading import router as paper_router
from app.integrations.paper_prices import build_paper_prices
from app.core.catalog_runtime import catalog_loop
from app.core.briefing_runtime import briefing_loop
from app.core.database import SessionLocal, init_db
from app.core.scheduler_config import scheduler_settings
from app.core.scheduler_runtime import start_scheduler
from app.core.settings import load_environment

logging.basicConfig(level=logging.INFO)

load_environment()
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(api: FastAPI) -> AsyncIterator[None]:
    api.state.paper_prices = build_paper_prices(os.getenv('PAPER_PRICE_MODE', 'kis_realtime'))
    init_db()
    logger.info("Runtime user alert evaluation and delivery initialized")

    scheduler_task: asyncio.Task[None] | None = None
    stop_event: asyncio.Event | None = None
    if scheduler_settings()["enabled"]:
        scheduler_task, stop_event = start_scheduler(SessionLocal)

    briefing_task = None
    if os.getenv("BRIEFING_SCHEDULER_ENABLED", "true").lower() == "true":
        briefing_task = asyncio.create_task(briefing_loop(SessionLocal))

    catalog_task = None
    if os.getenv("CATALOG_SCHEDULER_ENABLED", "false").lower() == "true":
        catalog_task = asyncio.create_task(catalog_loop(SessionLocal))

    yield

    if api.state.paper_prices.close is not None:
        await asyncio.to_thread(api.state.paper_prices.close)

    if catalog_task is not None:
        catalog_task.cancel()
        try:
            await catalog_task
        except asyncio.CancelledError:
            pass

    if briefing_task is not None:
        briefing_task.cancel()
        try:
            await briefing_task
        except asyncio.CancelledError:
            pass

    if stop_event is not None:
        stop_event.set()
    if scheduler_task is not None:
        scheduler_task.cancel()
        try:
            await scheduler_task
        except asyncio.CancelledError:
            pass


def create_app(*, web_dist: Path | None = None) -> FastAPI:
    api = FastAPI(title="Stock Analysis API", version="0.1.0", lifespan=lifespan)
    api.include_router(router)
    api.include_router(web_auth_router)
    api.include_router(notification_test_router)
    api.include_router(admin_router)
    register_web_pages(api, web_dist if web_dist is not None else Path(__file__).resolve().parents[1] / "web" / "dist")
    api.include_router(briefing_router)
    api.include_router(securities_router)
    api.include_router(paper_router)
    api.include_router(charts_router)
    return api


app = create_app()
