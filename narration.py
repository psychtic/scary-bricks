"""The storyteller voice.

Gemini text-to-speech reads several scenes in one go (so it flows like a person telling
a story, and uses few free requests). The recording is then cut at the pauses.
If Gemini cannot be used, the whole episode falls back to the plain edge-tts voice.
"""
import base64
import os
import re
import time
import wave

import requests

import video

CHUNK = 8          # scenes read per request
WAIT = 25          # seconds between requests (free tier allows only a few a minute)


def request_speech(text, settings):
    problem = ""
    for model in settings["voice_models"]:
        for styled in (True, False):
            part = {"text": text}
            if styled:
                part["speechMetadata"] = {"style": settings["voice_style"]}
            body = {"contents": [{"role": "user", "parts": [part]}],
                    "generationConfig": {"responseModalities": ["AUDIO"], "speechConfig": {
                        "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": settings["storyteller"]}}}}}
            for attempt in range(3):
                try:
                    r = requests.post(
                        "https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent" % model,
                        headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]}, json=body, timeout=300)
                    if r.ok:
                        data = r.json()["candidates"][0]["content"]["parts"][0]["inlineData"]["data"]
                        return base64.b64decode(data)
                    problem = "%s %s %s" % (model, r.status_code, r.text[:200])
                    if r.status_code != 429 and r.status_code < 500:
                        break
                except (requests.RequestException, KeyError, IndexError, ValueError) as e:
                    problem = "%s %s" % (model, str(e)[:200])
                time.sleep(40)
    raise RuntimeError(problem)


def save_wav(data, path):
    if data[:4] == b"RIFF":
        path.write_bytes(data)
        return
    with wave.open(str(path), "wb") as f:     # raw 16-bit, 24 kHz, mono
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(24000)
        f.writeframes(data)


def cut_points(path, lines):
    """Where each scene ends: estimated from text length, then moved to the nearest pause."""
    total = video.seconds(path)
    log = video.run(["ffmpeg", "-i", str(path), "-af", "silencedetect=noise=-35dB:d=0.2", "-f", "null", "-"])
    starts = [float(x) for x in re.findall(r"silence_start: (-?[\d.]+)", log)]
    ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", log)]
    pauses = [(a + b) / 2 for a, b in zip(starts, ends)]
    sizes = [len(line) for line in lines]
    points, previous, done = [0.0], 0.0, 0
    for size in sizes[:-1]:
        done += size
        guess = total * done / sum(sizes)
        near = [p for p in pauses if abs(p - guess) < 1.8 and p > previous + 0.5]
        previous = min(near, key=lambda p: abs(p - guess)) if near else max(guess, previous + 0.5)
        points.append(previous)
    return points + [total]


def storyteller(lines, folder, settings):
    audios = []
    for n, first in enumerate(range(0, len(lines), CHUNK)):
        group = lines[first:first + CHUNK]
        if n:
            time.sleep(WAIT)
        whole = folder / ("voice%02d.wav" % n)
        save_wav(request_speech("\n\n".join(group), settings), whole)
        points = cut_points(whole, group)
        for i in range(len(group)):
            out = folder / ("s%03d.wav" % (first + i))
            video.run(["ffmpeg", "-y", "-i", str(whole), "-ss", "%.3f" % points[i],
                       "-to", "%.3f" % points[i + 1], str(out)])
            audios.append(out)
        print("voice", len(audios), "of", len(lines), flush=True)
    return audios


def narrate(lines, folder, settings):
    """Returns (one sound file per scene, a note about which voice was used)."""
    try:
        return storyteller(lines, folder, settings), "Voice: Gemini storyteller."
    except Exception as e:
        problem = str(e)[:250]
        print("Gemini voice failed:", problem, flush=True)
    audios = []
    for i, line in enumerate(lines):
        out = folder / ("s%03d.mp3" % i)
        video.speak(line, out, settings)
        audios.append(out)
    return audios, "Voice: backup robot voice, because Gemini voice failed: " + problem
