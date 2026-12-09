# ScoutDog Mission Control

The dashboard combines the live OwlSight stream, snapshots, HUSKYLENS detections, forward range, battery voltage and Pi temperature with supervised motion controls. Five battery bars represent a voltage scale across 6.0–8.4 V, not calibrated charge percentage. Missing range stays visibly unavailable rather than becoming a fabricated current reading.

## Operator controls

Motion clicks initialize and arm the legs and tail as needed. Walking prepares Stand first. Forward, reverse and curved-turn buttons request one action; Hold to walk repeats forward cycles until release. Slow, Normal and Brisk presets model about 8.0, 4.0 and 3.3 seconds per standalone forward cycle, including Stand entry and exit. Continuous cycles omit the intermediate Stand reset. These are timing estimates, not travel speeds.

Head controls provide Center and bounded five-degree adjustments. The initial physical position is unknown; displayed angles are commanded values. The Start following flow prepares Stand and centers head yaw automatically. Legs/tail initialization alone does not command the loaded head.

Release Hold, press Space or Stop motion, or leave the page to disable motion. Expired leases, sensor faults and motor faults also stop commands. The physical power switch is the hardware stop; software cancellation does not remove servo torque.

## Recognition and automatic sessions

All seven HUSKYLENS modes can be selected with acknowledgement feedback. Object ID 1 was confirmed as the person category on this configuration. Labels are mode-specific; zero detections in an earlier photograph are not a measured recognition failure rate. HUSKYLENS image coordinates and the OwlSight image have different viewpoints.

AI watch remains stationary. AI walking uses bounded local-LLM decisions and up to three forward cycles per choice, within 120 seconds and 12 cycles. Person following is a separate direct sensor loop: it follows one person category, pauses for near/multiple detections, and searches continuously after target loss in fresh frames. It has no session/cycle cap and may keep walking without a person visible. Keep the area clear, the charger unplugged and the operator beside the robot.

Manual walking and following allow missing ultrasonic echoes. Retained distance below 35 cm or a terminal sensor fault blocks motion. This is not full obstacle avoidance. OwlSight snapshots can receive advisory local Qwen descriptions, but the combined Camera-informed watch timed out in its recorded trial.

## Evidence

The [historical photo readings](EVIDENCE.md) remain a record of the earlier interface, including its head-disabled notice. The current source enables the tested head controls. On December 8, the operator confirmed head movement and improved walking after the continuous-gait correction. The final following trial logged 20 completed forward cycles, four completed right curves and 29 dispatches including interrupted movements, followed by operator Stop. These are command-log observations, not measured travel or proof of reliable person tracking.

All 195 mocked tests passed locally and on the Pi. The finished demonstration file is located in the academic Drive archive, pending playback and duration review. See the [technical report](ScoutDog_Technical_Report.pdf) and [runtime instructions](../src/scoutdog_dashboard/RUNNING.txt).

## Source attribution

The vendor camera and recognition foundations are described by Arducam, Raspberry Pi (*Picamera2*), and DFRobot. The project-specific settings, commands and results are recorded in Team 3’s “System Architecture” and “Recorded Verification Results.”

Full MLA 9 entries: [Works Cited](REFERENCES.md).
