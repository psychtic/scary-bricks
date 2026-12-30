"""Voice, captions, background sound and video, using edge-tts and ffmpeg."""
import asyncio
import math
import subprocess
import time

FPS = 30
MAX_SHORT = 58.0  # seconds


def run(cmd, cwd=None):
    r = subprocess.run(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
    if r.returncode:
        raise RuntimeError("%s failed:\n%s" % (cmd[0], r.stdout[-900:]))
    return r.stdout


def seconds(path):
    return float(run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                      "-of", "csv=p=0", str(path)]).strip())


def speak(text, path, settings):
    import edge_tts

    async def go():
        await edge_tts.Communicate(text, settings["voice"], rate=settings["voice_rate"],
                                   pitch=settings["voice_pitch"]).save(str(path))

    for attempt in range(4):
        try:
            asyncio.run(go())
            return
        except Exception:
            if attempt == 3:
                raise
            time.sleep(5 * (attempt + 1))


def scene_frames(audio):
    return math.ceil((seconds(audio) + 0.15) * FPS)


def make_fog(path):
    """A soft cloudy texture, twice as wide as the video, that drifts across it."""
    run(["ffmpeg", "-y", "-f", "lavfi", "-i", "nullsrc=s=96x27,format=gray,geq=lum='random(1)*255'",
         "-vf", "scale=3840:1080:flags=bicubic,format=rgba,colorchannelmixer=aa=0.13", "-frames:v", "1", str(path)])


def scene_clip(image, frames, index, out, vertical, effect="none"):
    """One picture brought to life: slow zoom, drifting fog, lantern flicker and scary effects."""
    step = 0.12 / frames
    zoom = "1+%f*on" % step if index % 2 == 0 else "1.12-%f*on" % step
    if effect == "zoom":  # sudden punch in
        zoom = "min(1.3,1+on*0.025)"
    move = "zoompan=z='%s':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=%d:fps=%d" % (zoom, frames, FPS)
    if vertical:
        graph = ("[0:v]split[a][b];"
                 "[a]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=30:3,eq=brightness=-0.2[bg];"
                 "[b]scale=-2:2160,crop=2160:2160,%s:s=1080x1080[fg];"
                 "[bg][fg]overlay=0:(H-h)/2" % move)
    else:
        graph = "[0:v]scale=2400:1350:force_original_aspect_ratio=increase,crop=2400:1350,%s:s=1920x1080" % move
    fog = out.parent / "fog.png"
    if not fog.exists():
        make_fog(fog)
    light = "0.025*sin(n*0.7)*sin(n*0.23)"  # lantern flicker
    if effect == "lightning":
        light = "if(between(n,8,11)+between(n,16,18),0.45,%s)" % light
    graph += "[scene];[scene][1:v]overlay=x='-mod(n*1.5+%d,1900)':y=(H-h)/2," % (index * 137 % 900)
    graph += "eq=brightness='%s':eval=frame" % light
    if effect == "shake":
        graph += ",crop=iw-48:ih-48:24+18*sin(n*2.9):24+14*sin(n*3.7),scale=%s" % ("1080:1920" if vertical else "1920:1080")
    graph += ",format=yuv420p"
    run(["ffmpeg", "-y", "-i", str(image), "-i", str(fog), "-filter_complex", graph, "-frames:v", str(frames),
         "-r", str(FPS), "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", str(out)])


