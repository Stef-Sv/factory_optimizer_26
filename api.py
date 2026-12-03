import os
import logging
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
# LIMIT SIMULTANEOUS OPTIMIZATIONS
# --------------------------------------------------

optimization_lock = Lock()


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

@app.post("/api/optimize")
def optimize(request: OptimizationRequest):

    if not optimization_lock.acquire(blocking=False):
        raise HTTPException(
            status_code=503,
            detail="Another optimization is currently running. Please try again."
        )

    try:
        logger.info(
            "Optimization started: target=%s quantity=%s seed=%s",
            request.target,
            request.quantity,
            request.seed
        )

        result = optimize_factory(
            target=request.target,
            quantity=request.quantity,
            seed=request.seed
        )

        logger.info(
            "Optimization completed: verified=%s score=%s",
            result["verified"],
            result["score"]
        )

        return result

    except ValueError as exc:
        logger.warning("Invalid optimization request: %s", exc)
        raise HTTPException(
            status_code=422,
            detail=str(exc)
        )

    except Exception:
        logger.exception("Optimization failed")
        raise HTTPException(
            status_code=500,
            detail="Internal optimization error. Check server logs."
        )

    finally:
        optimization_lock.release()