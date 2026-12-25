"""Regression fixtures for the two observed Starward battle layouts."""
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import Mock, patch

from outcome_observer import OutcomeDetector, find_core, snapshot
from runtime_inspector import Reader, UnsupportedBuild
from state_source import StateSource


class BattleFixture:
    """Small synthetic scene with the field positions observed in each build."""

    def __init__(self, current=True):
        data, state, team, battle = (0x38, 0x88, 0x98, 0xC8) if current else (0x28, 0x78, 0xD8, 0x120)
        self.types = {
            ("", "Core"): [("<Data>k__BackingField", data, 0x12), ("mCurrentState", state, 0x12)],
            ("Data", "xData"): [("mBattleData", 0x168, 0x12)],
            ("", "xUiBattleData"): [("mSelfTeamId", team, 8), ("<BattleId>k__BackingField", battle, 10)],
            ("", "StateBattleNet"): [("mSceneParameter", 0x118, 0x12), ("mIsBattleEnd", 0x181, 2),
                                     ("mIsBattleResult", 0x182, 2)],
            ("ViewSceneComponents", "ViewSceneParameterComponent"): [
                ("mFloatParameters", 0x30, 0x15), ("mFloat2Parameters", 0x40, 0x15)],
        }
        self.words = {
            0x1000 + state: 0x2000, 0x1000 + data: 0x3000, 0x3168: 0x4000,
            0x4000 + team: 2, 0x4000 + battle: 12345678901, 0x2118: 0x5000,
            0x5030: 0x6000, 0x5040: 0x7000, 0x6018: 0x8000, 0x7018: 0x9000,
            0x6020: 1, 0x7020: 1, 0x8018: 4, 0x9018: 4,
        }
        self.strings = {}
        for address, name in [(0x2000, "StateBattleNet"), (0x3000, "xData"),
                              (0x4000, "xUiBattleData"), (0x5000, "ViewSceneParameterComponent")]:
            self.words[address] = address + 0x500
            self.words[address + 0x510] = address + 0x600
            self.strings[address + 0x600] = name
        self.memory = {0x2181: b"\x00", 0x2182: b"\x00",
                       0x8020: struct.pack("<iiif", 2, -1, 2, 7),
                       0x9020: struct.pack("<iiiff", 1, -1, 1, 1000, 3500)}

    def finish(self, winner):
        self.words[0x7020] = 2
        self.memory[0x8020] = struct.pack("<iiif", 2, -1, 2, 8)
        points = (1000, 0) if winner == 1 else (0, 3500)
        self.memory[0x9020] = (struct.pack("<iiiff", 1, -1, 1, *points)
                               + struct.pack("<iiiff", 2, -1, 2, winner == 1, winner == 2))

    def assemblies(self):
        return iter([{"name": "Game.dll"}])

    def classes(self, game):
        return ({"namespace": ns, "name": name} for ns, name in self.types)

    def class_details(self, klass, **kwargs):
        fields = self.types[klass["namespace"], klass["name"]]
        return {"static_fields": 0x1000 if klass["name"] == "Core" else 0,
                "fields": [{"name": n, "offset": o, "type_code": t,
                            "attributes": 0x11 if klass["name"] == "Core" else 1} for n, o, t in fields]}

    def read(self, address, size):
        data = self.memory[address]
        assert len(data) == size
        return data

    def u64(self, address):
        return self.words[address]

    u32 = u64

    def string(self, address):
        return self.strings[address]


class BattleLayoutTests(unittest.TestCase):
    def test_replay_waits_for_loading_and_does_not_interpret_recorded_scores(self):
        reader = BattleFixture()
        layout = find_core(reader)
        reader.strings[0x2600] = "StateBattleReplay"
        reader.types["", "StateBattleReplay"] = [
            ("mIsReplaying", 0xEC, 2), ("mIsPaused", 0xED, 2), ("mIsGameEnd", 0x108, 2),
            ("mHasReplayError", 0x109, 2), ("mLoadPage", 0x120, 0x12)]
        reader.memory.update({0x20EC: bytes([1]), 0x20ED: bytes([0]), 0x2108: bytes([0]), 0x2109: bytes([0])})
        reader.words[0x2120] = 0x5000
        self.assertFalse(snapshot(reader, layout)["ready"])
        reader.words[0x2120] = 0
        reader.finish(winner=1)
        playing = snapshot(reader, layout)
        self.assertTrue(playing["replay"] and playing["ready"])
        self.assertNotIn("team_result", playing)
        reader.memory[0x20EC], reader.memory[0x20ED] = bytes([0]), bytes([1])
        self.assertTrue(snapshot(reader, layout)["ready"])
        reader.memory[0x2108] = bytes([1])
        self.assertFalse(snapshot(reader, layout)["ready"])
        reader.memory[0x2108], reader.memory[0x2109] = bytes([0]), bytes([1])
        self.assertFalse(snapshot(reader, layout)["ready"])

    def test_both_layouts_read_the_correct_team_and_early_result_once(self):
        for current in (False, True):
            for winner in (1, 2):
                with self.subTest(current=current, winner=winner):
                    reader = BattleFixture(current)
                    layout = find_core(reader)
                    detector = OutcomeDetector()
                    attached, = detector.update(snapshot(reader, layout))
                    self.assertEqual((12345678901, 2, False), (
                        attached["battle_id"], attached["self_team"], attached["already_finished"]))
                    self.assertEqual([], detector.update(snapshot(reader, layout)))
                    reader.finish(winner)
                    self.assertEqual([], detector.update(snapshot(reader, layout)))
                    outcome, = detector.update(snapshot(reader, layout))
                    self.assertEqual("victory" if winner == 2 else "defeat", outcome["outcome"])
                    self.assertEqual(0, outcome["team_life"][2 - winner])
                    self.assertFalse(outcome["server_end"] or outcome["server_result"])
                    reader.memory[0x2181] = reader.memory[0x2182] = b"\x01"
                    self.assertEqual([], detector.update(snapshot(reader, layout)))

    def test_invalid_team_field_is_rejected_before_reading_the_match(self):
        for offset, type_code in [(0x98, 0x12), (-1, 8), (0xC8, 8), (0x800, 8)]:
            with self.subTest(offset=offset, type_code=type_code):
                reader = BattleFixture()
                reader.types["", "xUiBattleData"][0] = ("mSelfTeamId", offset, type_code)
                with self.assertRaises(UnsupportedBuild):
                    find_core(reader)

    def test_unrecognized_binary_falls_back_without_reading_game_tables(self):
        with tempfile.TemporaryDirectory() as folder:
            binary = Path(folder)/"GameAssembly.dll"
            binary.write_bytes(b"unrecognized build")
            reader = Reader.__new__(Reader)
            reader.modules = {"gameassembly.dll": {"path": str(binary)}}
            reader.base = 0
            reader.read = Mock(side_effect=AssertionError("Accessed an unverified layout"))
            reader.close = Mock()
            notify = Mock()
            source = StateSource({"log_sources": [{"game_root": folder}]}, notify)
            with patch("state_source.game_processes", return_value=[42]), patch("state_source.Reader", return_value=reader):
                self.assertEqual([], source.poll(0))
                self.assertEqual([], source.poll(3))
            notify.assert_called_once()
            self.assertEqual("direct_unavailable", notify.call_args.args[0])
            reader.read.assert_not_called()
            reader.close.assert_called_once()

    def test_reader_retries_until_game_types_are_loaded(self):
        reader = BattleFixture()
        reader.types.pop(("", "StateBattleNet"))
        with self.assertRaisesRegex(RuntimeError, "not loaded"):
            find_core(reader)
