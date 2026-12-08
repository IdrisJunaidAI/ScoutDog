# ScoutDog | Mission Control

**AI powered quadruped patrol and real time visual monitoring**

Houston Community College • ITAI 2374 Robotics Systems and Applications • Fall 2026 • Academic capstone V1.0

![Scope](https://img.shields.io/badge/scope-web%20control-2563eb) ![Status](https://img.shields.io/badge/status-integration%20evidence-amber) ![Platform](https://img.shields.io/badge/platform-Raspberry%20Pi%205-64748b)

> **Release status:** Hardware and dashboard evidence exists in the prepared capstone package; original photographs are pending upload to this repository. The original ScoutDog application source, integrated patrol recording and executed verification results have not yet been imported. This repository is a capstone documentation baseline, not a deployable application release.

Actual prototype photographs are listed in the [evidence register](docs/EVIDENCE.md), pending upload.

## Project overview

ScoutDog extends the SunFounder PiDog platform with an OwlSight RGB camera and a HuskyLens AI vision sensor. ScoutDog Mission Control brings environmental video, recognition information, distance telemetry and operator movement controls into a web interface. The goal is supervised visual patrol in a controlled indoor environment, with autonomous patrol capability assessed separately if demonstrated.

## Navigation

| Document | Purpose |
| --- | --- |
| [Final examination](docs/FINAL_EXAM_PROJECT.md) | Submission checklist and rubric mapping |
| [Project scope](docs/SCOPE.md) | Approved V1.0 boundaries and change control |
| [Architecture](docs/ARCHITECTURE.md) | Hardware, perception, control and data flow |
| [Hardware](hardware/CONFIGURATION.md) | Actual components and integration constraints |
| [Dashboard](docs/DASHBOARD.md) | Observed controls and telemetry |
| [Evidence register](docs/EVIDENCE.md) | Photographs, readings and evidence limitations |
| [Verification plan](docs/VALIDATION_PLAN.md) | Acceptance criteria and execution instructions |
| [Test execution log](tests/verification.csv) | Blank results for actual tests |
| [Ethical reflection](docs/ETHICS.md) | Privacy, safety and responsible operation |
| [Team attribution](docs/TEAM_COLLABORATION.md) | Project provenance and credits |
| [Demonstration storyboard](docs/DEMO.md) | Actual system recording plan |
| [Source handoff](src/README.md) | Import the actual Mission Control source |
| [Release checklist](docs/RELEASE_CHECKLIST.md) | Final quality gates |

## Physical implementation

The physical prototype photographs document the vision stack and Robot HAT+ 5.

The RGB camera provides environmental imagery. HuskyLens performs onboard recognition and reports structured results through I2C. The ultrasonic sensor reports forward distance. The Raspberry Pi 5 coordinates the web application and robot control through Robot HAT+ 5.

## Mission Control evidence

Cropped dashboard photographs are pending upload; displayed readings are transcribed below.

Observed interface labels include 1280 × 720, continuous autofocus, Save photo, distance, battery voltage, processor temperature, HuskyLens connected, recognition mode, movement commands and Stop & disable motion. The dashboard reports head movements are disabled because of added payload. Tag recognition was selected, with zero detections in the supplied images. An AI patrol section is visible but its execution has not been established.

| Observations | Initial | Later |
| --- | --- | --- |
| Processor temperature | 84.8°C | 65.0°C; 63.4°C |
| Battery voltage | 8.09 V | 8.30 V |
| Forward distance | 90 cm | 90 to 91 cm |
| HuskyLens | Connected (UI) | Connected (UI) |

These are isolated displayed observations, not a controlled performance experiment or independent sensor calibration.

## Current scope

Included: modified robot, dual vision, I2C integration, web dashboard, live visual monitoring and supervised patrol. Thermal camera, dedicated mobile app and physical remote are excluded. No new hardware expansion is required for the agreed submission.

## Running the application

The actual application source and runtime instructions must be supplied by the team. See [source handoff](src/README.md). No replacement mock application is represented as the working code. Do not run two robot control processes simultaneously.

## Safety

Use a clear, level indoor test area and a supervising operator. Forward ultrasonic distance does not establish side or rear clearance. Keep head movement disabled until payload and servo limits are validated. Use a local stop policy and confirm communication failure behavior before free movement. Software stop is not a safety rated emergency stop. Do not publish a control server directly to the Internet.

## Previous project and sources

This project succeeds the earlier [PiDog TempSense AI](https://github.com/IdrisJunaidAI/PiDog-TempSense-AI) concept. Its GY906/MLX90614 temperature work is historical, not part of ScoutDog V1.0. See [references](docs/REFERENCES.md) and [team credit](docs/TEAM_COLLABORATION.md).

## ScoutDog project team

**Houston Community College | ITAI 2374 | Team 3**

Armani Roblero Mejia, Esbeide Ibarra, Ibrahim Hasan, and Idris Junaid.

Repository maintainer: **Idris Junaid**. See [team attribution](docs/TEAM_COLLABORATION.md) for collaboration and contribution records.
