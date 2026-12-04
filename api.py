import os
import logging
import uuid
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Lock

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from main import optimize_factory
from core import FactoryOptimizer


# --------------------------------------------------
# APPLICATION
# --------------------------------------------------

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("factory_optimizer")

app = FastAPI(
    title="Factory Optimizer API",
    version="1.0.0",
    description="Production layout optimization using PBC and SA + XGBoost"
)


# --------------------------------------------------
# CORS: allow requests from Netlify
# --------------------------------------------------

frontend_origin = os.getenv(
    "FRONTEND_ORIGIN",
    "http://localhost:5500"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[frontend_origin],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"]
)


# --------------------------------------------------
# BACKGROUND JOBS
# --------------------------------------------------
# Расчёт идёт в фоне в одном рабочем потоке (по одному за раз),
# а клиент опрашивает статус через GET /api/jobs/{job_id}.
# Работает при запуске ОДНОГО процесса uvicorn.

executor = ThreadPoolExecutor(max_workers=1)
jobs = {}
jobs_lock = Lock()

MAX_ACTIVE_JOBS = 3        # сколько задач может ждать/идти одновременно
JOB_TTL_SECONDS = 60 * 60  # как долго хранить готовый результат


def cleanup_jobs():
    now = time.time()
    for job_id in list(jobs):
        job = jobs[job_id]
        if job["status"] in ("done", "error") and now - job["finished_at"] > JOB_TTL_SECONDS:
            del jobs[job_id]


def run_job(job_id, target, quantity, seed):
    with jobs_lock:
        jobs[job_id]["status"] = "running"

    try:
        logger.info("Optimization started: job=%s target=%s quantity=%s seed=%s",
                    job_id, target, quantity, seed)
        result = optimize_factory(target=target, quantity=quantity, seed=seed)
        logger.info("Optimization completed: job=%s verified=%s score=%s",
                    job_id, result["verified"], result["score"])
        with jobs_lock:
            jobs[job_id].update(status="done", result=result, finished_at=time.time())

    except ValueError as exc:
        logger.warning("Invalid optimization request: %s", exc)
        with jobs_lock:
            jobs[job_id].update(status="error", error=str(exc), code=422,
                                finished_at=time.time())

    except Exception:
        logger.exception("Optimization failed")
        with jobs_lock:
            jobs[job_id].update(
                status="error",
                error="Internal optimization error. Check server logs.",
                code=500,
                finished_at=time.time(),
            )


# --------------------------------------------------
# REQUEST FORMAT
# --------------------------------------------------

class OptimizationRequest(BaseModel):
    target: str = Field(min_length=1, max_length=100)
    quantity: int = Field(gt=0, le=100000)
    seed: int | None = None


# --------------------------------------------------
# HEALTH CHECK
# --------------------------------------------------

@app.get("/")
def root():
    return {
        "status": "online",
        "application": "Factory Optimizer API"
    }


@app.get("/health")
def health():
    return {"status": "healthy"}


# --------------------------------------------------
# MATERIAL CATALOG
# --------------------------------------------------

@app.get("/api/materials")
def get_materials():
    engine = FactoryOptimizer()
    return {"materials": engine.catalog}


# --------------------------------------------------
# MAIN OPTIMIZATION ENDPOINT
# --------------------------------------------------

@app.post("/api/optimize", status_code=202)
def optimize(request: OptimizationRequest):
    key = (request.target, request.quantity, request.seed)

    with jobs_lock:
        cleanup_jobs()

        # Повторный такой же запрос (например, ретрай браузера) —
        # возвращаем уже существующую задачу, а не запускаем новую.
        for job_id, job in jobs.items():
            if job["key"] == key and job["status"] in ("queued", "running"):
                return {"job_id": job_id, "status": job["status"]}

        active = sum(1 for j in jobs.values() if j["status"] in ("queued", "running"))
        if active >= MAX_ACTIVE_JOBS:
            raise HTTPException(
                status_code=503,
                detail="Server is busy with other optimizations. Please try again later."
            )

        job_id = uuid.uuid4().hex
        jobs[job_id] = {"key": key, "status": "queued", "created_at": time.time()}

    executor.submit(run_job, job_id, request.target, request.quantity, request.seed)
    return {"job_id": job_id, "status": "queued"}


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str):
    with jobs_lock:
        job = jobs.get(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="Job not found (server may have restarted).")
        job = dict(job)

    if job["status"] == "done":
        return {"status": "done", "result": job["result"]}
    if job["status"] == "error":
        return {"status": "error", "detail": job["error"], "code": job["code"]}
    return {"status": job["status"]}