def ass_time(t):
    cs = int(round(t * 100))
    return "%d:%02d:%02d.%02d" % (cs // 360000, cs // 6000 % 60, cs // 100 % 60, cs % 100)


def write_captions(lines, lengths, path, vertical):
    """lines[i] is spoken during lengths[i] seconds; show about 6 words at a time."""
    w, h, size, margin = (1080, 1920, 68, 270) if vertical else (1920, 1080, 62, 70)
    out = ["[Script Info]", "ScriptType: v4.00+", "PlayResX: %d" % w, "PlayResY: %d" % h, "WrapStyle: 0", "",
           "[V4+ Styles]",
           "Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BackColour, Bold, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV",
           "Style: C,DejaVu Sans,%d,&H00FFFFFF,&H00000000,&H80000000,1,1,5,1,2,60,60,%d" % (size, margin), "",
           "[Events]", "Format: Layer, Start, End, Style, Text"]
    start = 0.0
    for line, length in zip(lines, lengths):
        words = line.replace("{", "(").replace("}", ")").replace("\\", " ").split()
        chunks = [words[i:i + 6] for i in range(0, len(words), 6)]
        t = start
        for chunk in chunks:
            end = t + length * len(chunk) / len(words)
            out.append("Dialogue: 0,%s,%s,C,%s" % (ass_time(t), ass_time(end), " ".join(chunk)))
            t = end
        start += length
    path.write_text("\n".join(out) + "\n", encoding="utf-8")


def assemble(work, name, images, audios, lines, vertical, effects=None):
    """Join scenes, add the voice, a low eerie hum and captions. Returns the mp4."""
    clips, wavs, lengths = [], [], []
    for i, (image, audio) in enumerate(zip(images, audios)):
        frames = scene_frames(audio)
        length = frames / FPS
        clip = work / ("%s_%03d.mp4" % (name, i))
        wav = work / ("%s_%03d.wav" % (name, i))
        scene_clip(image, frames, i, clip, vertical, effects[i] if effects else "none")
        run(["ffmpeg", "-y", "-i", str(audio), "-af", "apad", "-t", "%.6f" % length,
             "-ar", "44100", "-ac", "2", str(wav)])
        clips.append(clip)
        wavs.append(wav)
        lengths.append(length)
    for listing, files in ((name + "_v.txt", clips), (name + "_a.txt", wavs)):
        (work / listing).write_text("".join("file '%s'\n" % f.name for f in files))
    write_captions(lines, lengths, work / (name + ".ass"), vertical)
    total = sum(lengths)
    hum = ("sine=frequency=55:sample_rate=44100,volume=0.25[s];"
           "anoisesrc=color=brown:sample_rate=44100:amplitude=0.12[n];"
           "[s][n]amix=inputs=2:normalize=0,tremolo=f=0.15:d=0.7,volume=0.35[hum]")
    run(["ffmpeg", "-y",
         "-f", "concat", "-safe", "0", "-i", name + "_v.txt",
         "-f", "concat", "-safe", "0", "-i", name + "_a.txt",
         "-filter_complex", hum + ";[0:v]ass=%s.ass[v];[1:a][hum]amix=inputs=2:duration=first:normalize=0[a]" % name,
         "-map", "[v]", "-map", "[a]", "-t", "%.6f" % total,
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", name + ".mp4"], cwd=work)
    return work / (name + ".mp4")


def split_for_shorts(audios, count):
    """Consecutive parts of the story, each under a minute, from the beginning."""
    parts, current, used = [], [], 0.0
    for i, audio in enumerate(audios):
        length = scene_frames(audio) / FPS
        if current and used + length > MAX_SHORT:
            parts.append(current)
            if len(parts) == count:
                return parts
            current, used = [], 0.0
        current.append(i)
        used += length
    if current and used >= 30:
        parts.append(current)
    return parts[:count]


def preview(video, out):
    """Small copy for Telegram (bots can send up to 50 MB)."""
    kbps = max(200, int(42 * 8000 / seconds(video)) - 96)
    kbps = min(kbps, 1500)
    run(["ffmpeg", "-y", "-i", str(video), "-vf", "scale=640:-2", "-c:v", "libx264", "-preset", "veryfast",
         "-b:v", "%dk" % kbps, "-maxrate", "%dk" % kbps, "-bufsize", "%dk" % (kbps * 2),
         "-c:a", "aac", "-b:a", "96k", str(out)])
