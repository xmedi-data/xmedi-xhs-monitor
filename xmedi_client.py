#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""极媒数据开放 API 客户端（零第三方依赖，仅标准库）。

接口文档：https://www.xmedi.cn/docs
认证方式：请求头 X-XMEDI-Key，Key 在 https://www.xmedi.cn/console 创建。
计费规则：业务成功（code=0）才扣费，失败不扣费；费用见响应 meta.cost_fen（单位：分）。
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request

DEFAULT_BASE_URL = "https://api.xmedi.cn/api/v1"
KEY_HEADER = "X-XMEDI-Key"


class XmediError(Exception):
    """API 调用失败。error_code 为平台错误码，如 INSUFFICIENT_BALANCE。"""

    def __init__(self, error_code: str, message: str, meta: dict | None = None) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.message = message
        self.meta = meta or {}


class XmediClient:
    def __init__(self, api_key: str | None = None, base_url: str | None = None, timeout: int = 60) -> None:
        self.api_key = api_key if api_key is not None else os.environ.get("XMEDI_API_KEY", "")
        self.base_url = (base_url or os.environ.get("XMEDI_BASE_URL") or DEFAULT_BASE_URL).rstrip("/")
        self.timeout = timeout

    def post(self, path: str, body: dict) -> tuple[dict, dict]:
        """POST 调用数据接口，返回 (data, meta)。失败抛 XmediError。"""
        return self._request("POST", path, body)

    def get(self, path: str) -> tuple[dict, dict]:
        return self._request("GET", path, None)

    def _request(self, method: str, path: str, body: dict | None) -> tuple[dict, dict]:
        if not self.api_key:
            raise XmediError(
                "MISSING_API_KEY",
                "未设置 XMEDI_API_KEY。请到 https://www.xmedi.cn/console 创建 API Key",
            )
        url = self.base_url + path
        headers = {KEY_HEADER: self.api_key, "Accept": "application/json"}
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        # 偶发的连接重置（如 WinError 10054）重试一次，仍失败再抛
        payload = None
        last_network_error = None
        for attempt in (1, 2):
            req = urllib.request.Request(url, data=data, headers=headers, method=method)
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    payload = json.loads(resp.read().decode("utf-8"))
                break
            except urllib.error.HTTPError as exc:
                try:
                    payload = json.loads(exc.read().decode("utf-8"))
                except Exception:
                    raise XmediError(f"HTTP_{exc.code}", f"HTTP {exc.code} 且响应不是 JSON") from exc
                break
            except urllib.error.URLError as exc:
                last_network_error = exc
                if attempt == 1:
                    time.sleep(2)
                    continue
        if payload is None:
            exc = last_network_error
            raise XmediError("NETWORK_ERROR", f"网络错误：{exc.reason}") from exc

        meta = payload.get("meta") if isinstance(payload.get("meta"), dict) else {}
        code = payload.get("code", 0)
        if code not in (0, "0"):
            raise XmediError(
                str(payload.get("error_code") or "UNKNOWN_ERROR"),
                str(payload.get("message") or "调用失败"),
                meta,
            )
        return payload.get("data") or {}, meta

    # ---- 小红书接口 ----

    def search_users(self, keyword: str, page: int = 1) -> tuple[dict, dict]:
        """按关键词搜索小红书用户，返回 items[].user_id / nickname / follower / url。接口：xhs.search.users"""
        if not keyword:
            raise XmediError("VALIDATION_ERROR", "keyword 必填")
        return self.post("/xhs/search/users", {"keyword": keyword, "page": page})

    def user_notes(
        self,
        user_id: str = "",
        share_url: str = "",
        cursor: str | None = None,
        page_size: int = 20,
    ) -> tuple[dict, dict]:
        """小红书用户笔记列表。接口：xhs.users.notes。
        user_id 与 share_url 必须且只能填一个；游标分页：首页不传 cursor，之后回传响应的 next_cursor
        直到 has_more=false。注意：接口的 page 参数会被忽略，翻页只能用 cursor。"""
        body = {k: v for k, v in {"user_id": user_id, "share_url": share_url}.items() if v}
        if len(body) != 1:
            raise XmediError("VALIDATION_ERROR", "user_id / share_url 必须且只能提供一个")
        body["page_size"] = page_size
        if cursor:
            body["cursor"] = cursor
        return self.post("/xhs/users/notes", body)

    def note_detail(self, note_id: str = "", share_url: str = "") -> tuple[dict, dict]:
        """小红书笔记详情，含 stats（like/comment/collect/share）、正文、图集数等。接口：xhs.notes.detail"""
        body = {k: v for k, v in {"note_id": note_id, "share_url": share_url}.items() if v}
        if len(body) != 1:
            raise XmediError("VALIDATION_ERROR", "note_id / share_url 必须且只能提供一个")
        return self.post("/xhs/notes/detail", body)

    def balance(self) -> tuple[dict, dict]:
        """账户余额，不扣费。接口：account.balance"""
        return self.get("/account/balance")
