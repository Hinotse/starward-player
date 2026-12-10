"""Observe Starward's final-knockout result directly from game state.

Default operation is silent: it reports events without playing music. No game
function is invoked and no memory or game files are modified. --compare-log is
an optional measurement aid, never an input to outcome detection.
"""

from __future__ import annotations

import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import struct
import time

from runtime_inspector import GAME_ROOT, Reader
from training_flow import TRAINING_STATES, TrainingSessionDetector

SUPPORTED_GAME_ASSEMBLY = "e197897d9a6c61366f319b5eb215fa711753d61f4c9e66cb880a4085ddf8b1c7"


def validate_build():
    with (GAME_ROOT / "GameAssembly.dll").open("rb") as binary:
        actual = hashlib.file_digest(binary, "sha256").hexdigest()
    if actual != SUPPORTED_GAME_ASSEMBLY:
        raise RuntimeError("Starward's game code has changed; re-inspect this build before using the observer")


def class_name(reader, obj):
    if not obj:
        return ""
    klass = reader.u64(obj)
    return reader.string(reader.u64(klass + 0x10))


def find_core(reader):
    game = next(a for a in reader.assemblies() if a["name"] == "Game.dll")
    schema = {
        ("", "Core"): {"<Data>k__BackingField": 0x28, "mCurrentState": 0x78},
        ("Data", "xData"): {"mBattleData": 0x168},
        ("", "xUiBattleData"): {"mSelfTeamId": 0xD8, "<BattleId>k__BackingField": 0x120},
        ("", "StateBattleNet"): {"mSceneParameter": 0x118, "mIsBattleEnd": 0x181, "mIsBattleResult": 0x182},
        ("ViewSceneComponents", "ViewSceneParameterComponent"): {"mFloatParameters": 0x30, "mFloat2Parameters": 0x40},
    }
    found = {}
    for klass in reader.classes(game):
        identity = (klass["namespace"], klass["name"])
        if identity in schema:
            detail = reader.class_details(klass)
            offsets = {f["name"]: f["offset"] for f in detail["fields"]}
            if any(offsets.get(name) != offset for name, offset in schema[identity].items()):
                raise RuntimeError(f"{identity[1]} field layout has changed; this build needs inspection")
            found[identity] = detail
    if found.keys() != schema.keys():
        raise RuntimeError("Required battle types are not loaded")
    return found[("", "Core")]["static_fields"]


class OutcomeDetector:
    """Emit one outcome per new battle, with no stale attach-time playback."""

    def __init__(self):
        self.current_battle = None
        self.seen_result = False
        self.pending_result = None

    def update(self, data):
        if not data.get("ready"):
            self.pending_result = None
            return []
        events = []
        identity = (data["battle_id"], data["component"])
        values = data["team_result"]
        team = data["self_team"]
        if identity != self.current_battle:
            self.current_battle = identity
            self.pending_result = None
            self.seen_result = values is not None
            events.append({"event": "battle_attached", "battle_id": identity[0], "self_team": team, "already_finished": self.seen_result})
        if self.seen_result or values is None or team not in (1, 2):
            self.pending_result = None
            return events
        if len(values) != 2 or any(v not in (0.0, 1.0) for v in values):
            self.pending_result = None
            return events
        candidate = (identity, team, tuple(values))
        # Confirm on the following sample to avoid an entry still being written.
        if self.pending_result == candidate and (any(values) or data["battle_state"] in (8, 9)):
            self.seen_result = True
            outcome = "victory" if values[team-1] >= 1 else "defeat"
            events.append({"event": "direct_outcome", "outcome": outcome, "battle_id": identity[0], "self_team": team, "team_result": values, "team_life": data["team_life"], "server_end": data["server_end"], "server_result": data["server_result"]})
        else:
            self.pending_result = candidate
        return events


def read_parameters(reader, dictionary, dimensions):
    if not dictionary:
        return {}
    entries = reader.u64(dictionary + 0x18)
    count = reader.u32(dictionary + 0x20)
    if not entries or not 0 <= count <= 128:
        return {}
    capacity = reader.u64(entries + 0x18)
    if not count <= capacity <= 4096:
        raise ValueError("Unexpected scene parameter dictionary")
    stride = 12 + 4 * dimensions
    data = reader.read(entries + 0x20, count * stride)
    result = {}
    for index in range(count):
        start = index * stride
        hash_code = struct.unpack_from("<i", data, start)[0]
        if hash_code < 0:
            continue
        key = data[start + 8]
        values = struct.unpack_from("<" + "f" * dimensions, data, start + 12)
        result[key] = values[0] if dimensions == 1 else values
    return result


