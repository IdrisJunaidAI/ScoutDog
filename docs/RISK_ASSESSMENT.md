# Operational risk assessment

This qualitative educational assessment is not a safety certification. Controls below distinguish implemented safeguards and recommended operator practices; residual risks are not measured probabilities.

| Hazard | Existing control or practice | Residual risk / further work |
| --- | --- | --- |
| Collision or edge fall | Forward range guard; supervised clear level floor | Side/rear/edge blind zones; missing echoes allowed in supervised profile |
| Loss of target | Freshness guard; search behavior; near/multiple detection pause | Search may continue without target; no time cap; operator oversight essential |
| Unintended motion | Ownership, epochs, lease expiry, Stop and physical switch | Software Stop retains torque; stop latency unmeasured |
| Loaded head or cable interference | Bounded head commands; inspect mounting with power off | Sag and position error not measured |
| Elevated temperature | Passive heat sinks and telemetry | Controlled cooling effectiveness and endurance untested |
| Recognition error or privacy | Category ID only; consenting participants; limited retention | No identity or threat inference; recognition accuracy not measured |
| Unauthorized control or evidence modification | Loopback and SSH; academic evidence sharing | Restrict public edit access; no Internet exposure |
| Slow or invalid AI inference | Bounded planner and validation; separate direct following | Camera-informed watch timed out; local model latency varies |

Source: Team 3, “System Architecture,” “Ethical Reflection,” and “Recorded Verification Results.” Vendor background: SunFounder, *PiDog*; DFRobot. See [Works Cited](REFERENCES.md).
