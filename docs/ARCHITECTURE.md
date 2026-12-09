# System architecture

```mermaid
flowchart TD
    RGB[OwlSight CSI camera] --> CAM[Picamera2 stream and snapshots]
    CAM --> WEB[Local browser dashboard]
    CAM --> SNAP[Optional stationary Qwen description]
    HUSKY[HUSKYLENS onboard recognition] -->|I2C results| SENSOR[Freshness and mode acknowledgement]
    SENSOR --> WEB
    SENSOR --> FOLLOW[Direct following loop]
    SENSOR --> PATROL[Bounded local LLM patrol]
    SNAP -->|Advisory only| PATROL
    US[Forward ultrasonic sensor] --> CONTROL[Command supervisor]
    WEB -->|Manual commands and leases| CONTROL
    FOLLOW --> CONTROL
    PATROL --> CONTROL
    CONTROL --> DRIVER[Calibrated interruptible hardware adapter]
    DRIVER --> HAT[Robot HAT servos: legs, tail and explicit head controls]
```

The [application source](../src/scoutdog_dashboard/) runs on Raspberry Pi 5. `server.py` serves the browser and API on loopback, accessed through an SSH tunnel. `control.py` serializes commands under one owner and session epoch. Automatic sessions exclude manual motion and manual recognition-mode changes.

## Perception

`hardware.py` uses Picamera2 for the OwlSight OV64A40 stream and snapshots. The configured stream is 1280 × 720 at 15 fps with autofocus and a 180-degree orientation correction; delivered frame rate was not independently measured.

`sensors.py` reads HUSKYLENS at I2C address `0x32`, checking checksums, mode acknowledgements, sample generation and age. It exposes one of seven recognition modes at a time. HUSKYLENS supplies structured detections, not a second video stream. Its coordinates are separate from OwlSight and are not projected onto that image. Object recognition ID 1 was operator-confirmed as the person category, not an individual's identity.

## Decisions and motion

`patrol.py` uses local `llama3.2:3b` to select validated actions and modes. Walking is capped at 120 seconds, 12 forward cycles and 48 decisions, with up to three cycles per forward choice and guards rechecked between cycles. It does not turn or reverse. Stationary watch performs no servo movement. Optional camera descriptions are advisory; the combined Camera-informed watch timed out in its recorded trial.

`following.py` uses fresh HUSKYLENS coordinates directly. After initial acquisition it follows or searches through forward and curved-turn cycles without an LLM call per movement. It has no session-time or cycle-count cap. Near or multiple detections pause it; stale/disconnected sensor data stops it. This is supervised behavior without mapping or identity tracking.

The controller enforces ownership, a 1.2-second browser lease and a ten-second action timeout. Hold-to-walk additionally requires renewal within 0.6 seconds. Default walking requests require fresh ultrasonic range; the explicit supervised profile permits missing echoes while retaining known-close and terminal-fault stops. Forward range cannot establish clearance behind, beside or below the robot.

The adapter uses vendor action frames and saved calibration without constructing the full `Pidog()` object. Continuous cycles join gait frames directly; standalone actions and completed patrol batches return to Stand. Stop cancels future writes without removing torque. Following pauses retain the session and restore Stand after an interrupted worker becomes idle. Head control is explicit and bounded; commanded positions are not feedback measurements.

All 195 mocked tests passed. Physical evidence and its limits are summarized in the [technical report](ScoutDog_Technical_Report.pdf); the finished demonstration is located in the academic Drive archive, pending playback and duration review.

## Source attribution

Camera integration uses the documented OwlSight and Picamera2 foundations (Arducam; Raspberry Pi, *Picamera2*). HUSKYLENS recognition uses the vendor protocol (DFRobot; HuskyLens). Structured model outputs build on Ollama (“Structured Outputs”), and the adapter reuses vendor gait definitions (SunFounder, *PiDog*). Actual implementation is documented in Team 3’s source.

Full MLA 9 entries: [Works Cited](REFERENCES.md).
