"""FastAPI 应用工厂（任务 1.1）—— 平台大脑入口。"""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.db import init_db
from app.routers import (
    auth,
    engines,
    experience_codes,
    health,
    ingestion,
    orders,
    patients,
    payments,
    pricing,
    tasks,
    wallet,
)
from app.services.tasks import get_pool


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    await get_pool().start()
    yield
    await get_pool().stop()


def create_app() -> FastAPI:
    app = FastAPI(
        title="2c 智能审核平台 BFF",
        version="0.1.0",
        description="引擎无关的疑点中台 + 体验码点菜壳",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],  # 原型阶段放开；生产按域名收紧
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(engines.router)
    app.include_router(patients.router)
    app.include_router(tasks.router)
    app.include_router(wallet.router)
    app.include_router(experience_codes.router)
    app.include_router(pricing.router)
    app.include_router(orders.router)
    app.include_router(payments.router)
    app.include_router(ingestion.router)
    return app


app = create_app()
