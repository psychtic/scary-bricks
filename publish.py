"""Telegram preview with a Reject button, then YouTube upload."""
import json
import os
import time

import requests


def tg(method, **kw):
    try:
        r = requests.post("https://api.telegram.org/bot%s/%s" % (os.environ["TELEGRAM_BOT_TOKEN"], method),
                          timeout=300, **kw)
    except requests.RequestException:
        # never print the request address: it contains the bot key
        raise RuntimeError("Could not reach Telegram (%s)" % method)
    if not r.ok:
        raise RuntimeError("Telegram said: %s" % r.text[:200])
    return r.json()["result"]


def say(text):
    tg("sendMessage", data={"chat_id": os.environ["TELEGRAM_CHAT_ID"], "text": text})


def send_file(method, field, path, caption, buttons=None):
    data = {"chat_id": os.environ["TELEGRAM_CHAT_ID"], "caption": caption[:1000]}
    if buttons:
        data["reply_markup"] = json.dumps({"inline_keyboard": [buttons]})
    with open(path, "rb") as f:
        return tg(method, data=data, files={field: f})


def rejected_within(minutes, run_id):
    """Wait, and return True as soon as you tap Reject."""
    deadline = time.time() + minutes * 60
    offset = None
    while time.time() < deadline:
        data = {"timeout": 0, "allowed_updates": json.dumps(["callback_query"])}
        if offset:
            data["offset"] = offset
        try:
            updates = tg("getUpdates", data=data)
        except RuntimeError as e:
            print(e)
            updates = []
        for u in updates:
            offset = u["update_id"] + 1
            q = u.get("callback_query") or {}
            chat = str(q.get("message", {}).get("chat", {}).get("id"))
            if q.get("data") == "rej:" + run_id and chat == os.environ["TELEGRAM_CHAT_ID"]:
                return True
        time.sleep(20)
    # one last check must succeed, otherwise a Reject tap could be missed
    final = tg("getUpdates", data={"timeout": 0, **({"offset": offset} if offset else {})})
    return any((u.get("callback_query") or {}).get("data") == "rej:" + run_id for u in final)


def youtube_ready():
    return all(os.environ.get(k) for k in ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN"))


def upload(path, title, description, publish_at=None):
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload

    creds = Credentials(None, refresh_token=os.environ["YT_REFRESH_TOKEN"],
                        token_uri="https://oauth2.googleapis.com/token",
                        client_id=os.environ["YT_CLIENT_ID"], client_secret=os.environ["YT_CLIENT_SECRET"],
                        scopes=["https://www.googleapis.com/auth/youtube.upload"])
    yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
    status = {"privacyStatus": "public", "selfDeclaredMadeForKids": False}
    if publish_at:  # scheduled videos must start as private
        status.update(privacyStatus="private", publishAt=publish_at)
    req = yt.videos().insert(
        part="snippet,status",
        body={"snippet": {"title": title[:100], "description": description[:4900], "categoryId": "24"},
              "status": status},
        media_body=MediaFileUpload(str(path), mimetype="video/mp4", resumable=True))
    response = None
    while response is None:
        _, response = req.next_chunk()
    return response["id"]
