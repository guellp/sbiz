import xml.etree.ElementTree as ET
import re
from datetime import datetime
import math
import os
from urllib.parse import unquote
import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query

load_dotenv()

app = FastAPI(title="상권레이더 Pro 무료 전국 상권분석 서버")

BASE_URL = "https://apis.data.go.kr/B553077/api/open/sdsc2"
FTC_BASE_URL = "https://apis.data.go.kr/1130000/FftcAreaIndutyAvrStatsService"
POP_BASE_URL = "https://apis.data.go.kr/1741000/stdgPpltnHhStus"
RAW_KEY = os.getenv("DATA_GO_KR_KEY", "").strip()
SERVICE_KEY = unquote(RAW_KEY) if "%" in RAW_KEY else RAW_KEY

FRANCHISE_KEYWORDS = (
    "스타벅스", "메가엠지씨", "메가MGC", "컴포즈", "빽다방", "이디야",
    "투썸", "할리스", "파스쿠찌", "공차", "교촌", "BHC", "BBQ", "푸라닭",
    "노랑통닭", "본죽", "작심", "초심", "어라운드", "GS25", "CU", "세븐일레븐",
    "이마트24", "올리브영", "다이소", "파리바게뜨", "뚜레쥬르"
)

def haversine_m(lat1: float, lng1: float, lat2: float, lng2: float) -> int:
    r = 6371000
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(r * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a)))

def extract_items(payload: dict) -> list:
    if not isinstance(payload, dict):
        return []
    if "items" in payload:
        items = payload.get("items", [])
    elif isinstance(payload.get("Response"), dict) and "items" in payload["Response"]:
        items = payload["Response"].get("items", [])
    elif isinstance(payload.get("response"), dict) and "items" in payload["response"]:
        items = payload["response"].get("items", [])
    else:
        body = payload.get("body") or payload.get("response", {}).get("body") or {}
        items = body.get("items", [])
    if isinstance(items, dict):
        items = items.get("item", [])
    if isinstance(items, dict):
        return [items]
    return items or []

def extract_xml_items(xml_text: str) -> list[dict]:
    try:
        root = ET.fromstring(xml_text)
        rows = []
        for elem in root.findall(".//item"):
            row = {child.tag: (child.text or "").strip() for child in elem}
            if row:
                rows.append(row)
        return rows
    except Exception:
        return []

def recent_year_months(count: int = 4) -> list[str]:
    now = datetime.now()
    y, m = now.year, now.month
    yms = []
    for i in range(1, count + 1):
        mm = m - i
        yy = y
        while mm <= 0:
            mm += 12
            yy -= 1
        yms.append(f"{yy}{mm:02d}")
    return yms

async def fetch_stores(
    lat: float,
    lng: float,
    radius: int,
    inds_lcls_cd: str | None,
    inds_mcls_cd: str | None,
    inds_scls_cd: str | None,
):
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
    if inds_lcls_cd:
        params["indsLclsCd"] = inds_lcls_cd
    if inds_mcls_cd:
        params["indsMclsCd"] = inds_mcls_cd
    if inds_scls_cd:
        params["indsSclsCd"] = inds_scls_cd

    async with httpx.AsyncClient(timeout=15.0) as client:
        res = await client.get(f"{BASE_URL}/storeListInRadius", params=params)
        res.raise_for_status()
        data = res.json()

    body = data.get("body", {})
    items = extract_items(data)
    stores = []
    area_info = None
    for item in items:
        if not item.get("lat") or not item.get("lon"):
            continue
        if area_info is None and item.get("ldongCd"):
            area_info = {
                "stdgCd": item.get("ldongCd"),
                "ldongNm": item.get("ldongNm") or "",
                "adongNm": item.get("adongNm") or "",
                "ctprvnNm": item.get("ctprvnNm") or "",
                "signguNm": item.get("signguNm") or "",
            }
        s_lat, s_lng = float(item["lat"]), float(item["lon"])
        name = item.get("bizesNm", "")
        stores.append({
            "id": item.get("bizesId"),
            "name": name,
            "lclsCd": item.get("indsLclsCd"),
            "mclsCd": item.get("indsMclsCd"),
            "sclsCd": item.get("indsSclsCd"),
            "category": item.get("indsSclsNm"),
            "address": item.get("rdnmAdr") or item.get("lnoAdr"),
            "lat": s_lat,
            "lng": s_lng,
            "distance": haversine_m(lat, lng, s_lat, s_lng),
            "isFranchise": any(k in name for k in FRANCHISE_KEYWORDS),
        })
    return {
        "source": "public_api",
        "totalCount": body.get("totalCount", len(stores)),
        "areaInfo": area_info,
        "stores": stores,
    }

