# Verification and validation

The current implementation has 195 passing mocked tests and limited hardware observations summarized in [Verified results](VERIFIED_RESULTS.md). These are separate forms of evidence. The physical [verification ledger](../tests/verification.csv) preserves its stronger acceptance criteria unless the corresponding test was actually completed.

For further physical checks, use a clear level floor, a supervising operator, and a stable sensor mount. Record date, test conditions, observed behavior, and evidence. Range calibration should compare three known distances. A ten-minute concurrent streaming/sensing trial should record interruptions, starting/ending CPU temperature, and throttling flags. Neither test is established by isolated dashboard values.

Following and patrol have different behavior. Following selects Brisk, uses one HUSKYLENS person detection, and can keep moving during target loss in valid frames; patrol uses local model decisions and bounded batches. Missing ultrasonic echoes are permitted, while retained close readings and real sensor faults block motion. Test turning, target loss, near-person pauses, and stopping independently before claiming reliable route navigation. Do not intentionally create collisions.

Reproduce software checks using the commands in [source instructions](../src/README.md). Repository link checking does not actuate hardware and is not a hardware-validation substitute.

## Source attribution

Proposed acceptance criteria and evidence boundaries are based on Team 3’s “System Architecture” and “Recorded Verification Results.” These criteria are not represented as completed tests.

Full MLA 9 entries: [Works Cited](REFERENCES.md).
