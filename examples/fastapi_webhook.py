"""Receive Restore Hub widget webhooks with FastAPI.

RESTOREHUB_WEBHOOK_SECRET=whsec_... uvicorn examples.fastapi_webhook:app
"""

import os

from fastapi import FastAPI, HTTPException, Request

from restorehub import webhooks

app = FastAPI()
SECRET = os.environ.get("RESTOREHUB_WEBHOOK_SECRET", "")


@app.post("/webhooks/restorehub")
async def restorehub_webhook(request: Request) -> dict[str, bool]:
    raw = await request.body()  # raw bytes: never re-serialize before verifying
    try:
        event = webhooks.construct_event(raw, request.headers.get(webhooks.SIGNATURE_HEADER), SECRET)
    except webhooks.WebhookVerificationError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    if event.get("type") == "member.verified":
        print("verified:", event.get("data"))
    return {"ok": True}
