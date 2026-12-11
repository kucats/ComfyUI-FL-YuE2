# Replay a piano roll edit

Run the editor checks from the repository root with Python 3.12 and aiohttp.
The regression workflow runs the score tests on synthetic data with no model,
media, API keys or ComfyUI installation.

To test a real arrangement, use a local recording you may process and an
installed SheetSage2 checkout. Keep the inputs and outputs outside Git.
For an existing transcription, skip the first command.

```sh
python "$SHEETSAGE2/infer.py" "$AUDIO" --output "$WORK/score" --melody-only
python tools/replay_score.py "$WORK/score/score.abc" \
    --structure "$WORK/score/structure.lab" \
    --youtube-url "$SOURCE_URL" --verify-video
```

The URL is a reference to the recording. The optional online check uses
yt-dlp to compare the video ID and duration against the local structure,
with a two-second tolerance at the end. It cannot prove the recording is the
same. Pin the hash of the input audio separately. The command prints hashes
of the input ABC and structure so you can compare runs. Omit both URL flags
for offline use. Omit the structure flag for a hand-edited score.

The structure check merges adjacent equal labels before comparing their
order with ABC section names. It checks time ordering, not the accuracy of
the transcribed beats. An unedited save must preserve the normalized ABC.
Changing tempo must change only the tempo header. On a fixed grid the tool
also edits one note in each nonempty voice, checks every note, chord and
section and saves the result again. For key or meter changes it checks
that the builder refuses edits the grid cannot express.

A line can cover several bars. The builder regenerates a touched line in
full. Edits to keys, structure or a finer rhythmic grid can still require
a full rebuild. Use undo to recover the exact spelling of an edited line.