def snapshot(reader, core):
    state = reader.u64(core + 0x78)
    kind = class_name(reader, state)
    if kind in TRAINING_STATES:
        klass = reader.u64(state)
        cache = getattr(reader, "_training_offsets", {})
        if klass not in cache:
            parent = klass
            while parent:
                name = reader.string(reader.u64(parent+0x10))
                detail = reader.class_details({"address": parent, "name": name, "namespace": ""})
                if name == "StateBattleSingleBase":
                    field = next((f for f in detail["fields"] if f["name"] == "mSceneParameterComponent"), None)
                    if field is None or field["type_code"] != 0x12 or not 0x10 <= field["offset"] <= 0x400:
                        raise ValueError("Unexpected training parameter layout")
                    cache[klass] = field["offset"]
                    reader._training_offsets = cache
                    break
                parent = detail["parent"]
            else:
                raise ValueError("Training parameter class is unavailable")
        component = reader.u64(state+cache[klass])
        if class_name(reader, component) != "ViewSceneParameterComponent":
            return {"state": kind, "training": True, "ready": False}
        values = read_parameters(reader, reader.u64(component+0x30), 1)
        phase = values.get(2)
        if reader.u64(core+0x78) != state:
            raise ValueError("Training state changed during the sample")
        return {"state": kind, "training": True, "ready": phase in range(1, 10), "battle_state": phase}
    if kind != "StateBattleNet":
        return {"state": kind}
    data = reader.u64(core + 0x28)
    if class_name(reader, data) != "xData":
        raise ValueError("Unexpected root data type")
    battle = reader.u64(data + 0x168)
    if class_name(reader, battle) != "xUiBattleData":
        raise ValueError("Unexpected battle data type")
    component = reader.u64(state + 0x118)
    if class_name(reader, component) != "ViewSceneParameterComponent":
        return {"state": kind, "ready": False}
    scalar = read_parameters(reader, reader.u64(component + 0x30), 1)
    pairs = read_parameters(reader, reader.u64(component + 0x40), 2)
    result = {
        "state": kind,
        "ready": True,
        "battle_id": reader.u64(battle + 0x120),
        "component": component,
        "self_team": reader.u32(battle + 0xD8),
        "battle_state": scalar.get(2),
        "team_life": pairs.get(1),
        "team_result": pairs.get(2),
        "server_end": bool(reader.read(state + 0x181, 1)[0]),
        "server_result": bool(reader.read(state + 0x182, 1)[0]),
    }
    if reader.u64(core + 0x78) != state or reader.u64(state + 0x118) != component:
        raise ValueError("Scene changed during the sample")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pid", required=True, type=int)
    parser.add_argument("--seconds", type=float, default=180)
    parser.add_argument("--interval", type=float, default=0.01)
    parser.add_argument("--output", type=Path, default=Path(__file__).parent / "reports" / "outcome_observations.jsonl")
    parser.add_argument("--compare-log", action="store_true")
    args = parser.parse_args()
    if args.seconds <= 0 or not 0.005 <= args.interval <= 1:
        parser.error("Use a positive duration and an interval between 0.005 and 1 second")
    validate_build()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    reader = Reader(args.pid)
    core = find_core(reader)
    log = GAME_ROOT / "XZYPlay_Data" / "Logs" / f"Log_{datetime.now():%Y_%m_%d}.txt"
    log_position = log.stat().st_size if args.compare_log and log.exists() else 0
    start = time.perf_counter()
    detector = OutcomeDetector()
    training = TrainingSessionDetector()
    previous = None
    output = args.output.open("a", encoding="utf-8", buffering=1)

    def emit(event, **values):
        record = {"observed_at": datetime.now().isoformat(timespec="milliseconds"), "elapsed_sec": round(time.perf_counter()-start, 4), "event": event, **values}
        text = json.dumps(record)
        print(text, flush=True)
        output.write(text + "\n")

    emit("observer_started", pid=args.pid, interval_sec=args.interval, audio_enabled=False)
    try:
        while time.perf_counter() - start < args.seconds:
            try:
                data = snapshot(reader, core)
                identity = (data.get("battle_id"), data.get("component"))
                signature = (data["state"], identity, data.get("battle_state"), data.get("team_result"), data.get("server_end"), data.get("server_result"))
                if signature != previous:
                    emit("state_changed", **data)
                    previous = signature
                events = training.update(data)
                if not data.get("training"):
                    events += detector.update(data)
                for event in events:
                    emit(**event)
            except (OSError, ValueError, struct.error) as error:
                # A scene can be destroyed between two reads. Discard that sample.
                signature = ("unavailable",)
                if previous != signature:
                    emit("sample_unavailable", reason=str(error))
                    previous = signature
            if args.compare_log and log.exists():
                size = log.stat().st_size
                if size < log_position:
                    log_position = 0
                if size > log_position:
                    with log.open("rb") as source:
                        source.seek(log_position)
                        added = source.read()
                    log_position += len(added)
                    for line in added.decode("utf-8", errors="replace").splitlines():
                        for tag in ["ON BATTLE END PUSH", "ON BATTLE RESULT PUSH", "PageBattleMvpNew.prefab IsShow:True"]:
                            if tag in line:
                                timestamp = re.search(r"\d{2}:\d{2}:\d{2}:\d{3}", line)
                                emit("comparison_log_event", name=tag, game_timestamp=timestamp.group(0) if timestamp else None)
            time.sleep(args.interval)
    except KeyboardInterrupt:
        emit("observer_interrupted")
    finally:
        emit("observer_stopped")
        output.close()
        reader.close()


if __name__ == "__main__":
    main()
