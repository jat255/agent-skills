#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["mlx-whisper", "numpy", "soundfile", "static-ffmpeg"]
# ///
"""Clean up a narrated screen recording: crop, cut stutters and ums, add captions.

Every subcommand reads and writes files in one work folder (--work), so the
steps can run one at a time with a review between them. Run with:

    uv run --script screencast.py <command> ...

Commands, in the usual order:
    top-strip   save the top of one frame as a PNG, to measure a menu bar
    crop        cut N pixels from the top of every frame
    transcribe  word-timed transcripts of the narration (two Whisper models)
    find-cuts   propose cuts: repeated words, transcribed ums, voiced pauses
    verify      re-transcribe around each cut; move or drop cuts that clip words
    audition    one audio file with each cut read out, before and after
    apply       render the video without the approved cuts
    captions    transcribe the final video to an SRT file
    burn        draw the SRT captions into the video
"""

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

SMALL = "mlx-community/whisper-small-mlx"
TURBO = "mlx-community/whisper-large-v3-turbo"
# Whisper leaves ums out of transcripts unless the prompt shows some.
FILLER_PROMPT = "Umm, so, uh, I- I mean, like, um, you know, the the, uh, hmm, okay."
FILLERS = {"um", "umm", "uh", "uhh", "erm", "hmm", "ah", "mm", "mhm"}
SR = 16000
CAPTION_STYLE = ("FontName=Arial,FontSize=10,PrimaryColour=&H00FFFFFF,OutlineColour=&H40000000,"
                 "BackColour=&H40000000,BorderStyle=3,Outline=2,Shadow=0,MarginV=22")


def run(cmd):
	subprocess.run(cmd, check=True)


def system_ffmpeg():
	path = shutil.which("ffmpeg")
	if not path:
		sys.exit("ffmpeg is not on PATH. Install it with: brew install ffmpeg")
	return path


def libass_ffmpeg():
	"""An ffmpeg build with the subtitles filter. Homebrew's ffmpeg has none."""
	import static_ffmpeg.run as sfr
	return sfr.get_or_fetch_platform_executables_else_raise()[0]


def token(text):
	return re.sub(r"[^a-z0-9']", "", text.lower())


def load_words(path):
	data = json.loads(Path(path).read_text())
	return [w for s in data["segments"] for w in s.get("words", [])]


def load_audio(work):
	audio, _ = sf.read(work / "audio.wav")
	return audio.astype(np.float32)


def rms_db(audio, t0, t1):
	seg = audio[max(0, int(t0 * SR)):max(0, int(t1 * SR))]
	if len(seg) == 0:
		return -120.0
	return float(20 * np.log10(np.sqrt(np.mean(seg ** 2)) + 1e-9))


def quietest(audio, lo, hi):
	"""The start of the quietest 10 ms window between lo and hi."""
	if hi - lo < 0.01:
		return round(lo, 3)
	return round(float(min(np.arange(lo, hi, 0.005), key=lambda t: rms_db(audio, t, t + 0.01))), 3)


def transcribe_array(audio, model, **kw):
	import mlx_whisper
	return mlx_whisper.transcribe(audio, path_or_hf_repo=model, language="en", **kw)


def fmt(t):
	m, s = divmod(t, 60)
	return f"{int(m)}:{s:05.2f}"


# ---------------------------------------------------------------- commands

def cmd_top_strip(a):
	out = Path(a.out)
	run([system_ffmpeg(), "-v", "error", "-y", "-ss", str(a.at), "-i", a.video, "-frames:v", "1",
	     "-vf", "crop=iw:160:0:0", out])
	print(f"Wrote {out}. Find the first row below the menu bar and pass it to crop --top.")


def cmd_crop(a):
	top = a.top + (a.top % 2)  # libx264 needs an even height
	run([system_ffmpeg(), "-v", "error", "-y", "-i", a.video, "-vf", f"crop=iw:ih-{top}:0:{top}",
	     "-fps_mode", "passthrough", "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "copy",
	     "-movflags", "+faststart", a.out])
	print(f"Wrote {a.out}, {top} pixels shorter.")


def cmd_transcribe(a):
	work = Path(a.work)
	work.mkdir(parents=True, exist_ok=True)
	run([system_ffmpeg(), "-v", "error", "-y", "-i", a.video, "-vn", "-ac", "1", "-ar", str(SR),
	     work / "audio.wav"])
	audio = load_audio(work)
	# The small model keeps repeated words ("the the"); turbo has better word timing.
	small = transcribe_chunked(audio, SMALL)
	(work / "words_small.json").write_text(json.dumps(small))
	turbo = transcribe_chunked(audio, TURBO, condition_on_previous_text=False)
	(work / "words_turbo.json").write_text(json.dumps(turbo))
	print(f"Wrote transcripts to {work}. Text:\n{turbo['text'].strip()[:600]}...")


