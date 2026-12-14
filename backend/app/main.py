import logging
from contextlib import asynccontextmanager
from collections.abc import AsyncGenerator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.admin import activity
from app.api.admin import router as admin_router
from app.api.admin_panel import router as admin_panel_router
from app.api.alerts import router as alerts_router
from app.api.auth import router as auth_router
from app.api.enrichment import router as enrichment_router
from app.api.flights import router as flights_router
from app.api.deals import router as deals_router
from app.api.deals import watchlist_router
from app.api.app_settings import router as app_settings_router
from app.api.health import router as health_router
from app.api.hotel_info import router as hotel_info_router
from app.api.links import router as links_router
from app.api.map import router as map_router
from app.api.hotel_ranking import router as hotel_ranking_router
from app.api.vacation import router as vacation_router
from app.api.offers import router as offers_router
from app.api.personal import router as personal_router
from app.api.planner import router as planner_router
from app.api.profiles import router as profiles_router
from app.api.search_profiles import router as search_profiles_router
from app.api.qa import router as qa_router
from app.api.telegram import router as telegram_router
from app.api.trust import router as trust_router
from app.api.trips import router as trips_router
from app.api.together import public_router as together_public_router
from app.api.together import router as together_router
from app.api.discover import router as discover_router
from app.api.today import router as today_router
from app.api.workspace import router as workspace_router
from app.core.auth import AuthMiddleware, log_auth_configuration
from app.core.config import settings
from app.core.search_profile import ProfileMiddleware
from app.notifications.telegram_bot import telegram_bot_listener
from app.scheduler.scheduler import start_scheduler, stop_scheduler

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-8s [%(name)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)

# httpx logs full request URLs at INFO, which would leak the Telegram bot token into logs.
logging.getLogger("httpx").setLevel(logging.WARNING)

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Application lifespan — starts scheduler and telegram bot on startup, stops on shutdown."""
    logger.info("HolidaysHunter backend starting")
    activity.install_log_handler()
    log_auth_configuration()
    from app.database.base import Base
    from app.database.session import engine
    import app.models  # Ensure all models are loaded

    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
    except Exception as exc:
        logger.warning("Database schema creation on startup skipped or failed: %s", exc)

    await activity.restore()
    start_scheduler()
    await telegram_bot_listener.start()
    yield
    await telegram_bot_listener.stop()
    stop_scheduler()
    logger.info("HolidaysHunter backend stopped")


app = FastAPI(
    title="HolidaysHunter",
    description="Private travel monitoring platform API",
    version="0.1.0",
    lifespan=lifespan,
)

# Order matters: the last added middleware runs first. CORS must wrap auth so
# that 401 responses still carry CORS headers.
app.add_middleware(ProfileMiddleware)
app.add_middleware(AuthMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health_router)
app.include_router(auth_router)
app.include_router(telegram_router)
app.include_router(trust_router)
app.include_router(offers_router)
app.include_router(planner_router)
app.include_router(hotel_info_router)
app.include_router(enrichment_router)
app.include_router(deals_router)
app.include_router(flights_router)
app.include_router(watchlist_router)
app.include_router(search_profiles_router)
app.include_router(app_settings_router)
app.include_router(personal_router)
app.include_router(links_router)
app.include_router(vacation_router)
app.include_router(trips_router)
app.include_router(together_router)
app.include_router(together_public_router)
app.include_router(discover_router)
app.include_router(today_router)
app.include_router(map_router)
app.include_router(hotel_ranking_router)
app.include_router(profiles_router)
app.include_router(alerts_router)
app.include_router(qa_router)
app.include_router(admin_router)
app.include_router(admin_panel_router)
app.include_router(workspace_router)
