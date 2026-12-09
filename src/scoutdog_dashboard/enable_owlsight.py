#!/usr/bin/env python3
"""Enable confirmed OwlSight OV64A40 on Pi 5 CAM/DISP1; preserve a boot backup."""
from datetime import datetime, timezone
import os
from pathlib import Path
import re

CONFIG = Path('/boot/firmware/config.txt')
OVERLAY = 'dtoverlay=ov64a40,link-frequency=360000000'


def prepare(text):
    active = [line.strip() for line in text.splitlines() if line.strip() and not line.lstrip().startswith('#')]
    camera_overlays = [line for line in active if line.startswith('dtoverlay=') and any(name in line for name in ('ov64', 'arducam', 'imx'))]
    if camera_overlays and camera_overlays != [OVERLAY]:
        raise RuntimeError('Another explicit camera overlay is present. Review it before editing: ' + repr(camera_overlays))
    if OVERLAY in active and 'camera_auto_detect=0' in active:
        return text
    if sum(line.startswith('camera_auto_detect=') for line in active) != 1:
        raise RuntimeError('Expected exactly one camera_auto_detect setting; review the file manually.')
    result = re.sub(r'^camera_auto_detect=[01]\s*$', 'camera_auto_detect=0', text, flags=re.MULTILINE)
    if OVERLAY not in active:
        result = result.rstrip() + '\n\n[all]\n# Arducam OwlSight on CAM/DISP1; conservative link frequency.\n' + OVERLAY + '\n'
    return result


def main():
    if os.geteuid() != 0:
        raise SystemExit('Run this reviewed camera configuration helper with sudo.')
    model = Path('/proc/device-tree/model').read_text()
    if 'Raspberry Pi 5' not in model:
        raise SystemExit('This helper is for the confirmed Raspberry Pi 5 only.')
    if not Path('/boot/firmware/overlays/ov64a40.dtbo').exists():
        raise SystemExit('The built-in ov64a40 overlay is missing; no changes made.')
    original = CONFIG.read_text()
    updated = prepare(original)
    if original == updated:
        print('OwlSight configuration is already present.')
        return
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    backup = CONFIG.with_name('config.txt.before-scoutdog-' + stamp)
    with backup.open('x') as out:
        out.write(original)
    CONFIG.write_text(updated)
    if CONFIG.read_text() != updated:
        CONFIG.write_text(original)
        raise RuntimeError('Verification failed; original configuration restored.')
    print('Saved backup:', backup)
    print('Enabled OwlSight on CAM/DISP1. Reboot to load the camera driver.')


if __name__ == '__main__':
    main()
