import math
import os
from urllib.parse import unquote
import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query

load_dotenv()

app = FastAPI(title="상권레이더 Pro 무료 전국 상권분석 서버")

BASE_URL = "https://apis.data.go.kr/B553077/api/open/sdsc2"
RAW_KEY = os.getenv("DATA_GO_KR_KEY", "").strip()
SERVICE_KEY = unquote(RAW_KEY) if "%" in RAW_KEY else RAW_KEY

FRANCHISE_KEYWORDS = (
    "스타벅스", "메가엠지씨", "메가MGC", "컴포즈", "빽다방", "이디야",
    "투썸", "교촌", "BHC", "BBQ", "푸라닭", "노랑통닭", "본죽",
    "작심", "초심", "어라운드", "GS25", "CU", "세븐일레븐"
)

def haversine_m(lat1: float, lng1: float, lat2: float, lng2: float) -> int:
    r = 6371000
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(r * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a)))

async def fetch_stores(lat: float, lng: float, radius: int, inds_mcls_cd: str | None):
    if not SERVICE_KEY:
        raise HTTPException(status_code=500, detail="Vercel 환경변수에 DATA_GO_KR_KEY를 등록해 주세요.")

    params = {
        "serviceKey": SERVICE_KEY,
        "pageNo": 1,
        "numOfRows": 100,
        "radius": min(radius, 2000),
        "cx": lng,
        "cy": lat,
        "type": "json",
    }
    if inds_mcls_cd:
        params["indsMclsCd"] = inds_mcls_cd

    async with httpx.AsyncClient(timeout=15.0) as client:
        res = await client.get(f"{BASE_URL}/storeListInRadius", params=params)
        res.raise_for_status()
        body = res.json().get("body", {})

    items = body.get("items", []) or []
    stores = []
    for item in items:
        if not item.get("lat") or not item.get("lon"):
            continue
        s_lat, s_lng = float(item["lat"]), float(item["lon"])
        name = item.get("bizesNm", "")
        stores.append({
            "id": item.get("bizesId"),
            "name": name,
            "category": item.get("indsSclsNm"),
            "address": item.get("rdnmAdr") or item.get("lnoAdr"),
            "lat": s_lat,
            "lng": s_lng,
            "distance": haversine_m(lat, lng, s_lat, s_lng),
            "isFranchise": any(k in name for k in FRANCHISE_KEYWORDS),
        })
    return {"source": "public_api", "totalCount": body.get("totalCount", len(stores)), "stores": stores}

@app.get("/api/health")
async def health_check():
    return {"ok": True, "hasDataGoKrKey": bool(SERVICE_KEY)}

@app.get("/api/competitors")
async def get_competitors(
    lat: float = Query(...),
    lng: float = Query(...),
    radius: int = Query(500, le=2000),
    inds_mcls_cd: str | None = Query(None),
):
    return await fetch_stores(lat, lng, radius, inds_mcls_cd)

@app.get("/{full_path:path}")
async def vercel_fallback(
    full_path: str,
    lat: float | None = Query(None),
    lng: float | None = Query(None),
    radius: int = Query(500, le=2000),
    inds_mcls_cd: str | None = Query(None),
):
    if lat is not None and lng is not None:
        return await fetch_stores(lat, lng, radius, inds_mcls_cd)
    return {"ok": True, "hasDataGoKrKey": bool(SERVICE_KEY)}