def transcribe_chunked(audio, model, chunk=45.0, **kw):
	"""Transcribe in chunks of about 45 s, split at quiet moments, each with the filler
	prompt. On one long transcription the prompt only reaches the first minute, and
	Whisper stops writing ums after that."""
	total = len(audio) / SR
	bounds, t = [0.0], chunk
	while t < total - 10:
		bounds.append(quietest(audio, t - 3, t + 3))
		t = bounds[-1] + chunk
	bounds.append(total)
	segments, text = [], []
	for s, e in zip(bounds, bounds[1:]):
		part = transcribe_array(audio[int(s * SR):int(e * SR)], model, word_timestamps=True,
		                        initial_prompt=FILLER_PROMPT, **kw)
		for seg in part["segments"]:
			seg["start"] += s
			seg["end"] += s
			for w in seg.get("words", []):
				w["start"] += s
				w["end"] += s
			segments.append(seg)
		text.append(part["text"])
	return {"text": " ".join(text), "segments": segments}


def cmd_find_cuts(a):
	work = Path(a.work)
	audio = load_audio(work)
	small = load_words(work / "words_small.json")
	turbo = load_words(work / "words_turbo.json")
	# Noise floor: the 10th percentile of 50 ms windows. A pause is "voiced" when
	# most of its windows are well above it (an um or a breath, not silence).
	frames = [rms_db(audio, t, t + 0.05) for t in np.arange(0, len(audio) / SR - 0.05, 0.05)]
	voiced_db = float(np.percentile(frames, 10)) + a.voiced_above
	cands = []

	def overlaps(s, e, pad=0.0):
		return any(c["start"] - pad < e and s < c["end"] + pad for c in cands)

	def add(prefix, kind, s, e, context):
		if e - s < 0.1 or overlaps(s, e, 0.3):
			return
		n = sum(1 for c in cands if c["id"].startswith(prefix)) + 1
		cands.append(dict(id=f"{prefix}{n}", kind=kind, start=s, end=e, context=context, status="proposed"))

	def ctx(words, i):
		return " ".join(w["word"].strip() for w in words[max(0, i - 6):i + 6])

	# Repeated words: cut the first copy. Whisper's timestamps tend to be early,
	# so the cut starts no earlier than the transcript says.
	for i in range(1, len(small)):
		p, w = small[i - 1], small[i]
		if token(p["word"]) and token(p["word"]) == token(w["word"]) and w["start"] - p["end"] < 0.5:
			s = quietest(audio, p["start"], p["start"] + 0.05)
			e = quietest(audio, w["start"] - 0.05, w["start"])
			add("S", "repeat", s, e, ctx(small, i))
	# Transcribed ums: cut the gap between the real words on each side.
	for words in (turbo, small):
		for i, w in enumerate(words):
			if token(w["word"]) not in FILLERS:
				continue
			prev = [j for j in range(i) if token(words[j]["word"]) not in FILLERS]
			nxt = [j for j in range(i + 1, len(words)) if token(words[j]["word"]) not in FILLERS]
			if not prev or not nxt:
				continue
			g0, g1 = words[prev[-1]]["end"] + 0.05, words[nxt[0]]["start"] - 0.05
			add("U", "um", quietest(audio, g0, g0 + 0.04), quietest(audio, g1 - 0.04, g1), ctx(words, i))
	# Voiced pauses that the transcript skipped: probably ums. Keep 0.1 s each side.
	for i in range(1, len(turbo)):
		g0, g1 = turbo[i - 1]["end"], turbo[i]["start"]
		if g1 - g0 < 0.3:
			continue
		wins = [rms_db(audio, t, t + 0.05) > voiced_db for t in np.arange(g0, g1 - 0.05, 0.05)]
		if sum(wins) >= 4 and sum(wins) >= 0.5 * len(wins):
			add("G", "voiced pause", round(g0 + 0.1, 3), round(g1 - 0.1, 3), ctx(turbo, i))
	cands.sort(key=lambda c: c["start"])
	(work / "candidates.json").write_text(json.dumps(cands, indent=1))
	write_table(work, cands)
	print(f"{len(cands)} candidates, {sum(c['end'] - c['start'] for c in cands):.1f} s. See {work / 'candidates.md'}")


