from __future__ import annotations

import re
import unittest
from pathlib import Path

from tests.recovery_model import MaskRom, ack_plausible, packet_edges

ROOT = Path(__file__).resolve().parents[1]


class KeyWaveformTests(unittest.TestCase):
    def test_published_key_decodes(self) -> None:
        rom = MaskRom()
        for clock, data in packet_edges():
            rom.key_sample(clock, data, 0)
        self.assertEqual(rom.state, "ack")
        self.assertEqual(rom.nbits, 16)
        self.assertTrue(rom.finish_ack(1500))

    def test_wrong_key_does_not_ack(self) -> None:
        rom = MaskRom()
        for clock, data in packet_edges(0x16EE):
            rom.key_sample(clock, data, 0)
        self.assertEqual(rom.state, "listen")

    def test_sof_four_consistent_periods_calibrates(self) -> None:
        rom = MaskRom(state="sof_wait")
        for index, now in enumerate((0, 1000, 2000, 3000, 4000)):
            self.assertEqual(rom.sof_falling(now), index == 4)
        self.assertEqual(rom.state, "calibrated")


class AckFilterTests(unittest.TestCase):
    def test_real_ack_accepted(self) -> None:
        self.assertTrue(ack_plausible(3, 1500))

    def test_absent_target_needs_high_evidence(self) -> None:
        self.assertFalse(ack_plausible(0, 1500))
        self.assertFalse(ack_plausible(2, 1500))

    def test_short_glitch_rejected(self) -> None:
        self.assertFalse(ack_plausible(3, 100))

    def test_host_reset_rejected(self) -> None:
        self.assertFalse(ack_plausible(3, 10_000))


class FirmwareSourceTests(unittest.TestCase):
    def test_zero_pin_map(self) -> None:
        source = (ROOT / "config.h").read_text()
        expected = {
            "PIN_DP": "0",
            "PIN_DM": "1",
            "PIN_PULLUP_DP": "2",
            "PIN_PULLUP_DM": "3",
            "PIN_BUTTON": "4",
            "SOF_PERIOD_CYCLES": "1000",
            "SOF_PULSE_CYCLES": "4",
        }
        for name, value in expected.items():
            with self.subTest(name=name):
                self.assertRegex(
                    source, rf"#define\s+{name}\s+{re.escape(value)}(?:\s|/)"
                )

    def test_pio_only_changes_direction_not_output_high(self) -> None:
        source = (ROOT / "usb_key.pio").read_text()
        code = [line.split(";", 1)[0].strip() for line in source.splitlines()]
        code = [line for line in code if line]
        self.assertFalse(any(line.startswith("set pins") for line in code))
        self.assertTrue(any(line.startswith("out pindirs") for line in code))
        self.assertTrue(any(line.startswith("set pindirs") for line in code))


if __name__ == "__main__":
    _ = unittest.main()
