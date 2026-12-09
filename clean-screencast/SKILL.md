---
name: clean-screencast
description: Use when someone has a raw narrated screen recording or demo video and wants it cleaned up for sharing - cutting stutters, repeated words, ums and long pauses, cropping off the macOS menu bar, or adding burned-in captions or subtitles. Also use when asked to "edit my screencast", "remove the ums", "add captions to this video", or to transcribe a recording to SRT.
---

# Clean up a narrated screencast

One script, `scripts/screencast.py`, does each step. Every step reads and writes one work folder, so the person can review between steps. Run it with `uv run --script <skill-dir>/scripts/screencast.py <command>`. It needs macOS on Apple silicon (Whisper runs with MLX), `ffmpeg` from Homebrew, and `uv`. The first run downloads two Whisper models (about 2 GB).

Write every output next to the source video with a new name (`<name> - edited.mp4`). Never overwrite the person's recording.

## Steps

1. **Look at the recording first.** Run `ffprobe` for the length and size, and make contact sheets (`ffmpeg -i in.mp4 -vf "fps=1/10,scale=656:-1,tile=3x3" sheet_%02d.png`) and read them. Report anything that should be fixed or hidden before sharing: private information on screen (calendar entries in the menu bar, notifications, email, home-folder paths), text too small to read, long stretches on one still frame.

2. **Crop the menu bar, when the person asks or agrees.**
   ```
   screencast.py top-strip in.mp4 --out top.png      # read the PNG, find the first row of the window
   screencast.py crop in.mp4 --top 52 --out "<name> - no menu bar.mp4"
   ```
   On a Retina screen the menu bar is about 50 pixels. Check the number on the PNG, then check one frame of the output.

3. **Find the cuts.**
   ```
   screencast.py transcribe in.mp4 --work W
   screencast.py find-cuts --work W
   screencast.py verify --work W
   ```
   `find-cuts` proposes three kinds of cut. `S` cuts remove the first copy of a repeated word. `U` cuts remove ums that Whisper wrote down. `G` cuts shorten pauses with sound in them, which are usually ums that Whisper left out. `verify` transcribes the audio around each cut before and after, and moves or rejects any cut that changes a word. Run `verify` every time: Whisper's word times are often 0.1 to 0.2 seconds early, so an unverified cut clips the end of the word before it ("versions" becomes "version", "Git" becomes "yet").

4. **Get approval.** Make the audition file and give it to the person with the table from `W/candidates.md`:
   ```
   screencast.py audition --work W --out "<name> - cut audition.m4a"
   ```
   For each cut it says the ID, plays three seconds as recorded, then the same three seconds with the cut. Ask which IDs to drop. Explain the `G` cuts are the least certain.

5. **Render the approved cuts.**
   ```
   screencast.py apply in.mp4 --work W --ids all --out "<name> - edited.mp4"
   ```
   Pass `--ids S1,S2,U3` to keep only some. Check with `ffprobe` that the audio and video lengths differ by no more than they did in the source.

6. **Captions.**
   ```
   screencast.py captions "<name> - edited.mp4" --work W --vocabulary "Positron, Git, Maya Okafor" --out "<name> - edited.srt"
   ```
   Give `--vocabulary` the product names, people's names and terms in the recording. Then read the whole SRT and fix the mistakes (misheard names, lower-case product names, a hyphenated word split across captions). Ask the person about any phrase you cannot make out.

7. **Burn the captions in.**
   ```
   screencast.py burn "<name> - edited.mp4" --srt "<name> - edited.srt" --out "<name> - edited - captions.mp4"
   ```
   The default style is white text on a dark box, bottom center. Extract one frame with a caption and read it, to check the caption does not cover something the viewer needs.

## Things that go wrong

| Problem | Cause and fix |
|---|---|
| Whisper finds ums only in the first 30 seconds | Whisper leaves most fillers out. The `G` cuts find the rest from the audio. For a thorough cleanup, suggest Descript's "Remove filler words". |
| `No such filter: 'subtitles'` | Homebrew's ffmpeg has no libass. `burn` uses the static-ffmpeg build, which has it. Do not use Homebrew's ffmpeg for burning. |
| `verify` rejects a cut that sounds fine | Whisper hears the 3 seconds a little differently each time ("get" and "Git", "do arise" and "to arise"), and `verify` rejects on any word change. Read `heard_before` and `heard_after` in `candidates.json`. When the only change is a spelling like that, set the cut's `status` to `"verified"` and make the audition again. |
| Each step re-encodes at 120 fps and the file grows | Screen recorders write variable frame rate video. The script keeps the source frame times (`-fps_mode passthrough`); keep that flag in any ffmpeg command you add. |
| A cut makes the pointer jump | Each cut also cuts the video. Expected; tell the person before rendering. |
| `npx skills add` for a video skill hangs cloning a large repo | Download just the skill's files with `gh api repos/<owner>/<repo>/contents/<path> -H "Accept: application/vnd.github.raw"`. |
