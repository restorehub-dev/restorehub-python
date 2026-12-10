"""Receive Restore Hub widget webhooks with Flask.

RESTOREHUB_WEBHOOK_SECRET=whsec_... flask --app examples.flask_webhook run
"""

import os

from flask import Flask, abort, request

from restorehub import webhooks

app = Flask(__name__)
SECRET = os.environ.get("RESTOREHUB_WEBHOOK_SECRET", "")


@app.post("/webhooks/restorehub")
def restorehub_webhook() -> dict[str, bool]:
    raw = request.get_data()  # raw bytes: never re-serialize before verifying
    try:
        event = webhooks.construct_event(raw, request.headers.get(webhooks.SIGNATURE_HEADER), SECRET)
    except webhooks.WebhookVerificationError:
        abort(400)
    if event.get("type") == "member.verified":
        print("verified:", event.get("data"))
    return {"ok": True}