def write_table(work, cands):
	lines = ["| ID | Kind | Time | Length | Status | Context |", "|---|---|---|---|---|---|"]
	for c in cands:
		lines.append(f"| {c['id']} | {c['kind']} | {fmt(c['start'])} | {c['end'] - c['start']:.2f} s | "
		             f"{c['status']} | {c['context']} |")
	(work / "candidates.md").write_text("\n".join(lines) + "\n")


def words_of(text):
	out = []
	for t in map(token, text.split()):
		if t and t not in FILLERS and (not out or out[-1] != t):
			out.append(t)  # drop fillers and collapse repeats, so only real changes differ
	return out


def cmd_verify(a):
	work = Path(a.work)
	audio = load_audio(work)
	cands = json.loads((work / "candidates.json").read_text())
	pad = 1.5

	def heard(s, e):
		p, q = max(0, s - pad), e + pad
		before = audio[int(p * SR):int(q * SR)]
		after = np.concatenate([audio[int(p * SR):int(s * SR)], audio[int(e * SR):int(q * SR)]])
		b = transcribe_array(before, TURBO)["text"]
		return b, transcribe_array(after, TURBO)["text"]

	for c in cands:
		if c["status"] == "rejected":
			continue
		b, after = heard(c["start"], c["end"])
		c["heard_before"], c["heard_after"] = b.strip(), after.strip()
		if words_of(b) == words_of(after):
			c["status"] = "verified"
			continue
		# Try moving the cut away from the words on each side.
		tries = ([(c["start"] + d, c["end"]) for d in (0.05, 0.1, 0.15, 0.2, 0.25, 0.3)] +
		         [(c["start"], c["end"] - d) for d in (0.05, 0.1, 0.15)] +
		         [(c["start"] + d, c["end"] - d) for d in (0.05, 0.1)])
		for s, e in tries:
			if e - s < 0.1:
				continue
			_, after = heard(s, e)
			if words_of(b) == words_of(after):
				c.update(start=round(s, 3), end=round(e, 3), status="moved", heard_after=after.strip())
				break
		else:
			c["status"] = "rejected"
		print(f"{c['id']} {c['status']}: {c['heard_before']!r} -> {c['heard_after']!r}", flush=True)
	(work / "candidates.json").write_text(json.dumps(cands, indent=1))
	write_table(work, cands)
	kept = [c for c in cands if c["status"] != "rejected"]
	print(f"{len(kept)} of {len(cands)} cuts kept, {sum(c['end'] - c['start'] for c in kept):.1f} s.")


def kept_cuts(work, ids):
	cands = [c for c in json.loads((work / "candidates.json").read_text()) if c["status"] != "rejected"]
	if ids != "all":
		wanted = set(ids.split(","))
		cands = [c for c in cands if c["id"] in wanted]
	return sorted(cands, key=lambda c: c["start"])


def cmd_audition(a):
	work = Path(a.work)
	audio = load_audio(work)
	fade = int(0.01 * SR)

	def join(p, q):
		n = min(fade, len(p), len(q))
		r = np.linspace(1, 0, n, dtype=np.float32)
		return np.concatenate([p[:-n], p[-n:] * r + q[:n] * (1 - r), q[n:]])

	def clip(t0, t1):
		return audio[max(0, int(t0 * SR)):int(t1 * SR)]

	parts, gap = [], np.zeros(int(0.5 * SR), np.float32)
	for c in kept_cuts(work, a.ids):
		label = work / "label.aiff"
		run(["say", "-o", label, re.sub(r"(\D)(\d)", r"\1 \2", c["id"])])
		run([system_ffmpeg(), "-v", "error", "-y", "-i", label, "-ar", str(SR), "-ac", "1", work / "label.wav"])
		spoken, _ = sf.read(work / "label.wav")
		p, q = c["start"] - 1.5, c["end"] + 1.5
		parts += [spoken.astype(np.float32), gap, clip(p, q), gap,
		          join(clip(p, c["start"]), clip(c["end"], q)), np.zeros(SR, np.float32)]
	sf.write(work / "audition.wav", np.concatenate(parts), SR)
	run([system_ffmpeg(), "-v", "error", "-y", "-i", work / "audition.wav", "-c:a", "aac", "-b:a", "128k", a.out])
	print(f"Wrote {a.out}")


