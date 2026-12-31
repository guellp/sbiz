from pathlib import Path
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from api.index import app as api_app

app = FastAPI(title="상권레이더 Pro (Cloud Run)")

# /api/* 요청은 기존 Vercel용 FastAPI 앱(api/index.py)으로 전달
app.mount("/api", api_app)

# 나머지 정적 파일(/, /data/*)은 public 폴더에서 서빙
public_dir = Path(__file__).resolve().parent / "public"
if public_dir.exists():
    app.mount("/", StaticFiles(directory=str(public_dir), html=True), name="public")
