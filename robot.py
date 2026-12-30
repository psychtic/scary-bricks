"""python robot.py test-pictures | test-voice | episode"""
import json
import os
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import narration
import pictures
import publish
import story
import video

BASE = Path(__file__).parent
WORK = BASE / "work"


def load(name):
    return json.loads((BASE / name).read_text(encoding="utf-8"))


def test_pictures(settings):
    """Three pictures of the same boy, to check he looks the same each time."""
    characters = {"Chidi": "a 10 year old Nigerian boy toy figure, dark brown rounded head, short black hair, "
                           "red pyjama shirt, blue shorts"}
    moments = ["Inside a small dim bedroom, Chidi sits on his bed holding a phone, looking worried",
               "Inside a dark house, Chidi stands before a closed wooden door, eyes wide with fear",
               "Inside a dark kitchen, Chidi crouches under a table holding a lantern, frightened"]
    refs = pictures.portraits(settings["picture_style"], characters, WORK)
    publish.send_file("sendPhoto", "photo", refs["Chidi"], "This is Chidi. The next 3 should match him.")
    for i, moment in enumerate(moments, 1):
        path = WORK / ("test%d.jpg" % i)
        scene = {"picture": moment, "who": ["Chidi"]}
        pictures.scene_picture(settings["picture_style"], characters, scene, refs, path)
        publish.send_file("sendPhoto", "photo", path, "Test picture %d of 3: %s" % (i, moment))


def test_voice(settings):
    """A short sample of the storyteller, sent to Telegram."""
    lines = ["Listen closely... because Chidi did not.",
             "It was past midnight when the first knock came. Soft. Polite.",
             "Then... his mother's voice. \"Chidi, my son. Open the door.\"",
             "But his mother... was on the phone. And she was screaming at him not to move."]
    audios, note = narration.narrate(lines, WORK, settings)
    (WORK / "voice.txt").write_text("".join("file '%s'\n" % a.name for a in audios))
    out = WORK / "voice.mp3"
    video.run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "voice.txt", "voice.mp3"], cwd=WORK)
    publish.send_file("sendAudio", "audio", out, note)


def next_idea(history):
    ideas = [line.strip() for line in (BASE / "ideas.txt").read_text(encoding="utf-8").splitlines() if line.strip()]
    done = {h.get("idea") for h in history}
    return next((i for i in ideas if i not in done), "invent a fresh night-time legend")


def episode(settings):
    history = load("history.json")
    idea = next_idea(history)
    tale = story.write_story(settings, idea, [h["title"] for h in history])
    scenes = tale["scenes"]
    print("Story:", tale["title"], "-", len(scenes), "scenes", flush=True)

    refs = pictures.portraits(settings["picture_style"], tale["characters"], WORK)
    images = []
    for i, scene in enumerate(scenes):
        image = WORK / ("p%03d.jpg" % i)
        pictures.scene_picture(settings["picture_style"], tale["characters"], scene, refs, image)
        images.append(image)
        print("scene", i + 1, "of", len(scenes), flush=True)

    lines = [s["narration"] for s in scenes]
    audios, voice_note = narration.narrate(lines, WORK, settings)
    publish.say(voice_note)
    effects = [s.get("effect", "none") for s in scenes]
    full = video.assemble(WORK, "full", images, audios, lines, False, effects)
    shorts = []
    for n, part in enumerate(video.split_for_shorts(audios, settings["shorts"]), 1):
        shorts.append(video.assemble(WORK, "short%d" % n, [images[i] for i in part],
                                     [audios[i] for i in part], [lines[i] for i in part], True, [effects[i] for i in part]))

    run_id = uuid.uuid4().hex[:10]
    for n, short in enumerate(shorts, 1):
        publish.send_file("sendVideo", "video", short, "Short %d: %s" % (n, tale["title"]))
    small = WORK / "preview.mp4"
    video.preview(full, small)
    minutes = settings["reject_minutes"]
    if publish.youtube_ready():
        note = "Posts to YouTube in %d minutes unless you tap Reject." % minutes
        buttons = [{"text": "❌ Reject", "callback_data": "rej:" + run_id}]
    else:
        note, buttons = "YouTube is not connected yet, so nothing will be posted.", None
    publish.send_file("sendVideo", "video", small, "%s\n\n%s" % (tale["title"], note), buttons)

    result = "not posted (YouTube not connected)"
    if publish.youtube_ready():
        if publish.rejected_within(minutes, run_id):
            publish.say("Rejected. Nothing was posted: " + tale["title"])
            result = "rejected"
        else:
            description = "%s\n\n#scarystories #africantales" % tale["description"]
            vid = publish.upload(full, tale["title"], description)
            publish.say("Posted: https://youtu.be/" + vid)
            result = vid
            now = datetime.now(timezone.utc)
            for n, short in enumerate(shorts, 1):
                when = (now + timedelta(days=n)).strftime("%Y-%m-%dT%H:%M:%SZ")
                try:
                    publish.upload(short, "%s (Part %d) #Shorts" % (tale["title"][:75], n),
                                   "Full story: https://youtu.be/%s\n\n#scarystories" % vid, publish_at=when)
                    publish.say("Short %d is scheduled for %d day(s) from now." % (n, n))
                except Exception as e:
                    publish.say("Short %d did not upload: %s" % (n, str(e)[:200]))

    history.append({"title": tale["title"], "idea": idea, "result": result,
                    "date": datetime.now(timezone.utc).strftime("%Y-%m-%d")})
    (BASE / "history.json").write_text(json.dumps(history, indent=1), encoding="utf-8")


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "test-pictures"
    needed = ["CF_ACCOUNT_ID", "CF_API_TOKEN", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"]
    if mode == "episode":
        needed.append("GEMINI_API_KEY")
    if mode == "test-voice":
        needed = ["GEMINI_API_KEY", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"]
    missing = [k for k in needed if not os.environ.get(k)]
    if missing:
        sys.exit("Add these secrets first: " + ", ".join(missing))
    WORK.mkdir(exist_ok=True)
    settings = load("settings.json")
    try:
        {"test-pictures": test_pictures, "test-voice": test_voice, "episode": episode}[mode](settings)
    except Exception as e:
        try:
            publish.say("The robot stopped: %s" % str(e)[:500])
        except Exception:
            pass
        raise


if __name__ == "__main__":
    main()
