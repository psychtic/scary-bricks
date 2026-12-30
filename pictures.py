"""Free pictures from Cloudflare Workers AI (FLUX.2 klein), using reference images.

Each character is drawn once. That drawing is then sent along with every scene the
character is in, so the face and clothes stay the same.
"""
import base64
import os
import subprocess
import time

import requests

MODEL = "@cf/black-forest-labs/flux-2-klein-4b"
MAX_REFERENCES = 4


def make_picture(prompt, path, references=(), size=(1024, 1024)):
    url = "https://api.cloudflare.com/client/v4/accounts/%s/ai/run/%s" % (os.environ["CF_ACCOUNT_ID"], MODEL)
    fields = [("prompt", (None, prompt[:2048])), ("width", (None, str(size[0]))), ("height", (None, str(size[1])))]
    for i, ref in enumerate(references[:MAX_REFERENCES]):
        fields.append(("input_image_%d" % i, (ref.name, ref.read_bytes(), "image/jpeg")))
    problem = ""
    for attempt in range(4):
        try:
            r = requests.post(url, headers={"Authorization": "Bearer " + os.environ["CF_API_TOKEN"]},
                              files=fields, timeout=240)
            if r.ok:
                if r.headers.get("content-type", "").startswith("image/"):
                    path.write_bytes(r.content)
                else:
                    path.write_bytes(base64.b64decode(r.json()["result"]["image"]))
                return
            problem = "%s %s" % (r.status_code, r.text[:300])
            if r.status_code in (400, 401, 403) and "flagged" not in r.text:
                break
            if r.status_code == 429 and "daily" in r.text:
                break
        except (requests.RequestException, KeyError, ValueError) as e:
            problem = str(e)[:200]
        time.sleep(10 * (attempt + 1))
    raise RuntimeError("Cloudflare could not make a picture: " + problem)


def portraits(style, characters, folder):
    """Draw each character once. Returns {name: small reference image}."""
    refs = {}
    for n, (name, look) in enumerate(list(characters.items())[:MAX_REFERENCES]):
        big, small = folder / ("character%d_full.jpg" % n), folder / ("character%d.jpg" % n)
        make_picture("%s. Character sheet: one single figure, %s. Full body, facing the viewer, "
                     "plain grey background, even light." % (style, look), big)
        # reference images must be smaller than 512x512
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(big), "-vf", "scale=500:500",
                        str(small)], check=True)
        refs[name] = small
    return refs


def scene_picture(style, characters, scene, refs, path):
    who = [n for n in scene.get("who", []) if n in refs]
    looks = " ".join("%s is the same figure as in image %d (%s): identical rounded head shape, face, hair, clothes and colours. Change only the pose and facial expression."
                     % (n, i, characters[n]) for i, n in enumerate(who))
    make_picture("%s. Scene: %s. %s" % (style, scene["picture"], looks), path, [refs[n] for n in who], size=(1280, 720))
