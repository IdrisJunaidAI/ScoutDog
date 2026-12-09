# Hardware configuration

| Component | Current integration and constraints |
| --- | --- |
| SunFounder PiDog chassis | Quadruped with vendor action definitions and saved servo calibration |
| Raspberry Pi 5 | Debian Trixie; Python 3.13.5 in the verified deployment |
| Robot HAT+ 5 | Board marking in historical photograph; installed Robot HAT library 2.5.8 |
| Arducam OwlSight OV64A40 | CSI at CAM/DISP1, OV64A40 boot overlay, Picamera2 0.3.39 |
| HUSKYLENS | I2C `0x32`; seven acknowledged modes; onboard detections, separate from OwlSight video |
| Ultrasonic | Forward sensor on D1/D0; missed echoes are shown as unavailable |
| IMU | Existing platform component; current dashboard does not use it for balance feedback |
| Battery | Voltage telemetry and five voltage-scale bars, not calibrated charge percentage |
| Cooling | Team installed passive heat sinks; no controlled cooling improvement was measured |

The camera stream is configured for 1280 × 720 at 15 fps with autofocus and a 180-degree mounting correction. Snapshots use that stream, not full 64-megapixel captures. The `enable_owlsight.py` helper edits the boot overlay with a backup and requires administrator access plus reboot; it is not needed for a computer preview.

The team added HUSKYLENS and modified the head for the upgraded camera. Historical photographs documented both external I2C connectors occupied and the former GY906/MLX90614 removed. Preserve the working wiring and saved calibration; do not infer new electrical specifications from those photographs.

The adapter initializes only legs and tail and avoids the full `Pidog()` constructor. Later explicit head controls use saved calibration and the detected HAT address already used by the leg servo. Center and a five-degree upward movement were physically completed and operator-confirmed. Head controls remain bounded; the loaded head previously sagged and has no physical position feedback. Keep cabling clear of joints and inspect mounting stability.

The forward sensor does not cover sides, rear obstacles or floor edges. The supervised walking profile permits missing echoes, while retained valid range below 35 cm and terminal sensor faults stop movement. This must not be represented as complete obstacle avoidance.

Inspect connectors, insulation and strain relief with power disconnected. Use a clear level floor, unplug the charger and stay beside the dog during operation; the dashboard cannot detect the cable. Do not scan I2C, alter connections or run a second robot-control process during motion. Stop cancels future software writes without removing servo torque; use the physical power switch when required.

Historical displayed temperatures and distances are preserved in the [evidence register](../docs/EVIDENCE.md). The current [runtime instructions](../src/scoutdog_dashboard/RUNNING.txt) and [technical report](../docs/ScoutDog_Technical_Report.pdf) describe the tested configuration.

## Source attribution

Vendor references: SunFounder (*PiDog* and *SunFounder PiDog Kit 1.0 Documentation*); Arducam; Raspberry Pi (*Picamera2*); and DFRobot. Current deployed settings and operator observations are documented by Team 3.

Full MLA 9 entries: [Works Cited](../docs/REFERENCES.md).
