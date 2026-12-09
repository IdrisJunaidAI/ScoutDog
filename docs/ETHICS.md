# Ethical reflection

ScoutDog demonstrates how robotic perception and browser controls can support supervised observation. A camera-equipped robot can record people and their surroundings even when the operator only intends to test movement. Demonstrations should use consenting participants, avoid unrelated bystanders, and keep saved images only as long as needed. The control server binds to loopback and is reached through an SSH tunnel; it should not be exposed directly to the Internet. Human temperature measurement and medical screening are outside this implementation (Team 3, “System Architecture”).

Recognition needs careful interpretation. HUSKYLENS object ID 1 is a person category confirmed for this configuration. It is not the identity of a particular individual, proof of a threat, or evidence that someone is authorized or unauthorized. Multiple detections pause following instead of selecting an individual. The system must not be presented as a basis for security accusations or consequential decisions about people.

Physical supervision remains necessary. The robot can continue searching after losing a person, and the walking profile permits missing ultrasonic echoes. That makes operation more continuous, but it also means absence of a distance reading cannot be treated as proof of an empty path. Forward sensing cannot establish side or rear clearance or detect every edge. Software Stop cancels future commands while maintaining servo torque; it is not a certified emergency-stop system. A clear floor, reachable physical power switch, stable sensor mount, and nearby operator are part of the demonstration conditions.

Honest reporting is an engineering responsibility. The 195 mocked tests check software behavior; they do not measure walking stability or certify navigation. Command logs show completed commands, while an operator's observations and video provide different evidence about physical behavior. The report preserves failed experiments, including the slow snapshot analysis and the camera-informed watch timeout. Future work should measure tracking reliability, stopping behavior, thermal stability, and navigation performance before broader operation. ScoutDog remains an educational prototype for supervised use (Team 3, “Recorded Verification Results”).

## Works Cited

Team 3. “Recorded Verification Results.” *ScoutDog*, GitHub, 8 Dec. 2026, https://github.com/IdrisJunaidAI/ScoutDog/blob/main/docs/VERIFIED_RESULTS.md.

Team 3. “System Architecture.” *ScoutDog*, GitHub, 8 Dec. 2026, https://github.com/IdrisJunaidAI/ScoutDog/blob/main/docs/ARCHITECTURE.md.
