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
KAKAO_KEY = os.getenv("KAKAO_REST_API_KEY", "").strip()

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

@app.get("/api/health")
async def health_check():
    return {"ok": True, "hasDataGoKrKey": bool(SERVICE_KEY)}

@app.get("/api/competitors")
async def get_competitors(
    lat: float = Query(..., description="중심 위도"),
    lng: float = Query(..., description="중심 경도"),
    radius: int = Query(500, le=2000, description="반경(m)"),
    inds_mcls_cd: str | None = Query(None, description="업종 중분류 코드"),
    inds_scls_cd: str | None = Query(None, description="업종 소분류 코드"),
):
    if not SERVICE_KEY:
        raise HTTPException(status_code=500, detail="Vercel 환경변수에 DATA_GO_KR_KEY를 등록해 주세요.")

    params = {
        "serviceKey": SERVICE_KEY,
        "pageNo": 1,
        "numOfRows": 100,
        "radius": radius,
        "cx": lng,
        "cy": lat,
        "type": "json",
    }
    if inds_mcls_cd:
        params["indsMclsCd"] = inds_mcls_cd
    if inds_scls_cd:
        params["indsSclsCd"] = inds_scls_cd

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

@app.get("/api/upjong/middle")
async def get_middle_upjong(inds_lcls_cd: str = Query(..., description="대분류 코드 (예: I2)")):
    if not SERVICE_KEY:
        raise HTTPException(status_code=500, detail="DATA_GO_KR_KEY가 필요합니다.")
    async with httpx.AsyncClient(timeout=15.0) as client:
        res = await client.get(
            f"{BASE_URL}/middleUpjongList",
            params={"serviceKey": SERVICE_KEY, "indsLclsCd": inds_lcls_cd, "type": "json"},
        )
        res.raise_for_status()
        items = res.json().get("body", {}).get("items", []) or []
    return [{"code": i.get("indsMclsCd"), "name": i.get("indsMclsNm")} for i in items]

@app.get("/api/upjong/small")
async def get_small_upjong(inds_lcls_cd: str = Query(...), inds_mcls_cd: str = Query(...)):
    if not SERVICE_KEY:
        raise HTTPException(status_code=500, detail="DATA_GO_KR_KEY가 필요합니다.")
    async with httpx.AsyncClient(timeout=15.0) as client:
        res = await client.get(
            f"{BASE_URL}/smallUpjongList",
            params={"serviceKey": SERVICE_KEY, "indsLclsCd": inds_lcls_cd, "indsMclsCd": inds_mcls_cd, "type": "json"},
        )
        res.raise_for_status()
        items = res.json().get("body", {}).get("items", []) or []
    return [{"code": i.get("indsSclsCd"), "name": i.get("indsSclsNm")} for i in items]

@app.get("/api/geocode")
async def geocode_address(query: str = Query(..., description="검색할 전국 주소 또는 장소명")):
    if not KAKAO_KEY:
        raise HTTPException(status_code=500, detail="KAKAO_REST_API_KEY가 필요합니다.")
    async with httpx.AsyncClient(timeout=15.0) as client:
        res = await client.get(
            "https://dapi.kakao.com/v2/local/search/keyword.json",
            headers={"Authorization": f"KakaoAK {KAKAO_KEY}"},
            params={"query": query, "size": 5},
        )
        res.raise_for_status()
        docs = res.json().get("documents", [])
    return [
        {"name": d.get("place_name"), "address": d.get("road_address_name") or d.get("address_name"), "lat": float(d["y"]), "lng": float(d["x"])}
        for d in docs
    ]