def cmd_apply(a):
	work = Path(a.work)
	cuts = kept_cuts(work, a.ids)
	dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
	                            a.video], capture_output=True, text=True, check=True).stdout)
	keep, t = [], 0.0
	for c in cuts:
		if c["start"] > t:
			keep.append((t, c["start"]))
		t = max(t, c["end"])
	keep.append((t, dur))
	lines = []
	for i, (s, e) in enumerate(keep):
		lines.append(f"[0:v]trim=start={s:.3f}:end={e:.3f},setpts=PTS-STARTPTS[v{i}];")
		lines.append(f"[0:a]atrim=start={s:.3f}:end={e:.3f},asetpts=PTS-STARTPTS[a{i}];")
	lines.append("".join(f"[v{i}][a{i}]" for i in range(len(keep))) + f"concat=n={len(keep)}:v=1:a=1[v][a]")
	script = work / "cuts.filter"
	script.write_text("\n".join(lines))
	run([system_ffmpeg(), "-v", "error", "-y", "-i", a.video, "-/filter_complex", script, "-map", "[v]",
	     "-map", "[a]", "-fps_mode", "passthrough", "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
	     "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", a.out])
	removed = sum(c["end"] - c["start"] for c in cuts)
	print(f"Wrote {a.out}: {len(cuts)} cuts, {removed:.1f} s removed.")


def cmd_captions(a):
	work = Path(a.work)
	work.mkdir(parents=True, exist_ok=True)
	wav = work / "final.wav"
	run([system_ffmpeg(), "-v", "error", "-y", "-i", a.video, "-vn", "-ac", "1", "-ar", str(SR), wav])
	audio, _ = sf.read(wav)
	result = transcribe_array(audio.astype(np.float32), TURBO, word_timestamps=True,
	                          initial_prompt=a.vocabulary or None)
	from mlx_whisper.writers import get_writer
	out = Path(a.out)
	get_writer("srt", str(out.parent))(result, str(out.with_suffix(".wav")),
	                                     {"max_line_width": 42, "max_line_count": 2, "highlight_words": False})
	print(f"Wrote {out}. Proofread it before burning it in.")


def cmd_burn(a):
	srt = Path(a.srt).resolve()
	style = a.style or CAPTION_STYLE
	# The subtitles filter takes a filter argument, so ':' and '\' in the path need escaping.
	esc = str(srt).replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")
	run([libass_ffmpeg(), "-v", "error", "-y", "-i", a.video, "-vf",
	     f"subtitles='{esc}':fontsdir=/System/Library/Fonts/Supplemental:force_style='{style}'",
	     "-fps_mode", "passthrough", "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "copy",
	     "-movflags", "+faststart", a.out])
	print(f"Wrote {a.out}")


def main():
	ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
	sub = ap.add_subparsers(dest="cmd", required=True)
	p = sub.add_parser("top-strip"); p.add_argument("video"); p.add_argument("--at", type=float, default=30)
	p.add_argument("--out", required=True); p.set_defaults(f=cmd_top_strip)
	p = sub.add_parser("crop"); p.add_argument("video"); p.add_argument("--top", type=int, required=True)
	p.add_argument("--out", required=True); p.set_defaults(f=cmd_crop)
	p = sub.add_parser("transcribe"); p.add_argument("video"); p.add_argument("--work", required=True)
	p.set_defaults(f=cmd_transcribe)
	p = sub.add_parser("find-cuts"); p.add_argument("--work", required=True)
	p.add_argument("--voiced-above", type=float, default=8.0, help="dB above the noise floor that counts as sound")
	p.set_defaults(f=cmd_find_cuts)
	p = sub.add_parser("verify"); p.add_argument("--work", required=True); p.set_defaults(f=cmd_verify)
	p = sub.add_parser("audition"); p.add_argument("--work", required=True); p.add_argument("--ids", default="all")
	p.add_argument("--out", required=True); p.set_defaults(f=cmd_audition)
	p = sub.add_parser("apply"); p.add_argument("video"); p.add_argument("--work", required=True)
	p.add_argument("--ids", default="all"); p.add_argument("--out", required=True); p.set_defaults(f=cmd_apply)
	p = sub.add_parser("captions"); p.add_argument("video"); p.add_argument("--work", required=True)
	p.add_argument("--vocabulary", default="", help="names and terms, comma separated, to spell right")
	p.add_argument("--out", required=True); p.set_defaults(f=cmd_captions)
	p = sub.add_parser("burn"); p.add_argument("video"); p.add_argument("--srt", required=True)
	p.add_argument("--style", default=""); p.add_argument("--out", required=True); p.set_defaults(f=cmd_burn)
	a = ap.parse_args()
	a.f(a)


if __name__ == "__main__":
	main()
