# Scope baseline | V1.0

This scope describes the December 8 ScoutDog implementation and its reported trials.

| Included | Excluded or not established |
| --- | --- |
| Existing modified PiDog, Raspberry Pi 5 and Robot HAT | Additional hardware expansion |
| OwlSight RGB stream/snapshots and HUSKYLENS recognition | Thermal camera, GY906 and human temperature screening |
| I2C, forward ultrasonic range and voltage telemetry | Calibrated battery percentage or all-direction obstacle coverage |
| Browser motion, bounded head controls and continuous walking | Dedicated mobile app or physical remote controller |
| Bounded local-LLM patrol and stationary watch | Full SLAM, ROS 2 navigation, maps or route following |
| Direct supervised person-category following/search | Identification of an individual or reliable unattended pursuit |
| Advisory stationary Qwen snapshot descriptions | Working combined Camera-informed watch; its trial timed out |

The operator confirmed Stand, tail/head movement and improved walking after intermediate Stand resets were removed. The final following trial logged 20 completed forward cycles and four completed right curves across 29 dispatches including interruptions. All 195 mocked tests passed. Neither command logs nor mocks establish reliable navigation, measured travel speed or complete recognition performance.

A finished demonstration recording is identified in the academic archive; its duration and content remain to be checked. Publication of source and the report does not complete the assignment's individual live explanation and Q&A requirement.

The original [TempSense project](https://github.com/IdrisJunaidAI/PiDog-TempSense-AI) remains historical and separate. Pi temperature is processor telemetry, not human temperature. Team-added heat sinks provide passive cooling; no measured cooling improvement is claimed. See the [technical report](ScoutDog_Technical_Report.pdf) for the evidence boundary.

## Source attribution

Project scope and observed outcomes are based on Team 3’s “System Architecture” and “Recorded Verification Results.” The preceding temperature project is historical (Junaid).

Full MLA 9 entries: [Works Cited](REFERENCES.md).