async def fetch_middle_upjong(inds_lcls_cd: str):
    if not SERVICE_KEY:
        raise HTTPException(status_code=500, detail="DATA_GO_KR_KEY가 필요합니다.")
    async with httpx.AsyncClient(timeout=15.0) as client:
        res = await client.get(
            f"{BASE_URL}/middleUpjongList",
            params={"serviceKey": SERVICE_KEY, "indsLclsCd": inds_lcls_cd, "type": "json"},
        )
        res.raise_for_status()
        items = extract_items(res.json())
    return [{"code": i.get("indsMclsCd"), "name": i.get("indsMclsNm")} for i in items if i.get("indsMclsCd")]

async def fetch_small_upjong(inds_lcls_cd: str, inds_mcls_cd: str):
    if not SERVICE_KEY:
        raise HTTPException(status_code=500, detail="DATA_GO_KR_KEY가 필요합니다.")
    async with httpx.AsyncClient(timeout=15.0) as client:
        res = await client.get(
            f"{BASE_URL}/smallUpjongList",
            params={"serviceKey": SERVICE_KEY, "indsLclsCd": inds_lcls_cd, "indsMclsCd": inds_mcls_cd, "type": "json"},
        )
        res.raise_for_status()
        items = extract_items(res.json())
    return [{"code": i.get("indsSclsCd"), "name": i.get("indsSclsNm")} for i in items if i.get("indsSclsCd")]

async def fetch_ftc_sales(lcls_cd: str | None, region: str | None):
    if not SERVICE_KEY:
        raise HTTPException(status_code=500, detail="DATA_GO_KR_KEY가 필요합니다.")

    endpoint = "getAreaIndutyAvrOutStats"
    if lcls_cd == "G2":
        endpoint = "getAreaIndutyAvrWhrtStats"
    elif lcls_cd in ("S2", "P1", "Q1", "R1", "I1", "L1"):
        endpoint = "getAreaIndutyAvrSrvcStats"

    last_msg = None
    async with httpx.AsyncClient(timeout=15.0) as client:
        for yr in ("2024", "2023", "2022", "2021", "2020"):
            res = await client.get(
                f"{FTC_BASE_URL}/{endpoint}",
                params={
                    "serviceKey": SERVICE_KEY,
                    "pageNo": 1,
                    "numOfRows": 200,
                    "resultType": "json",
                    "yr": yr,
                },
            )
            if res.status_code != 200:
                last_msg = f"HTTP {res.status_code}"
                continue
            try:
                data = res.json()
            except Exception:
                m = re.search(r"<returnAuthMsg>([^<]+)</returnAuthMsg>|<errMsg>([^<]+)</errMsg>", res.text)
                if m:
                    last_msg = m.group(1) or m.group(2)
                continue
            if isinstance(data, dict) and data.get("resultMsg"):
                last_msg = f"{data.get('resultCode', '')} {data.get('resultMsg', '')}".strip()
            items = extract_items(data)
            if items:
                rows = []
                all_rows = []
                for it in items:
                    area_nm = it.get("areaNm") or it.get("ctpvNm") or ""
                    row_obj = {
                        "yr": yr,
                        "area": area_nm,
                        "industry": it.get("indutyMlsfcNm") or it.get("indutyLclasNm") or it.get("indutyNm") or "-",
                        "avgSales": (
                            it.get("avrgSlsAmt")
                            or it.get("slsAvrgAmt")
                            or it.get("avrgSlsAm")
                            or it.get("avrgSls")
                            or it.get("slsAmt")
                            or next(
                                (
                                    str(v).replace(",", "")
                                    for k, v in it.items()
                                    if k not in ("arUnitAvrgSlsAmt", "arUnitAvrgSls", "yr", "year", "pageNo", "numOfRows")
                                    and ("sls" in k.lower() or "amt" in k.lower() or "sale" in k.lower() or "rvn" in k.lower())
                                    and str(v).replace(",", "").replace(".", "", 1).isdigit()
                                ),
                                None,
                            )
                        ),
                        "areaUnitAvgSales": it.get("arUnitAvrgSlsAmt") or it.get("arUnitAvrgSls"),
                    }
                    all_rows.append(row_obj)
                    if not region or region == "전국" or region in area_nm:
                        rows.append(row_obj)
                final_rows = rows if rows else all_rows
                return {"yr": yr, "endpoint": endpoint, "items": final_rows[:50], "sampleItem": items[0]}

    return {"yr": None, "endpoint": endpoint, "items": [], "message": last_msg or "공정거래위원회 API 활용신청 여부 또는 연도 데이터를 확인해 주세요."}

