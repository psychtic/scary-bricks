"""Ask Gemini for a new scary story, split into scenes."""
import json
import os

import requests

PROMPT = """You write original scary stories told with toy block figures for the YouTube channel "{channel}".
Story idea: {idea}
Do not reuse any of these earlier titles or plots: {used}

Rules:
- Creepy and suspenseful. No blood, gore, injury, death on screen, self-harm or cruelty to children.
- Set in an African village or town. Simple English that is easy to hear.
- About {words} words of narration in total, in 40 to 50 scenes of 10 to 22 words each.
- The first sentence must be a strong hook. No greetings, no "welcome".
- Plant an open question every few scenes and end with a twist.
- Write it the way a person tells a story aloud: short sentences, pauses with "...", talking to the listener.
- Give each scene an "effect": "none" for most, "shake" for terror, "lightning" for a shock, "zoom" for a sudden reveal.
- At most 3 characters. Never mention any toy brand. Toy figures have rounded heads.
- Each "picture" starts with the place (for example "Inside a small dim bedroom"), says the facial
  expression of anyone in it, and keeps the same room described the same way across scenes.

Return JSON only:
{{"title": "max 70 characters",
 "description": "2 sentences",
 "characters": {{"Name": "exact look: age, skin, hair, clothes and colours"}},
 "scenes": [{{"narration": "...", "picture": "what we see, one moment, no dialogue text", "who": ["Name"], "effect": "none"}}]}}
"""


def check(story):
    """Raise if the story is missing something the video maker needs."""
    if not story["title"] or not isinstance(story["characters"], dict):
        raise ValueError("no title or characters")
    if not 25 <= len(story["scenes"]) <= 70:
        raise ValueError("wrong number of scenes: %d" % len(story["scenes"]))
    for scene in story["scenes"]:
        if not scene["narration"].strip() or not scene["picture"].strip():
            raise ValueError("empty scene")
    words = sum(len(s["narration"].split()) for s in story["scenes"])
    if words < 550:
        raise ValueError("story too short: %d words" % words)
    return story


def write_story(settings, idea, used):
    prompt = PROMPT.format(channel=settings["channel_name"], idea=idea,
                           used="; ".join(used[-40:]) or "none yet",
                           words=settings["words_per_story"])
    body = {"contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 1.0}}
    errors = []
    for model in settings["models"] * 2:
        try:
            r = requests.post(
                "https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent" % model,
                headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]}, json=body, timeout=180)
            r.raise_for_status()
            text = r.json()["candidates"][0]["content"]["parts"][0]["text"]
            return check(json.loads(text))
        except (requests.RequestException, KeyError, IndexError, TypeError, ValueError) as e:
            errors.append("%s: %s" % (model, str(e)[:120]))
    raise RuntimeError("Gemini could not write the story. " + " | ".join(errors[:4]))
