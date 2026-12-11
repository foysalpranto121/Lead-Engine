"""Telegram alerts to the company's own chat (never to leads)."""

import httpx


async def send(client: httpx.AsyncClient, token: str, chat_id: str, text: str) -> bool:
    r = await client.post(
        f"https://api.telegram.org/bot{token}/sendMessage",
        json={"chat_id": chat_id, "text": text[:3900], "disable_web_page_preview": True},
        timeout=httpx.Timeout(20.0),
    )
    return r.status_code == 200 and bool(r.json().get("ok"))
