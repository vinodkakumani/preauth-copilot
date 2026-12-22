# Demo video assets

| File | What it is |
|---|---|
| `record.mjs` | The recorder: real unpacked extension in headless Chromium, staged at 1920×1080, CDP screencast → ffmpeg, captions, timing, voiceover mux. |
| `stage.html` | Title, problem, architecture and end cards. |
| `narrate.py` | Kokoro-82M voiceover → one WAV per line + `durations.json`. |

The output is `docs/demo/preauth-pilot-demo.mp4` and
`docs/demo/preauth-pilot-demo-thumbnail.png`. The recorder replays the five
recorded runs in `logs/runs/` through a tiny local endpoint, so the Chrome side
panel behaves exactly as in a live run and no model calls are needed.

## One-time setup

```sh
cd preauth-copilot
npm install
node node_modules/playwright-core/cli.js install chromium
.venv/bin/pip install imageio-ffmpeg kokoro-onnx soundfile

# Kokoro model files (not in the repo): ~337 MB
curl -L -o /tmp/kokoro-v1.0.onnx https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.onnx
curl -L -o /tmp/voices-v1.0.bin https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin
```

`record.mjs` finds `ffmpeg` from `PATH`, or falls back to the `imageio-ffmpeg`
binary in `.venv`.

## Re-record

```sh
node scripts/demo-video/record.mjs --lines /tmp/preauth-lines.json
.venv/bin/python scripts/demo-video/narrate.py /tmp/preauth-lines.json /tmp/preauth-voice \
    --model /tmp/kokoro-v1.0.onnx --voices /tmp/voices-v1.0.bin
node scripts/demo-video/record.mjs --voice /tmp/preauth-voice
```

Leaving off `--voice` makes a silent review render.
