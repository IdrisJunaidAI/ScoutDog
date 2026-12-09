# Requirements traceability and evidence

| ID | Requirement | Implementation evidence | Verification boundary |
| --- | --- | --- | --- |
| R01 | Browser visual monitoring | hardware.py, server.py, static/app.js | Observed camera images; configured 15 fps not independently measured |
| R02 | AI sensor recognition | sensors.py | Person category ID 1 confirmed; no recognition accuracy study |
| R03 | Manual locomotion and head controls | control.py, hardware.py, head.py | Operator confirmed actions and improved continuous gait; no endurance or angle metrology |
| R04 | Bounded AI patrol | patrol.py | Four completed Normal cycles; later Brisk batches not separately tested |
| R05 | Direct following | following.py | 20 completed forward cycles, four right curves, five interrupted dispatches; no left curve completed |
| R06 | Safe command termination | control.py, server.py | Operator Stop ended following run; physical stopping latency unmeasured |
| R07 | Operational telemetry | hardware.py, sensors.py | Displayed temperature, range and voltage; no calibration or controlled endurance |
| R08 | Reproducible software | tests, RUNNING.txt | 195 mocked tests reported passed; no independent rerun in this update |

Source: Team 3, “System Architecture” and “Recorded Verification Results.” See [Works Cited](REFERENCES.md), [test ledger](../tests/verification.csv), and [source](../src/README.md).
