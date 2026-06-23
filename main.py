import os, time, logging
import httpx
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from pathlib import Path

logging.basicConfig(level=logging.INFO)
log = logging.getLogger(__name__)

EPANDIAN_APP_ID     = os.environ["EPANDIAN_APP_ID"]
EPANDIAN_APP_SECRET = os.environ["EPANDIAN_APP_SECRET"]
EPANDIAN_BASE       = "https://openapi.epandian.com"

app = FastAPI()
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

_token_cache: dict = {"token": None, "expires_at": 0}


async def get_token(client: httpx.AsyncClient) -> str:
    now = time.time()
    if _token_cache["token"] and _token_cache["expires_at"] > now + 60:
        return _token_cache["token"]
    resp = await client.post(
        f"{EPANDIAN_BASE}/auth/getAccessToken",
        data={"appId": EPANDIAN_APP_ID, "appSecret": EPANDIAN_APP_SECRET},
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        timeout=10,
    )
    body = resp.json()
    if body.get("code") != 0:
        raise HTTPException(502, f"epandian 认证失败: {body}")
    _token_cache["token"] = body["data"]
    _token_cache["expires_at"] = now + 7200
    return _token_cache["token"]


async def ep(client: httpx.AsyncClient, method: str, path: str, **kwargs):
    token = await get_token(client)
    headers = {"accessToken": token, **(kwargs.pop("headers", {}))}
    resp = await client.request(method, f"{EPANDIAN_BASE}{path}", headers=headers, timeout=15, **kwargs)
    body = resp.json()
    if body.get("code") == 19:
        _token_cache["token"] = None
        token = await get_token(client)
        headers["accessToken"] = token
        resp = await client.request(method, f"{EPANDIAN_BASE}{path}", headers=headers, timeout=15, **kwargs)
        body = resp.json()
    return body


async def find_latest_sheet(client, name: str):
    body = await ep(client, "POST", "/v1/openAssetSheet/getReceiveSheetList",
                    json={"applyUserName": name, "pageIndex": 1, "pageSize": 20})
    sheets = body.get("data", {}).get("dataList") or []
    if not sheets:
        return None
    return sorted(sheets, key=lambda s: s.get("operateTime") or s.get("createTime") or "", reverse=True)[0]


async def get_asset(client, code: str):
    body = await ep(client, "POST", "/v1/openAssetCard/pageOpenAllAssetCard",
                    data={"pageIndex": 1, "pageSize": 5, "assetCode": code},
                    headers={"Content-Type": "application/x-www-form-urlencoded"})
    for a in body.get("data", {}).get("dataList") or []:
        if a.get("assetCode") == code:
            return a
    return None


async def do_dispatch(client, asset_code: str, sheet: dict) -> dict:
    COMPLETED = {6, 15}
    sign_status = sheet.get("signStatus")
    if sign_status not in COMPLETED:
        return {"result": "单据待审批", "detail": f"单据状态: {sheet.get('signStatusName')}({sign_status})"}
    asset = await get_asset(client, asset_code)
    if not asset:
        return {"result": "资产状态异常", "detail": f"资产编号 {asset_code} 未找到"}
    if asset.get("assetStatus") != 1:
        return {"result": "资产状态异常", "detail": f"资产当前状态: {asset.get('assetStatusString')}"}
    user_id = sheet.get("applyUserId") or sheet.get("operateUserId")
    if not user_id:
        return {"result": "资产状态异常", "detail": "无法获取申请人 userId"}
    res = await ep(client, "POST", "/v1/openAssetSheet/addReceiveSheet",
                   data={"assetCodes": asset_code, "userId": str(user_id)},
                   headers={"Content-Type": "application/x-www-form-urlencoded"})
    if res.get("code") == 0:
        return {"result": "已派发", "detail": f"新单据ID: {res.get('data')}"}
    return {"result": "资产状态异常", "detail": f"派发接口错误: {res}"}


class DispatchRequest(BaseModel):
    applicant_name: str
    asset_code: str


@app.post("/dispatch")
async def dispatch(req: DispatchRequest):
    async with httpx.AsyncClient() as client:
        sheet = await find_latest_sheet(client, req.applicant_name)
        if not sheet:
            return {"result": "单据待审批", "detail": f"未找到 '{req.applicant_name}' 的领用申请单",
                    "sheet_number": "", "sheet_status": ""}
        result = await do_dispatch(client, req.asset_code, sheet)
    return {**result, "sheet_number": sheet.get("targetNumber", ""), "sheet_status": sheet.get("signStatusName", "")}


@app.get("/health")
async def health():
    return {"status": "ok"}


# 托管前端静态文件，/ 返回 index.html
app.mount("/", StaticFiles(directory=Path(__file__).parent / "public", html=True), name="static")
