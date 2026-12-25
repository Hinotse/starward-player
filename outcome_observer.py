"""Observe Starward's final-knockout result directly from game state.

Default operation is silent: it reports events without playing music. No game
function is invoked and no memory or game files are modified. --compare-log is
an optional measurement aid, never an input to outcome detection.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime
import json
from pathlib import Path
import re
import struct
import time

from runtime_inspector import Reader, UnsupportedBuild
from offline_flow import TRAINING_STATES, REPLAY_STATE, OfflineSessionDetector


@dataclass(frozen=True)
class BattleLayout:
    static_fields: int
    core_data: int
    core_state: int
    battle_data: int
    self_team: int
    battle_id: int
    scene: int
    server_end: int
    server_result: int
    scalars: int
    pairs: int


# IL2CPP field types. Only the two Core references are static.
BOOL, INT32, INT64, CLASS, GENERIC = 0x02, 0x08, 0x0A, 0x12, 0x15
FIELD_SCHEMA = {
    ("", "Core"): {"<Data>k__BackingField": ("core_data", CLASS), "mCurrentState": ("core_state", CLASS)},
    ("Data", "xData"): {"mBattleData": ("battle_data", CLASS)},
    ("", "xUiBattleData"): {"mSelfTeamId": ("self_team", INT32), "<BattleId>k__BackingField": ("battle_id", INT64)},
    ("", "StateBattleNet"): {"mSceneParameter": ("scene", CLASS), "mIsBattleEnd": ("server_end", BOOL),
                             "mIsBattleResult": ("server_result", BOOL)},
    ("ViewSceneComponents", "ViewSceneParameterComponent"): {
        "mFloatParameters": ("scalars", GENERIC), "mFloat2Parameters": ("pairs", GENERIC)},
}


def class_name(reader, obj):
    if not obj:
        return ""
    klass = reader.u64(obj)
    return reader.string(reader.u64(klass + 0x10))


def find_core(reader):
    """Resolve named fields once per session, after the native build check."""
    game = next(a for a in reader.assemblies() if a["name"] == "Game.dll")
    offsets = {}
    remaining = set(FIELD_SCHEMA)
    for klass in reader.classes(game):
        identity = (klass["namespace"], klass["name"])
        if identity not in remaining:
            continue
        detail = reader.class_details(klass, include_methods=False)
        fields = {field["name"]: field for field in detail["fields"]}
        static = identity == ("", "Core")
        if not fields or (static and not detail["static_fields"]):
            raise RuntimeError("Battle fields are not loaded yet")
        if static:
            offsets["static_fields"] = detail["static_fields"]
        used = set()
        for name, (key, expected) in FIELD_SCHEMA[identity].items():
            field = fields.get(name)
            width = {BOOL: 1, INT32: 4}.get(expected, 8)
            if (field is None or field["type_code"] != expected
                    or bool(field["attributes"] & 0x10) != static
                    or not (0 if static else 0x10) <= field["offset"] <= 0x400
                    or field["offset"] % width or field["offset"] in used):
                raise UnsupportedBuild(f"Unexpected {identity[1]}.{name} layout; using log results")
            offsets[key] = field["offset"]
            used.add(field["offset"])
        remaining.remove(identity)
        if not remaining:
            break
    if remaining:
        raise RuntimeError("Required battle types are not loaded")
    return BattleLayout(**offsets)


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
            events.append({"event": "battle_attached", "battle_id": identity[0], "self_team": team,
                           "already_finished": self.seen_result, "battle_state": data["battle_state"]})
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


def replay_snapshot(reader, state):
    """Resolve replay-only fields lazily so online matches do not depend on them."""
    klass = reader.u64(state)
    cache = getattr(reader, "_replay_offsets", {})
    if klass not in cache:
        detail = reader.class_details({"address": klass, "name": REPLAY_STATE, "namespace": ""}, include_methods=False)
        fields = {field["name"]: field for field in detail["fields"]}
        offsets = {}
        for name, expected in (("mIsReplaying", BOOL), ("mIsPaused", BOOL), ("mIsGameEnd", BOOL),
                               ("mHasReplayError", BOOL), ("mLoadPage", CLASS)):
            field = fields.get(name)
            if (not field or field["type_code"] != expected or field["attributes"] & 0x10
                    or not 0x10 <= field["offset"] <= 0x400
                    or (expected == CLASS and field["offset"] % 8)):
                raise ValueError("Unexpected replay field layout")
            offsets[name] = field["offset"]
        cache[klass] = offsets
        reader._replay_offsets = cache
    offsets = cache[klass]

    def flag(name):
        return bool(reader.read(state+offsets[name], 1)[0])

    ended = flag("mIsGameEnd") or flag("mHasReplayError")
    playing = flag("mIsReplaying") or flag("mIsPaused")
    ready = playing and not ended and not reader.u64(state+offsets["mLoadPage"])
    return {"state": REPLAY_STATE, "replay": True, "ready": ready, "ended": ended}


def snapshot(reader, layout):
    core = layout.static_fields
    state = reader.u64(core + layout.core_state)
    kind = class_name(reader, state)
    if kind == REPLAY_STATE:
        replay = replay_snapshot(reader, state)
        if reader.u64(core+layout.core_state) != state:
            raise ValueError("Replay changed during the sample")
        return replay
    if kind in TRAINING_STATES:
        klass = reader.u64(state)
        cache = getattr(reader, "_training_offsets", {})
        if klass not in cache:
            parent = klass
            while parent:
                name = reader.string(reader.u64(parent+0x10))
                detail = reader.class_details({"address": parent, "name": name, "namespace": ""}, include_methods=False)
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
        values = read_parameters(reader, reader.u64(component+layout.scalars), 1)
        phase = values.get(2)
        if reader.u64(core+layout.core_state) != state:
            raise ValueError("Training state changed during the sample")
        return {"state": kind, "training": True, "ready": phase in range(1, 10), "battle_state": phase}
    if kind != "StateBattleNet":
        return {"state": kind}
    data = reader.u64(core + layout.core_data)
    if class_name(reader, data) != "xData":
        raise ValueError("Unexpected root data type")
    battle = reader.u64(data + layout.battle_data)
    if class_name(reader, battle) != "xUiBattleData":
        raise ValueError("Unexpected battle data type")
    component = reader.u64(state + layout.scene)
    if class_name(reader, component) != "ViewSceneParameterComponent":
        return {"state": kind, "ready": False}
    scalar = read_parameters(reader, reader.u64(component + layout.scalars), 1)
    pairs = read_parameters(reader, reader.u64(component + layout.pairs), 2)
    result = {
        "state": kind,
        "ready": True,
        "battle_id": reader.u64(battle + layout.battle_id),
        "component": component,
        "self_team": reader.u32(battle + layout.self_team),
        "battle_state": scalar.get(2),
        "team_life": pairs.get(1),
        "team_result": pairs.get(2),
        "server_end": bool(reader.read(state + layout.server_end, 1)[0]),
        "server_result": bool(reader.read(state + layout.server_result, 1)[0]),
    }
    if reader.u64(core + layout.core_state) != state or reader.u64(state + layout.scene) != component:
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
    args.output.parent.mkdir(parents=True, exist_ok=True)
    reader = Reader(args.pid)
    core = find_core(reader)
    root = Path(reader.modules["gameassembly.dll"]["path"]).parent
    log = root / "XZYPlay_Data" / "Logs" / f"Log_{datetime.now():%Y_%m_%d}.txt"
    log_position = log.stat().st_size if args.compare_log and log.exists() else 0
    start = time.perf_counter()
    detector = OutcomeDetector()
    offline = OfflineSessionDetector()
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
                signature = (data["state"], identity, data.get("ready"), data.get("battle_state"), data.get("team_result"), data.get("server_end"), data.get("server_result"))
                if signature != previous:
                    emit("state_changed", **data)
                    previous = signature
                events = offline.update(data)
                if not (data.get("training") or data.get("replay")):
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
