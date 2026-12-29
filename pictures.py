"""Free pictures from Cloudflare Workers AI (FLUX.1 schnell)."""
import base64
import os
import time

import requests

MODEL = "@cf/black-forest-labs/flux-1-schnell"


def prompt_for(style, characters, scene):
    looks = ". ".join("%s is %s" % (n, characters[n]) for n in scene.get("who", []) if n in characters)
    # FLUX on Cloudflare accepts up to 2048 characters
    return ("%s. %s. Scene: %s" % (style, looks, scene["picture"]))[:2048]


def make_picture(prompt, path, seed=7):
    url = "https://api.cloudflare.com/client/v4/accounts/%s/ai/run/%s" % (os.environ["CF_ACCOUNT_ID"], MODEL)
    problem = ""
    for attempt in range(4):
        try:
            r = requests.post(url, headers={"Authorization": "Bearer " + os.environ["CF_API_TOKEN"]},
                              json={"prompt": prompt, "steps": 4, "seed": seed}, timeout=180)
            if r.ok:
                path.write_bytes(base64.b64decode(r.json()["result"]["image"]))
                return
            problem = "%s %s" % (r.status_code, r.text[:200])
            if r.status_code in (401, 403):
                break
        except (requests.RequestException, KeyError, ValueError) as e:
            problem = str(e)[:200]
        time.sleep(10 * (attempt + 1))
    raise RuntimeError("Cloudflare could not make a picture: " + problem)
