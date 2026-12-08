# System architecture

```mermaid
flowchart TD
    RGB[OwlSight RGB camera] --> PI[Raspberry Pi 5]
    AI[HuskyLens onboard recognition] -->|I2C results| PI
    US[Forward ultrasonic sensor] --> PI
    PI -->|Video and telemetry| WEB[ScoutDog Mission Control]
    WEB -->|Operator commands| PI
    PI --> HAT[Robot HAT+ 5]
    HAT --> SERVO[Leg and tail servos]
```

This is the intended integration, not an audited software architecture. The cameras have different viewpoints. Recognition coordinates must not be overlaid onto RGB images without calibrated mapping. HuskyLens reports recognition metadata, not an established second video stream. The interface selects one recognition mode at a time.

Manual visual patrol is teleoperation. Autonomous patrol requires independent perception, decision and movement. The AI patrol section is visible, but its algorithm has not been reviewed. Proposed safety requirements: reject stale or invalid distance readings, bound commands, stop on communication loss, require explicit restart after stop. Confirm actual driver, backend, transport and SDK from source.