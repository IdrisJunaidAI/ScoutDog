# Hardware configuration

| Component | Evidence and constraints |
| --- | --- |
| SunFounder PiDog chassis | Actual photographs show quadruped chassis and metal gear servos |
| Raspberry Pi 5 | Project description; dashboard reports processor temperature |
| Robot HAT+ 5 | Board marking visible in photograph |
| OwlSight RGB camera | Dashboard names camera; exact part specification pending |
| HuskyLens | Mounted above ultrasonic module; powered rear display and UI reports I2C connected |
| Ultrasonic | Forward transducers and displayed distance |
| IMU | Existing platform component; current data path not demonstrated |
| Battery | Voltage displayed, not calibrated charge percentage |

Both external I2C connectors are occupied. Do not modify wiring for V1.0. Former GY906/MLX90614 removed. Head motion is disabled because HuskyLens adds payload. Keep cabling clear of joints and inspect cooling and mounting. No pin order or supply claim without checking exact specifications.

With power disconnected, inspect connector seating, insulation and strain relief. Check stability on a level surface. Use `vcgencmd measure_temp` and `vcgencmd get_throttled` to assess thermal behavior under load. Do not scan I2C or alter connections during robot control.