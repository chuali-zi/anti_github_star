"""FastAPI server wrapping antistar.analyze for web frontend."""
from __future__ import annotations
import os
import sys
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel
from dotenv import load_dotenv

_SRC = Path(__file__).resolve().parent.parent
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from antistar.api import analyze

# Load .env from eval/ (where GITHUB_TOKEN is configured)
_ROOT = Path(__file__).resolve().parent.parent.parent
load_dotenv(dotenv_path=_ROOT / "eval" / ".env")

app = FastAPI(title="antistar API", version="0.1.0-experimental")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class AnalyzeRequest(BaseModel):
    repo: str
    starrer_limit: int = 200


class AnalyzeResponse(BaseModel):
    repo: str
    trust_score_pct: int          # round((1 - fake_rate) * 100)
    real_stars_pct: int           # round((1 - star_anomaly_score) * 100)
    fake_ratio_pct: int           # round(fake_rate * 100)
    verdict: str                  # "clean" | "suspicious" | "fake"
    verdict_label: str            # "Trusted" | "Mixed" | "Suspicious"
    summary: str
    scores: dict[str, Any]        # account_anomaly_score / star_anomaly_score / ratio_signal
    evidence: dict[str, Any]


_VERDICT_LABELS = {
    "clean": "Trusted",
    "suspicious": "Mixed",
    "fake": "Suspicious",
}


@app.post("/api/analyze", response_model=AnalyzeResponse)
def api_analyze(req: AnalyzeRequest) -> AnalyzeResponse:
    repo_input = req.repo.strip()
    if not repo_input:
        raise HTTPException(status_code=400, detail="empty repo input")
    try:
        result = analyze(repo_input, starrer_limit=req.starrer_limit)
    except RuntimeError as e:
        # token 缺失 / 配置问题
        raise HTTPException(status_code=500, detail=str(e))
    except ValueError as e:
        # 解析 repo URL 失败
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"analyze failed: {e}")

    fake_rate = float(result.get("fake_rate", 0.0))
    scores = result.get("scores", {}) or {}
    star_anomaly = float(scores.get("star_anomaly_score", 0.0))

    return AnalyzeResponse(
        repo=result.get("repo", repo_input),
        trust_score_pct=round((1.0 - fake_rate) * 100),
        real_stars_pct=round((1.0 - star_anomaly) * 100),
        fake_ratio_pct=round(fake_rate * 100),
        verdict=result.get("verdict", "suspicious"),
        verdict_label=_VERDICT_LABELS.get(result.get("verdict", "suspicious"), "Mixed"),
        summary=result.get("evidence", {}).get("summary", ""),
        scores=scores,
        evidence=result.get("evidence", {}),
    )


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok", "version": "0.1.0-experimental"}


# Static frontend (frontend/index.html + frontend/static/)
_FRONTEND_DIR = _ROOT / "frontend"
if _FRONTEND_DIR.exists():
    # Mount static assets under /static (if directory exists)
    _STATIC_DIR = _FRONTEND_DIR / "static"
    if _STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(_STATIC_DIR)), name="static")

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(str(_FRONTEND_DIR / "index.html"))
