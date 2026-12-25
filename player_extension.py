"""Starward's audio worker: game logs, read-only state, and UI commands."""

from datetime import datetime
import json
from pathlib import Path
import queue
import time

from result_gate import ResultGate
from state_source import StateSource
from automatic_flow import MatchModeObserver, MODE_LABELS
from battle_music import choose_battle_track


def install(core, app_root, event_filename="events.jsonl"):
    if getattr(core.LogBgmMonitor, "_direct_extension_installed", False):
        return
    app_root = Path(app_root)
    event_path = app_root / "diagnostics" / event_filename
    status = {"text": "Waiting for Starward", "code": "waiting"}
    core.direct_status = status

    def record(event, **values):
        if event == "direct_attached":
            status["text"] = "Instant results ready"
            status["code"] = "ready"
        elif event == "direct_unavailable":
            status["text"] = "Standard results — instant detection unavailable"
            status["code"] = "fallback"
        elif event == "direct_waiting":
            status["text"] = "Waiting for Starward"
            status["code"] = "waiting"
        elif event == "monitor_stopped":
            status["text"] = "Monitoring stopped"
            status["code"] = "stopped"
        elif event == "monitor_paused":
            status["code"] = "paused"
        payload = {"time": datetime.now().astimezone().isoformat(timespec="milliseconds"), "event": event, **values}
        with event_path.open("a", encoding="utf-8") as output:
            output.write(json.dumps(payload) + "\n")

    def play_state(monitor, state, instant=False, selected=None):
        track = selected or (choose_battle_track(monitor) if state == "IN_GAME" else monitor.playlist_manager.choose(state))
        if not track or not track.path.is_file():
            return False
        fade = monitor.player.crossfade_ms
        try:
            if instant:
                monitor.player.crossfade_ms = 0
                # A new match must restart even when it uses the same cue file.
                monitor.player._current = None
            monitor.player.play(track)
            success = monitor.player.dry_run or monitor.player.playing
            if success:
                record("track_played", state=state, instant=instant, track=str(track.path))
            return success
        except Exception as error:
            record("playback_failed", state=state, reason=str(error))
            return False
        finally:
            monitor.player.crossfade_ms = fade

    def run(monitor):
        gate = ResultGate()
        source = StateSource(monitor.config, record)
        match_mode = MatchModeObserver()
        monitor.detected_mode = None
        next_log = 0.0
        next_music_scan = 0.0
        commands = getattr(monitor, "direct_commands", None)
        listening = getattr(monitor, "direct_listening", True)

        def refresh_music(config):
            changed = monitor.reload_playlists(config)
            if changed:
                record("music_library_changed", counts={key: len(value) for key, value in monitor.playlists.items()})
                current = monitor.player.current
                phase = monitor.detector.phase
                # The log can still say IN_GAME for several seconds after the
                # knockout. A folder refresh must not replace the result cue.
                if gate.played_state and phase in ("IN_GAME", "RESULT_PENDING", "RESULT_WIN", "RESULT_LOSE"):
                    return
                if listening and not monitor.player.paused and (current is None or current.state != phase) and phase in monitor.playlists:
                    play_state(monitor, phase)

        record("monitor_started", direct_results=True)
        try:
            while not monitor.stop_event.is_set():
                now = time.monotonic()
                if now >= next_music_scan:
                    refresh_music(monitor.config)
                    next_music_scan = now+1
                if commands:
                    while True:
                        try:
                            command, value = commands.get_nowait()
                        except queue.Empty:
                            break
                        try:
                            if command == "toggle_pause":
                                monitor.player.toggle_pause()
                            elif command == "volume":
                                monitor.player.set_volume(float(value))
                            elif command == "stop_audio":
                                monitor.player.stop()
                            elif command == "preview":
                                monitor.player._current = None
                                monitor.player.play(value)
                            elif command == "next":
                                current = monitor.player.current
                                state = current.state if current else "IN_GAME"
                                monitor.player._current = None
                                play_state(monitor, state)
                            elif command == "reload":
                                monitor.config = value
                                refresh_music(value)
                            elif command == "configure":
                                monitor.config = value
                                refresh_music(value)
                                monitor.player.set_volume(float(value.get("volume", .1)))
                                monitor.player.crossfade_ms = int(value.get("crossfade_ms", 600))
                                monitor.detector.set_player_name(value.get("player_name", ""))
                                monitor.detector.set_player_name_2(value.get("player_name_2", ""))
                                monitor.detector.monitor_mode = "auto"
                                monitor.tailer.sources = core._load_log_sources(value)
                                monitor.tailer.reset()
                                monitor._last_event_path = None
                                source.close()
                                source = StateSource(value, record)
                                next_log = 0
                            elif command == "listening":
                                listening = bool(value)
                                monitor.direct_listening = listening
                                source.close()
                                monitor.tailer.reset()
                                monitor.detector.reset()
                                monitor._last_event_path = None
                                next_log = 0
                                record("monitor_started" if listening else "monitor_paused")
                        except Exception as error:
                            record("control_failed", command=command, reason=str(error))
                if listening and now >= next_log:
                    for source_name, path, line in monitor.tailer.poll():
                        if monitor._last_event_path != path:
                            if monitor._last_event_path is not None:
                                monitor.detector.reset()
                                match_mode = MatchModeObserver()
                                monitor.detected_mode = None
                            monitor._last_event_path = path
                        if match_mode.observe(line):
                            monitor.detected_mode = match_mode.mode
                            record("match_mode_detected", mode=match_mode.mode)
                        previous_phase = monitor.detector.phase
                        state = monitor.detector.feed(line)
                        if not state:
                            continue
                        if state == "IN_GAME" and previous_phase == "IN_GAME":
                            # Reconnect/duplicate GO notifications belong to the
                            # same match. Do not pick another song or rearm cues.
                            continue
                        if state == "LOBBY":
                            match_mode.reset()
                            monitor.detected_mode = None
                        if state == "LOBBY" or monitor.detector.offline_mode:
                            monitor.battle_id = None
                        if state in ("LOADING", "IN_GAME"):
                            gate.new_log_battle()
                        if state == "IN_GAME":
                            monitor.player._current = None
                        if gate.allows_result(state):
                            if play_state(monitor, state):
                                gate.played(state)
                        elif state in ("RESULT_WIN", "RESULT_LOSE"):
                            record("later_result_suppressed", state=state, battle_id=gate.battle_id)
                            continue
                        if monitor.on_event:
                            monitor.on_event(core.StateEvent(source=source_name, state=state, line=line, path=path))
                    next_log = time.monotonic() + monitor.poll_interval
                try:
                    for event in source.poll(now) if listening else []:
                        if event["event"] == "lobby_entered":
                            # Core remains StateLobby during matchmaking and
                            # selection. An initial sample must not override a
                            # more specific phase already read from the log.
                            if monitor.detector.phase in ("LOBBY", "MATCHING", "PREPARE", "BAN", "LOADING"):
                                continue
                            monitor.detector.reset()
                            monitor.detector._phase = "LOBBY"
                            monitor.battle_id = None
                            match_mode.reset()
                            monitor.detected_mode = None
                            play_state(monitor, "LOBBY")
                            record("lobby_entered", state="LOBBY")
                            if monitor.on_event:
                                monitor.on_event(core.StateEvent(source="Starward", state="LOBBY", line="已進入大廳", path=source.game_root / "GameAssembly.dll"))
                        elif event["event"] in ("training_loading", "training_started", "replay_loading", "replay_started"):
                            mode, action = event["event"].split("_")
                            phase = "IN_GAME" if action == "started" else "LOADING"
                            monitor.detected_mode = match_mode.mode = mode
                            monitor.battle_id = None
                            if not monitor.detector.offline_phase(mode, phase):
                                continue
                            gate.new_log_battle()
                            if phase == "IN_GAME":
                                monitor.player._current = None
                            play_state(monitor, phase)
                            record(event["event"], state=phase)
                            if monitor.on_event:
                                label = MODE_LABELS[mode]
                                message = label+"已開始" if phase == "IN_GAME" else "正在載入"+label
                                monitor.on_event(core.StateEvent(source="Starward", state=phase, line=message, path=source.game_root / "GameAssembly.dll"))
                        elif event["event"] in ("training_exited", "replay_exited"):
                            mode = event["event"].split("_")[0]
                            # The log may already have advanced to the next scene.
                            if monitor.detector.offline_mode != mode:
                                continue
                            monitor.detector.reset()
                            match_mode.reset()
                            monitor.detected_mode = None
                            if event.get("state") == "StateLobby":
                                monitor.detector._phase = "LOBBY"
                                play_state(monitor, "LOBBY")
                                if monitor.on_event:
                                    monitor.on_event(core.StateEvent(source="Starward", state="LOBBY", line="已離開"+MODE_LABELS[mode], path=source.game_root / "GameAssembly.dll"))
                        elif event["event"] == "battle_attached":
                            if monitor.detector.offline_mode:
                                monitor.detector.reset()
                                match_mode.reset()
                                monitor.detected_mode = None
                            gate.attach(event["battle_id"])
                            monitor.battle_id = event["battle_id"]
                            record("battle_attached", battle_id=event["battle_id"], self_team=event["self_team"], already_finished=event["already_finished"])
                            # On a restart the log tail begins after ON GAME START.
                            # Use only an active, unfinished battle, never a loading
                            # scene, replay, training session, or already-ended match.
                            if (not event["already_finished"] and event.get("battle_state") in (1, 2, 7)
                                    and monitor.detector.phase is None):
                                monitor.detector._phase = "IN_GAME"
                                resume = monitor.config.pop("_resume_battle", {})
                                tracks = monitor.playlists.get("IN_GAME", [])
                                old = next((track for track in tracks if str(track.path) == resume.get("track")
                                            and resume.get("battle_id") == event["battle_id"]), None)
                                if play_state(monitor, "IN_GAME", selected=old) and old:
                                    monitor.player.resume_position(resume.get("position", 0))
                                    if resume.get("paused"):
                                        monitor.player.toggle_pause()
                                if monitor.on_event:
                                    monitor.on_event(core.StateEvent(source="Starward", state="IN_GAME", line="已重新連線至對戰", path=source.game_root / "GameAssembly.dll"))
                        elif event["event"] == "direct_outcome":
                            state = "RESULT_WIN" if event["outcome"] == "victory" else "RESULT_LOSE"
                            record("direct_outcome", **{k: v for k, v in event.items() if k != "event"})
                            if gate.allows_result(state) and play_state(monitor, state, instant=True):
                                gate.played(state)
                                monitor.detector.result_started()
                                if monitor.on_event:
                                    monitor.on_event(core.StateEvent(source="Starward", state=state, line="Instant result: " + event["outcome"], path=source.game_root / "GameAssembly.dll"))
                except Exception as error:
                    # An unavailable state reader must leave regular playback alive.
                    record("direct_unavailable", reason=str(error))
                    source.close()
                    source.next_attach = time.monotonic() + 10
                monitor.stop_event.wait(max(0.001, min(0.01, next_log - time.monotonic())) if listening else 0.02)
        finally:
            source.close()
            record("monitor_stopped")

    core.LogBgmMonitor._run = run
    core.LogBgmMonitor._direct_extension_installed = True

    def submit_command(monitor, command, value=None):
        monitor.direct_commands.put((command, value))

    core.LogBgmMonitor.submit_command = submit_command

    record("extension_loaded")