async def fetch_population(stdg_cd: str | None, lat: float | None, lng: float | None):
    if not SERVICE_KEY:
        raise HTTPException(status_code=500, detail="DATA_GO_KR_KEY가 필요합니다.")

    async with httpx.AsyncClient(timeout=15.0) as client:
        if not stdg_cd and lat is not None and lng is not None:
            try:
                s_res = await client.get(
                    f"{BASE_URL}/storeListInRadius",
                    params={
                        "serviceKey": SERVICE_KEY,
                        "pageNo": 1,
                        "numOfRows": 5,
                        "radius": 1000,
                        "cx": lng,
                        "cy": lat,
                        "type": "json",
                    },
                )
                if s_res.status_code == 200:
                    for it in extract_items(s_res.json()):
                        if it.get("ldongCd"):
                            stdg_cd = it["ldongCd"]
                            break
            except Exception:
                pass

        if not stdg_cd:
            return {"totalPop": 0, "households": 0, "message": "법정동 코드를 찾을 수 없습니다."}

        for ym in recent_year_months(4):
            for extra in ({"lv": "3", "regSeCd": "1"}, {"lv": "3"}):
                params = {
                    "serviceKey": SERVICE_KEY,
                    "stdgCd": stdg_cd,
                    "srchFrYm": ym,
                    "srchToYm": ym,
                    "type": "json",
                    "resultType": "json",
                    "pageNo": 1,
                    "numOfRows": 1000,
                    **extra,
                }
                try:
                    res = await client.get(f"{POP_BASE_URL}/selectStdgPpltnHhStus", params=params)
                    if res.status_code != 200:
                        continue
                    try:
                        items = extract_items(res.json())
                    except Exception:
                        items = extract_xml_items(res.text)
                except Exception:
                    continue
                if not items:
                    continue

                matched_items = [
                    it for it in items
                    if str(it.get("stdgCd") or "").strip() == str(stdg_cd).strip()
                ]
                target_items = matched_items if matched_items else items

                tot_pop = 0
                hh_cnt = 0
                male_pop = 0
                female_pop = 0
                area_parts = []
                for it in target_items:
                    tp = int(float(it.get("totNmprCnt") or 0))
                    hh = int(float(it.get("hhCnt") or 0))
                    mp = int(float(it.get("maleNmprCnt") or it.get("mNmprCnt") or 0))
                    fp = int(float(it.get("femlNmprCnt") or it.get("fNmprCnt") or 0))
                    tot_pop += tp
                    hh_cnt += hh
                    male_pop += mp
                    female_pop += fp
                    if not area_parts:
                        sgg = it.get("sggNm") or it.get("signguNm") or ""
                        dong = it.get("stdgNm") or it.get("dongNm") or it.get("admmNm") or ""
                        if sgg or dong:
                            area_parts = [sgg, dong]

                if (tot_pop > 0 or hh_cnt > 0) and tot_pop < 5_000_000:
                    return {
                        "stdgCd": stdg_cd,
                        "ym": ym,
                        "areaName": " ".join(p for p in area_parts if p).strip(),
                        "totalPop": tot_pop,
                        "households": hh_cnt,
                        "malePop": male_pop,
                        "femalePop": female_pop,
                        "perHousehold": round(tot_pop / hh_cnt, 2) if hh_cnt else 0,
                    }

    return {"stdgCd": stdg_cd, "totalPop": 0, "households": 0, "message": "행안부 인구 데이터를 불러올 수 없습니다."}

@app.get("/{full_path:path}")
async def vercel_dispatch(
    full_path: str,
    action: str | None = Query(None),
    lat: float | None = Query(None),
    lng: float | None = Query(None),
    radius: int = Query(500, le=2000),
    inds_lcls_cd: str | None = Query(None),
    inds_mcls_cd: str | None = Query(None),
    inds_scls_cd: str | None = Query(None),
    region: str | None = Query(None),
    stdg_cd: str | None = Query(None),
):
    if action == "middle" and inds_lcls_cd:
        return await fetch_middle_upjong(inds_lcls_cd)
    if action == "small" and inds_lcls_cd and inds_mcls_cd:
        return await fetch_small_upjong(inds_lcls_cd, inds_mcls_cd)
    if action == "ftc_sales":
        return await fetch_ftc_sales(inds_lcls_cd, region)
    if action == "population":
        return await fetch_population(stdg_cd, lat, lng)
    if lat is not None and lng is not None:
        return await fetch_stores(lat, lng, radius, inds_lcls_cd, inds_mcls_cd, inds_scls_cd)
    return {"ok": True, "hasDataGoKrKey": bool(SERVICE_KEY)}