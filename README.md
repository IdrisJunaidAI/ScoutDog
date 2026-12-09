# ScoutDog | Mission Control

**Supervised quadruped control, visual monitoring and local AI**

Houston Community College • ITAI 2374 Robotics Systems and Applications • Fall 2026 • Academic capstone V1.0

![Scope](https://img.shields.io/badge/scope-web%20control-2563eb) ![Status](https://img.shields.io/badge/status-integration%20evidence-amber) ![Platform](https://img.shields.io/badge/platform-Raspberry%20Pi%205-64748b)

> **Implementation status:** The working ScoutDog dashboard source, runtime instructions and 195 mocked tests are included. Hardware trials exercised manual motion, head controls, stationary AI watch and direct person following. The finished demonstration file has been identified in the academic Google Drive archive; duration and full playback remain pending verification. These observations do not establish reliable autonomous navigation or individual person identification.

The [evidence register](docs/EVIDENCE.md) distinguishes historical observations from the final implementation. An academic photographic appendix has been prepared separately (17 photographs and three video stills).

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
| [Test execution log](tests/verification.csv) | Recorded acceptance status, with unrun cases retained |
| [Ethical reflection](docs/ETHICS.md) | Privacy, safety and responsible operation |
| [Team attribution](docs/TEAM_COLLABORATION.md) | Project provenance and credits |
| [Demonstration storyboard](docs/DEMO.md) | Actual system recording plan |
| [Application source](src/README.md) | Run the actual dashboard and its tests |
| [Technical report](docs/ScoutDog_Technical_Report.pdf) | Implementation, contributions and observed results |
| [Project summary](docs/ScoutDog_Project_Summary.pdf) | Short project report |
| [Presentation](docs/ScoutDog_Presentation.pptx) / [PDF](docs/ScoutDog_Presentation.pdf) | Twelve-slide team presentation |
| [Verified results](docs/VERIFIED_RESULTS.md) | Mocked tests and bounded physical observations |
| [Release checklist](docs/RELEASE_CHECKLIST.md) | Final quality gates |
| [Works Cited (MLA 9)](docs/REFERENCES.md) | Consolidated academic references |
| [Requirements traceability](docs/TRACEABILITY.md) | Requirements and evidence |
| [Risk assessment](docs/RISK_ASSESSMENT.md) | Operational risk and limitations |

## Physical implementation

The physical prototype photographs document the vision stack and Robot HAT+ 5.

The RGB camera provides environmental imagery (Arducam; Raspberry Pi, *Picamera2*). HuskyLens performs onboard recognition and reports structured results through I2C (DFRobot; HuskyLens). The ultrasonic sensor reports forward distance. The Raspberry Pi 5 coordinates the web application and robot control through Robot HAT+ 5.

## Mission Control evidence

The following readings and interface labels are historical observations from the earlier dashboard photographs.

Observed interface labels included 1280 × 720, continuous autofocus, Save photo, distance, battery voltage, processor temperature, HuskyLens connected, recognition mode, movement commands and Stop & disable motion. At that earlier stage, head movements were disabled because of added payload. Tag recognition was selected, with zero detections in those images. The AI panel alone did not demonstrate execution.

| Observations | Initial | Later |
| --- | --- | --- |
| Processor temperature | 84.8°C | 65.0°C; 63.4°C |
| Battery voltage | 8.09 V | 8.30 V |
| Forward distance | 90 cm | 90 to 91 cm |
| HuskyLens | Connected (UI) | Connected (UI) |

These are isolated displayed observations, not a controlled performance experiment or independent sensor calibration.

The December 8 implementation now includes bounded head adjustments, continuous walking without intermediate Stand resets, seven acknowledged HuskyLens modes, bounded local-LLM patrol and a separate direct person-following loop. The operator confirmed head movement and improved walking after the gait correction. The final following run logged 20 completed forward cycles, four completed right curves and 29 movement dispatches including interrupted actions, before operator Stop at 16:40:52. These are command-log counts, not measured travel distances or proof of successful identity tracking. All 195 mocked tests passed locally and on the Pi. See the [technical report](docs/ScoutDog_Technical_Report.pdf) for limitations.

## Current scope

Included: modified robot, dual vision, I2C integration, web dashboard, live visual monitoring, supervised walking, bounded AI patrol and direct person following/search. Thermal camera, mapped navigation, dedicated mobile app and physical remote are excluded. Camera snapshot descriptions work as advisory output; the combined Camera-informed watch timed out in its recorded trial.

## Running the application

The application is in [src/scoutdog_dashboard](src/scoutdog_dashboard/), with [runtime instructions](src/scoutdog_dashboard/RUNNING.txt). For a computer preview:

```sh
cd src/scoutdog_dashboard
python3 server.py --mode preview --port 8788
```

Open `http://127.0.0.1:8788/`. Preview uses illustrative telemetry and does not control hardware. The configured Pi uses `--mode robot --port 8787`, reached through an SSH tunnel. Do not run two robot control processes simultaneously.

## Safety

Use a clear, level indoor test area, unplug the charger and stay beside the robot. Manual walking and following allow missing ultrasonic echoes; known readings below 35 cm and sensor faults still stop motion. Forward sensing does not establish side, rear or edge clearance. Head controls use an initial Center command and bounded five-degree changes; displayed angles are commands, not physical feedback. Release Hold, press Space or Stop, or leave the page to disable motion. Lease expiry and driver faults also stop commands. Software stop does not remove servo torque; the physical power switch remains the hardware stop. Do not publish the control server directly to the Internet.

## Previous project and sources

This project succeeds the earlier [PiDog TempSense AI](https://github.com/IdrisJunaidAI/PiDog-TempSense-AI) concept. Its GY906/MLX90614 temperature work is historical, not part of ScoutDog V1.0. See [references](docs/REFERENCES.md) and [team credit](docs/TEAM_COLLABORATION.md).

## ScoutDog project team

**Houston Community College | ITAI 2374 | Team 3**

Armani Roblero Mejia, Esbeide Ibarra, Ibrahim Hasan, and Idris Junaid.

Repository maintainer: **Idris Junaid**. See [team attribution](docs/TEAM_COLLABORATION.md) for collaboration and contribution records.

## Technical experience

The ScoutDog capstone builds on practical robotics coursework and my broader professional experience in scientific research, quality assurance and technology development.

### Software and artificial intelligence

| Area | Experience |
| --- | --- |
| Python programming | Robotics scripting, sensor data processing and application integration |
| Linux and SSH | Raspberry Pi configuration, remote access and troubleshooting |
| Computer vision and edge AI | RGB camera integration, HuskyLens recognition and environmental perception |
| Large language models and Ollama | Exploration of local AI models and intelligent interaction in earlier coursework |
| Web applications | Mission Control interface, visual monitoring, telemetry and operator controls |
| Human robot interaction (HRI) | Supervised teleoperation, intuitive controls and responsible robotic interaction |
| Software troubleshooting | Integration debugging, fault investigation and verification planning |

### Hardware and embedded systems

* Raspberry Pi 5 and SunFounder Robot HAT+ 5
* Quadruped assembly, servo calibration and motion control
* I2C communication, ultrasonic sensing and AI vision integration
* Hardware troubleshooting, power and processor temperature monitoring
* Mechanical payload considerations and hardware/software integration

### Professional and engineering skills

* Team collaboration, technical research and independent learning
* Critical thinking, structured problem solving and root cause investigation
* Quality assurance, risk assessment, verification and validation planning
* Technical documentation, evidence management and responsible engineering

These areas describe coursework, professional experience and practical exposure; they do not imply that every proposed ScoutDog feature has passed physical verification.

## Research interests

* Humanoid and quadruped robotics
* AI integration with embedded systems and autonomous robotics
* Human robot interaction and multimodal perception
* Machine learning, computer vision and edge intelligence
* Healthcare, pharmaceutical and biotechnology robotics
* AI quality engineering, system reliability and responsible automation

## Future goals

My academic journey in artificial intelligence at Houston Community College builds on an established background in chemistry, biopharmaceutical manufacturing and quality assurance. ScoutDog represents a practical opportunity to connect that scientific and regulated industry experience with intelligent robotic systems.

I intend to deepen my expertise in robotics, machine learning, embedded computing and human robot interaction through personal projects, collaborative research and practical learning opportunities. My longer term objective is to develop reliable AI and robotics solutions that address meaningful challenges in healthcare, pharmaceutical operations and industrial automation.

I am particularly interested in applying quality engineering, risk management and verification principles to intelligent systems so that innovation is accompanied by measurable performance, safety and accountability.

This portfolio will continue to evolve as I develop new capabilities, document experimental findings and collaborate with students, researchers and industry professionals.

## Connect with me

I welcome professional collaboration, technical discussions and research opportunities in artificial intelligence, robotics, healthcare technology and quality engineering.

**Idris Junaid** | Repository maintainer | Houston Community College | ITAI 2374

[![LinkedIn](https://img.shields.io/badge/LinkedIn-Connect%20with%20Idris%20Junaid-0A66C2?logo=linkedin&logoColor=white)](https://www.linkedin.com/in/idris-junaid-045b1b1bb/) [![School email](https://img.shields.io/badge/Email-HCC-334155?logo=gmail&logoColor=white)](mailto:idris.junaid@hccs.edu)

## License and attribution

The ScoutDog repository does not yet have a confirmed project license. The historical TempSense MIT license does not automatically establish licensing for ScoutDog. Third party components retain their respective licenses. See [team attribution](docs/TEAM_COLLABORATION.md) for collaboration and provenance.

## Source attribution

The project extends vendor software and documented hardware (SunFounder, *PiDog*; Arducam; DFRobot; Raspberry Pi, *Picamera2*; Ollama). Implementation claims and reported physical observations are supported by Team 3’s “System Architecture” and “Recorded Verification Results.”

Full MLA 9 entries: [Works Cited](docs/REFERENCES.md).
