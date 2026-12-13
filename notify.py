#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""新笔记通知：通用 Webhook / Server酱 / 邮件。全部为可选配置，未配置则只打印日志。"""
from __future__ import annotations

import json
import logging
import smtplib
import urllib.request
import urllib.parse
from email.mime.text import MIMEText

log = logging.getLogger("notify")


def format_note_text(user_name: str, item: dict, detail: dict | None = None) -> str:
    """组织一条新笔记通知的纯文本内容。detail 为 xhs.notes.detail 的返回（可选）。"""
    lines = [
        f"小红书号「{user_name}」发布新笔记",
        f"标题：{item.get('title') or '(无标题)'}",
    ]
    if item.get("publish_time"):
        lines.append(f"发布时间：{item['publish_time']}")
    duration = item.get("duration_sec")
    if duration not in (None, "", 0):
        lines.append(f"时长：{duration} 秒")
    stats = (detail or {}).get("stats") or {}
    if stats:
        parts = []
        for key, label in (
            ("like", "点赞"), ("comment", "评论"),
            ("collect", "收藏"), ("share", "分享"),
        ):
            value = stats.get(key)
            if value not in (None, ""):
                parts.append(f"{label} {value}")
        if parts:
            lines.append("数据：" + " / ".join(parts))
    note_type = (detail or {}).get("note_type")
    if note_type:
        lines.append(f"类型：{note_type}")
    url = item.get("url") or (detail or {}).get("url") or ""
    if url:
        lines.append(f"链接：{url}")
    note_id = str(item.get("note_id") or item.get("id") or "")  # id 为旧名字段，仅兜底
    if note_id:
        lines.append(f"笔记 ID：{note_id}")
    return "\n".join(lines)


def notify(config: dict, title: str, text: str) -> None:
    """按配置分发通知。config 为 config.yaml 里 notify 一节。失败只记日志，不中断主流程。"""
    if not config:
        return
    if config.get("webhook_url"):
        try:
            _send_webhook(config["webhook_url"], title, text, config.get("webhook_format", "raw"))
        except Exception as exc:  # noqa: BLE001 - 通知失败不应中断监控
            log.warning("webhook 通知失败：%s", exc)
    if config.get("serverchan_sendkey"):
        try:
            _send_serverchan(config["serverchan_sendkey"], title, text)
        except Exception as exc:
            log.warning("Server酱通知失败：%s", exc)
    email = config.get("email") or {}
    if email.get("to"):
        try:
            _send_email(email, title, text)
        except Exception as exc:
            log.warning("邮件通知失败：%s", exc)


def _send_webhook(url: str, title: str, text: str, fmt: str) -> None:
    """通用 Webhook。fmt=raw 发原始 JSON；fmt=wecom 发企业微信机器人格式；fmt=feishu 发飞书机器人格式。"""
    if fmt == "wecom":
        payload = {"msgtype": "text", "text": {"content": f"{title}\n{text}"}}
    elif fmt == "feishu":
        payload = {"msg_type": "text", "content": {"text": f"{title}\n{text}"}}
    else:
        payload = {"title": title, "text": text}
    req = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        resp.read()


def _send_serverchan(sendkey: str, title: str, text: str) -> None:
    """Server酱（sctapi.ftqq.com）推送到微信。"""
    url = f"https://sctapi.ftqq.com/{sendkey}.send"
    body = urllib.parse.urlencode({"title": title, "desp": text}).encode("utf-8")
    req = urllib.request.Request(url, data=body, method="POST")
    with urllib.request.urlopen(req, timeout=15) as resp:
        resp.read()


def _send_email(email: dict, title: str, text: str) -> None:
    """SMTP 邮件。配置项：smtp_host / smtp_port / user / password / from / to（列表或逗号分隔）。"""
    recipients = email["to"]
    if isinstance(recipients, str):
        recipients = [r.strip() for r in recipients.split(",") if r.strip()]
    msg = MIMEText(text, "plain", "utf-8")
    msg["Subject"] = title
    msg["From"] = email.get("from") or email.get("user")
    msg["To"] = ", ".join(recipients)
    port = int(email.get("smtp_port", 465))
    if port == 465:
        smtp = smtplib.SMTP_SSL(email["smtp_host"], port, timeout=20)
    else:
        smtp = smtplib.SMTP(email["smtp_host"], port, timeout=20)
        smtp.starttls()
    with smtp:
        if email.get("user"):
            smtp.login(email["user"], email.get("password", ""))
        smtp.sendmail(msg["From"], recipients, msg.as_string())
