import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy.orm import sessionmaker

import app.models
from app.db import Base, make_engine
from app.errors import ERROR_RESPONSES, register_error_handlers
from app.routers.balances import router as balances_router
from app.routers.employees import router as employees_router
from app.routers.holidays import router as holidays_router
from app.routers.leave_requests import router as leave_requests_router
from app.routers.leave_types import router as leave_types_router


def create_app(database_url: str | None = None) -> FastAPI:
    url = database_url or os.getenv("DATABASE_URL", "sqlite:///./leaveflow.db")
    engine = make_engine(url)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        Base.metadata.create_all(bind=app.state.engine)
        yield

    app = FastAPI(title="LeaveFlow", lifespan=lifespan, responses=ERROR_RESPONSES)
    app.state.engine = engine
    app.state.sessionmaker = sessionmaker(bind=engine)
    register_error_handlers(app)
    app.include_router(employees_router)
    app.include_router(leave_types_router)
    app.include_router(holidays_router)
    app.include_router(leave_requests_router)
    app.include_router(balances_router)

    @app.get("/health")
    def health():
        return {"status": "ok"}

    return app


app = create_app()