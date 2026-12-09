# Recorded verification results

December 8, 2026. These results describe the configured Raspberry Pi prototype and the copied application in `src/scoutdog_dashboard`. Automated tests use mock hardware; no repository command should be interpreted as a new physical test.

| Check | Evidence and result | Limit |
| --- | --- | --- |
| Software regression | 195 mocked tests passed locally and on the Pi; the copied submission source also passed 195 tests. JavaScript syntax passed. | Does not establish physical stability or full navigation. |
| Stand and tail | The operator confirmed one tail wag and an even standing posture. | Limited observed actions, not a durability test. |
| Head | Center and a five-degree upward command completed; the operator confirmed correct movement. | Commanded angles are not position feedback or sag correction. |
| Continuous gait | Removing the intermediate Stand reset yielded three completed Brisk cycles plus part of a fourth in a 12-second check. The operator reported marked improvement. | Travel speed and step distance were not measured. |
| Person category | The operator confirmed `person · ID 1` on the dashboard when HUSKYLENS detected the person. | Category recognition, not individual identity or accuracy measurement. |
| Stationary AI watch | At 16:05:45-16:05:49 Central, the planner chose Object recognition, the sensor acknowledged the mode, and a real person detection stopped the session. | No leg cycles in this watch test. |
| AI walking | The 16:15:20-16:17:14 run logged four Normal-speed cycles and disarmed near its time budget. | Later Brisk three-cycle AI batches have not received a separate physical trial. |
| Revised following | The 16:38:27-16:40:52 run logged 20 completed forward cycles and four completed right curves. Of 29 movement dispatches, five were interrupted; no left curve completed. | Command completion is not a measured tracking-success rate. The finished video file has been identified; content review is pending. |
| Follow interactions | Logs show person detection/reacquisition, search through missing detections, and Stand recovery for near or multiple detections. Operator Stop ended the run at 16:40:52; final state was inactive and disarmed. | Stop latency, room navigation, and same-person identity were not measured. |
| Camera analysis | A Qwen snapshot description returned after about 125 seconds. Combined camera-informed watch timed out without decisions or motion. | Advisory experimental analysis; OwlSight images do not steer following. |

Raw session records are retained privately. Public documentation reports only the bounded results needed to assess this version. The original proposed cases in [verification.csv](../tests/verification.csv) retain unexecuted criteria such as ten-minute endurance and three-distance range calibration. A check of repository links is not a hardware test.

Reproduce the mocked checks from the repository root:

```bash
cd src/scoutdog_dashboard
python3 -m unittest discover -s tests -v
node --check static/app.js
```

Pillow is required for the camera-image tests. See [RUNNING.txt](../src/scoutdog_dashboard/RUNNING.txt) for the configured system dependencies and hardware launch instructions.

## Source attribution

Team 3’s internal December 8 session observations and command logs are the source of reported results. The public [test ledger](../tests/verification.csv) distinguishes completed observations from unexecuted criteria. No new hardware test is claimed by this documentation update.

Full MLA 9 entries: [Works Cited](REFERENCES.md).
