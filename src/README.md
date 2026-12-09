# ScoutDog application source

The working dashboard is in [scoutdog_dashboard](scoutdog_dashboard/). It is the PiDog application used for the December 8 hardware trials. The older temperature project remains a separate historical project.

## Run and test

```sh
cd src/scoutdog_dashboard
python3 server.py --mode preview --port 8788
```

Open `http://127.0.0.1:8788/`. Preview has no real camera or robot and labels its illustrative telemetry. On the configured Pi, use `python3 server.py --mode robot --port 8787` through an SSH tunnel. The server binds to loopback. Do not start a second process while the installed dashboard service owns the hardware.

Read [RUNNING.txt](scoutdog_dashboard/RUNNING.txt) for dependencies, camera setup, saved calibration, operating controls and limitations. The verified Pi environment used Python 3.13.5, PiDog 1.4.0, Robot HAT 2.5.8 and Picamera2 0.3.39. Hardware access also requires the Pi's libcamera bindings and smbus2. Pillow is needed for the image tests. Local AI uses Ollama with `llama3.2:3b` and optional `qwen3-vl:2b-instruct`; no cloud API key is required.

From `src/scoutdog_dashboard`, run:

```sh
python3 -m unittest discover -s tests -v
node --check static/app.js
```

The recorded software check passed all 195 mocked tests locally, in the copied source, and on the Pi. Node.js is only needed for the optional JavaScript syntax check. Mocked tests do not establish physical gait quality or navigation reliability.

## Source layout

| File | Responsibility |
| --- | --- |
| `server.py`, `static/` | Local HTTP API, browser controls, camera and status display |
| `control.py` | Ownership, epochs, leases, serialized actions, Stop and pause |
| `hardware.py`, `head.py` | Calibrated servo writes, continuous gait, head controls and camera |
| `sensors.py`, `husky_labels.json` | HUSKYLENS protocol, mode acknowledgement and configured labels |
| `patrol.py` | Validated local-LLM decisions and bounded patrol batches |
| `following.py` | Direct person-category following/search with observation guards |
| `vision.py` | Optional stationary snapshot analysis and structured validation |
| `enable_owlsight.py` | Explicit boot-overlay setup helper; requires reboot |
| `tests/` | Hardware-free supervisor, protocol, camera and motion tests |

No private keys, credentials, personal camera images or raw hardware logs are required to run this source. A demonstration video has not yet been added. See the [technical report](../docs/ScoutDog_Technical_Report.pdf) for measured and observed scope, and [team attribution](../docs/TEAM_COLLABORATION.md) for project provenance.

## Source attribution

Software foundation: SunFounder (*PiDog*); Raspberry Pi (*Picamera2*); HuskyLens; and Ollama. The source is the current team implementation, not an independent hardware certification.

Full MLA 9 entries: [Works Cited](../docs/REFERENCES.md).
