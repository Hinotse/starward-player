"""Exercise our standalone engine with generated audio and SDL's silent driver."""

import copy
import json
import os
from pathlib import Path
import queue
import threading
import time

from outcome_observer import OutcomeDetector
from offline_flow import OfflineSessionDetector


def run(core, extension, original_config, app_root):
    os.environ["SDL_AUDIODRIVER"] = "dummy"
    outcomes = []
    original_source = extension.StateSource
    original_play = core.AudioPlayer.play
    play_calls = []

    def observe_play(player, track):
        original_play(player, track)
        play_calls.append((track.state, threading.get_ident(), player.playing, player.crossfade_ms, str(track.path)))

    core.AudioPlayer.play = observe_play
    try:
        scenarios = [
            ("casual", "victory", True, ["UpdateMatchDataInGamePush State:Matching Type:Normal_2v2", "State:Confirmed"]),
            ("rank", "defeat", True, ["UpdateMatchDataInGamePush State:Matching Type:Rank_2v2", "State:Confirmed", "[UI_LOG] PageBattleBanPick2V2.prefab IsShow:True"]),
            ("custom", "victory", False, ["[UI_LOG] PageCustomRoom.prefab IsShow:True", "[UI_LOG] PageBattleBanPick1V1.prefab IsShow:True"]),
            (None, "defeat", True, []),  # The player was opened during the match.
        ]
        for mode, outcome, with_direct, prefix in scenarios:
            config = copy.deepcopy(original_config)
            config["poll_interval_sec"] = 0.02
            config["crossfade_ms"] = 600 if with_direct else 0
            # Deliberately retain an old saved setting; automatic flows must
            # still accept ranked BAN and direct custom-room transitions.
            config["monitor_mode"] = "casual"
            if mode is None:
                config["_resume_battle"] = {"battle_id": 101, "track": config["tracks"]["IN_GAME"]["files"][1],
                                            "paused": True, "position": 0.2}
            received = []
            monitor = core.LogBgmMonitor(config, on_event=received.append, dry_run=False, base_dir=Path(app_root) / "profile")
            monitor.direct_commands = queue.Queue()
            finished = threading.Event()
            stage = [0]
            early = []
            paused_after_resume = []
            local_name = config["player_name"]
            state = "RESULT_WIN" if outcome == "victory" else "RESULT_LOSE"
            word = "Win" if outcome == "victory" else "Lose"
            log_path = Path(app_root) / "diagnostics" / "test-game-events.txt"

            class FakeTailer:
                current_source = "Integration test"
                current_path = log_path

                def poll(self):
                    if stage[0] == 0:
                        stage[0] = 1
                        if mode is None:
                            return []
                        return [("Test", log_path, line) for line in prefix + ["[UI_LOG] PageBattleLoading.prefab IsShow:True", "LoadSceneAsync: trainingV2", "ON GAME START"]]
                    if stage[0] == 1 and (not with_direct or early):
                        # Read the mixer before delivering any late result.
                        stage[0] = 2
                        return [("Test", log_path, "UpdateMatchDataInGamePush State:None Type:None Timestamp:0"),
                                ("Test", log_path, "ON BATTLE END PUSH"),
                                ("Test", log_path, "ON BATTLE RESULT PUSH"),
                                ("Test", log_path, "upload sdk battle player " + local_name + " SubChannelId:364 ChannelAccName: ChannelAccId:0 Result:" + word)]
                    if stage[0] == 2:
                        stage[0] = 3
                        finished.set()
                    return []

                def reset(self):
                    pass

            class FakeSource:
                def __init__(self, cfg, notify):
                    self.step = 0
                    self.detector = OutcomeDetector()
                    self.game_root = Path(app_root)
                    self.closed = False

                def poll(self, now=None):
                    if not with_direct:
                        return []
                    self.step += 1
                    if mode is None and self.step == 2:
                        paused_after_resume.append(monitor.player.paused)
                    # Replay the team-2 transitions observed on Steam 3.4.0.
                    result = (0, 1) if outcome == "victory" else (1, 0)
                    points = (0, 3500) if outcome == "victory" else (1000, 0)
                    if self.step == 4:
                        # A rescan between the knockout and SDK result must not
                        # replace the instant cue with another battle song.
                        changed = copy.deepcopy(config)
                        changed["tracks"]["LOBBY"]["loop"] = not changed["tracks"]["LOBBY"]["loop"]
                        monitor.submit_command("reload", changed)
                    if self.step == 5:
                        current = monitor.player.current
                        early.append(current.state if current and monitor.player.playing else None)
                    return self.detector.update(dict(
                        ready=True, battle_id=101, component=200, self_team=2,
                        team_result=result if self.step >= 2 else None,
                        team_life=points if self.step >= 2 else (1000, 3500),
                        battle_state=8 if self.step >= 2 else 7,
                        server_end=stage[0] >= 2, server_result=stage[0] >= 2))

                def close(self):
                    self.closed = True

            extension.StateSource = FakeSource
            monitor.tailer = FakeTailer()
            start_index = len(play_calls)
            monitor.start()
            try:
                assert finished.wait(3), "Monitor stopped processing events"
                calls = play_calls[start_index:]
                result_calls = [call for call in calls if call[0] in ("RESULT_WIN", "RESULT_LOSE")]
                assert len(result_calls) == 1, (outcome, with_direct, result_calls)
                assert early == ([state] if with_direct else []), "Result music did not start before the log"
                assert result_calls[0][0] == state
                assert result_calls[0][2], "SDL mixer did not start result playback"
                assert result_calls[0][3] == 0
                assert len({call[1] for call in calls}) == 1, "Audio playback used multiple worker threads"
                assert sum(event.state == state for event in received) == 1, "Expected one result in the UI"
                assert monitor.detected_mode == mode, (mode, monitor.detected_mode)
                phases = [event.state for event in received]
                if mode is None:
                    assert paused_after_resume == [True], "Update lost the paused battle state"
                    assert phases == ["IN_GAME", state], ("Match reset interrupted the result", phases)
                    assert [c[4] for c in calls if c[0] == "IN_GAME"] == [config["_resume_battle"]["track"]]
                else:
                    assert "LOADING" in phases and "IN_GAME" in phases
                assert monitor.player.current.state == state, "Result music stopped before the real lobby"
                assert not monitor.player.paused, "Battle pause carried over to the knockout"
                assert ("BAN" in phases) == (mode in ("rank", "custom")), phases
            finally:
                monitor.stop()
            assert monitor.thread is None
            outcomes.append({"mode": mode, "outcome": outcome, "direct_detection": with_direct,
                             "played_before_log": bool(early), "result_play_count": len(result_calls),
                             "mixer_started": True, "serialized_playback": True})
        battle_order = check_battle_order(core, extension, original_config, app_root, play_calls)
        training = check_training(core, extension, original_config, app_root, play_calls)
        replay = check_replay(core, extension, original_config, app_root, play_calls)
        legacy_logs = check_legacy_logs(core, extension, original_config, app_root, play_calls)
        lobby_resume = check_lobby_resume(core, extension, original_config, app_root, play_calls)
        folder_changes = check_folder_changes(core, extension, original_config, app_root, play_calls)
        from diagnostic_audio import materialize
        codecs = []
        player = core.AudioPlayer(volume=0, crossfade_ms=0)
        try:
            for path in materialize(Path(app_root)/"diagnostics/fixtures"):
                player.play(core.Track("IN_GAME", path, path.stem))
                assert player.playing, "Bundled audio codec failed: "+path.suffix
                player.resume_position(.01)
                assert player.playing, "Resuming stopped playback: "+path.suffix
                codecs.append(path.suffix[1:])
                player.stop()
        finally:
            player.stop()
    finally:
        extension.StateSource = original_source
        core.AudioPlayer.play = original_play
    report = {"passed": True, "standalone": True, "cases": outcomes, "battle_order_checks": battle_order,
              "training_checks": training, "replay_checks": replay, "legacy_log_checks": legacy_logs,
              "lobby_resume_checks": lobby_resume, "folder_change_checks": folder_changes,
              "codec_checks": ["wav"]+codecs, "audio_driver": "dummy"}
    (Path(app_root) / "diagnostics" / "integration-checks.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("Integration checks passed", json.dumps(report))


def check_battle_order(core, extension, original_config, app_root, play_calls):
    results = []
    files = original_config["tracks"]["IN_GAME"]["files"][:3]
    assert len(files) >= 2, "Shuffle checks need at least two battle songs"
    matches = len(files)+1
    log_path = Path(app_root)/"diagnostics"/"test-battle-order.txt"

    class EmptySource:
        def __init__(self, config, notify):
            pass
        def poll(self, now=None):
            return []
        def close(self):
            pass

    extension.StateSource = EmptySource
    for shuffle in (True, False):
        config = copy.deepcopy(original_config)
        config["battle_shuffle"] = shuffle
        config["crossfade_ms"] = 0
        config["poll_interval_sec"] = .01
        config["tracks"]["IN_GAME"]["files"] = files
        monitor = core.LogBgmMonitor(config, dry_run=False, base_dir=Path(app_root)/"profile")
        finished = threading.Event()
        step = [0]

        class BattleTailer:
            def poll(self):
                if step[0] >= matches:
                    finished.set()
                    return []
                lines = []
                if step[0]:
                    lines += ["ON BATTLE END PUSH", "ON BATTLE RESULT PUSH",
                              "upload sdk battle player "+config["player_name"]+" SubChannelId:364 ChannelAccName: ChannelAccId:0 Result:Win",
                              "Load State StateLobby"]
                lines += ["[UI_LOG] PageBattleLoading.prefab IsShow:True", "ON GAME START", "ON GAME START"]
                step[0] += 1
                return [("Test", log_path, line) for line in lines]
            def reset(self):
                pass

        monitor.tailer = BattleTailer()
        start = len(play_calls)
        monitor.start()
        try:
            assert finished.wait(5), "Battle selection checks did not complete"
            songs = [call[4] for call in play_calls[start:] if call[0] == "IN_GAME"]
            assert len(songs) == matches, "Repeated start notification changed battle music"
            if shuffle:
                assert set(songs[:len(files)]) == set(files), songs
                assert all(a != b for a, b in zip(songs, songs[1:])), songs
            else:
                assert songs == files+[files[0]], songs
            results.append({"shuffle": shuffle, "matches": matches, "one_song_per_match": True,
                            "duplicate_start_ignored": True, "ordering_verified": True})
        finally:
            monitor.stop()
    return results


def check_legacy_logs(core, extension, original_config, app_root, play_calls):
    """Use a real tailer with the filename regex found in migrated profiles."""
    class EmptySource:
        def __init__(self, config, notify):
            pass
        def poll(self, now=None):
            return []
        def close(self):
            pass
    extension.StateSource = EmptySource
    config = copy.deepcopy(original_config)
    folder = Path(app_root)/"diagnostics/legacy-log-check"
    folder.mkdir(exist_ok=True)
    path = folder/"Log_2026_12_10.txt"
    path.write_text("ON BATTLE RESULT PUSH\n", encoding="utf-8")
    config.update(log_file_pattern=r"Log_\d{4}_\d{2}_\d{2}\.txt", start_at_end=True, crossfade_ms=0, poll_interval_sec=.01)
    config["log_sources"] = [{"name": "Legacy regex fixture", "game_root": str(folder), "log_relative_folder": "."}]
    monitor = core.LogBgmMonitor(config, dry_run=False, base_dir=folder)
    before = len(play_calls)

    def until(predicate):
        deadline = time.monotonic()+3
        while time.monotonic() < deadline:
            if predicate():
                return
            time.sleep(.005)
        raise AssertionError("Legacy profile log playback did not advance")

    monitor.start()
    try:
        until(lambda: monitor.tailer.current_path == path)
        assert len(play_calls) == before, "Historical results were replayed"
        phases = [
            ("LOBBY", "[Info]:12:00:00:000 Load State StateLobby False"),
            ("LOADING", "[Info]:12:00:01:000 [UI_LOG] PageBattleLoading.prefab IsShow:True"),
            ("IN_GAME", "[Info]:12:00:02:000 ON GAME START"),
            ("RESULT_WIN", "ON BATTLE END PUSH\nON BATTLE RESULT PUSH\nupload sdk battle player "+config["player_name"]+" SubChannelId:1 Result:Win"),
            ("LOBBY", "Load State StateLobby False"),
        ]
        for state, line in phases:
            with path.open("a", encoding="utf-8") as log:
                log.write(line+"\n")
            until(lambda s=state: monitor.player.current is not None and monitor.player.current.state == s and monitor.player.playing)
        actual = [call[0] for call in play_calls[before:]]
        assert actual == [state for state, _ in phases], actual
        return {"regex_profile": True, "historical_results_skipped": True, "real_tailer_and_mixer": True, "phases": actual}
    finally:
        monitor.stop()


def check_lobby_resume(core, extension, original_config, app_root, play_calls):
    results = []
    for initial in (None, "LOBBY", "MATCHING", "PREPARE", "BAN", "LOADING", "RESULT_WIN"):
        finished = threading.Event()
        class LobbySource:
            def __init__(self, config, notify):
                self.game_root = Path(app_root)
                self.step = 0
            def poll(self, now=None):
                self.step += 1
                if self.step <= 2:
                    return [{"event": "lobby_entered"}]
                finished.set()
                return []
            def close(self):
                pass
        class EmptyTailer:
            def poll(self):
                return []
            def reset(self):
                pass
        extension.StateSource = LobbySource
        config = copy.deepcopy(original_config)
        config["crossfade_ms"] = 0
        monitor = core.LogBgmMonitor(config, dry_run=False, base_dir=Path(app_root)/"profile")
        monitor.tailer = EmptyTailer()
        monitor.detector._phase = initial
        before = len(play_calls)
        monitor.start()
        try:
            assert finished.wait(3), "Lobby attachment checks did not complete"
            calls = play_calls[before:]
            expected = ["LOBBY"] if initial in (None, "RESULT_WIN") else []
            assert [call[0] for call in calls] == expected, (initial, calls)
            results.append({"initial_phase": initial, "lobby_play_count": len(calls), "specific_phase_preserved": initial not in (None, "RESULT_WIN")})
        finally:
            monitor.stop()
    return results


def check_folder_changes(core, extension, original_config, app_root, play_calls):
    import shutil
    from sound_library import ensure_folders
    class EmptySource:
        def __init__(self, config, notify):
            pass
        def poll(self, now=None):
            return []
        def close(self):
            pass
    class EmptyTailer:
        def poll(self):
            return []
        def reset(self):
            pass
    extension.StateSource = EmptySource
    folder = Path(app_root)/"diagnostics"/("live-music-"+os.urandom(5).hex())/"Sound"
    ensure_folders(folder)
    config = copy.deepcopy(original_config)
    config.update(_sound_root=str(folder), crossfade_ms=0)
    monitor = core.LogBgmMonitor(config, dry_run=False, base_dir=folder.parent)
    monitor.tailer = EmptyTailer()
    monitor.direct_commands = queue.Queue()
    monitor.detector._phase = "IN_GAME"
    monitor.player._current = core.Track("LOADING", Path(original_config["tracks"]["LOADING"]["files"][0]), "previous phase", True)
    before = len(play_calls)
    monitor.start()
    try:
        first = folder/"battle/first.wav"
        shutil.copy2(original_config["tracks"]["IN_GAME"]["files"][0], first)
        deadline = time.monotonic()+3
        while time.monotonic()<deadline and not (monitor.player.current and monitor.player.current.state == "IN_GAME" and monitor.player.playing):
            time.sleep(.01)
        assert monitor.player.current.state == "IN_GAME" and monitor.player.playing, "New folder audio did not start for the current phase"
        shutil.copy2(original_config["tracks"]["IN_GAME"]["files"][1], folder/"battle/second.wav")
        deadline = time.monotonic()+3
        while time.monotonic()<deadline and len(monitor.playlists["IN_GAME"]) != 2:
            time.sleep(.01)
        assert len(monitor.playlists["IN_GAME"]) == 2
        assert len([call for call in play_calls[before:] if call[0] == "IN_GAME"]) == 1, "Rescanning restarted the current match's song"
        monitor.detector._phase = "MATCHING"
        shutil.copy2(first, folder/"matching/added-by-ui.wav")
        monitor.direct_commands.put(("reload", copy.deepcopy(config)))
        deadline = time.monotonic()+2
        while time.monotonic()<deadline and monitor.player.current.state != "MATCHING":
            time.sleep(.01)
        assert monitor.player.current.state == "MATCHING", "A UI rescan consumed the change without starting the current phase"
        return {"new_folder_audio_starts_current_phase": True, "adding_music_does_not_restart_match": True,
                "ui_rescan_starts_current_phase": True}
    finally:
        monitor.stop()


def check_replay(core, extension, original_config, app_root, play_calls):
    """Play the observed 3.4.0 replay sequence through the actual audio worker."""
    log_path = Path(app_root)/"diagnostics/test-replay.txt"
    enter = ["Load State StateBattleReplay False", "[UI_LOG] PageBattleLoading.prefab IsShow:True",
             "[UI_LOG] PageBattleLoading.prefab:Active", "LoadSceneAsync: caveV2"]
    closed = ["[UI_LOG] PageBattleLoading.prefab:DisActive", "[UI_LOG] PageBattleLoading.prefab:Destory"]
    stale = ["ON BATTLE END PUSH", "ON BATTLE RESULT PUSH",
             "upload sdk battle player "+original_config["player_name"]+" SubChannelId:1 Result:Win"]
    lobby = ["Load State StateLobby False", "LoadSceneAsync: LobbyMain"]
    loading = {"state": "StateBattleReplay", "replay": True, "ready": False}
    playing = dict(loading, ready=True)
    exited = {"state": "StateLobby"}
    scenarios = {
        "log_only": [(enter, None), (closed, None), (stale, None), (lobby, None)],
        "already_playing": [([], playing), ([], loading), ([], playing), (stale, exited)],
        "direct_first": [([], loading), ([], playing), (enter+closed, playing), (stale, exited), (lobby, exited)],
        "log_first": [(enter+closed, loading), (closed, playing), (stale, playing), (lobby, exited)],
        "second_visit": [(enter, loading), (closed, playing), (lobby, exited)]*2,
    }
    results = []
    for route, sequence in scenarios.items():
        config = copy.deepcopy(original_config)
        config.update(battle_shuffle=False, poll_interval_sec=.01, crossfade_ms=0)
        done = threading.Event()
        frames = iter(sequence)
        samples = queue.Queue()
        seen = []

        class ReplayTailer:
            def poll(self):
                frame = next(frames, None)
                if frame is None:
                    done.set()
                    return []
                lines, data = frame
                samples.put(data)
                return [("Test", log_path, line) for line in lines]

        class ReplaySource:
            def __init__(self, cfg, notify):
                self.game_root = Path(app_root)
                self.sessions = OfflineSessionDetector()

            def poll(self, now=None):
                try:
                    data = samples.get_nowait()
                except queue.Empty:
                    return []
                return self.sessions.update(data) if data else []

            def close(self):
                pass

        extension.StateSource = ReplaySource
        monitor = core.LogBgmMonitor(config, on_event=lambda event: seen.append((event.state, monitor.detected_mode)),
                                     dry_run=False, base_dir=Path(app_root)/"profile")
        monitor.tailer = ReplayTailer()
        before = len(play_calls)
        monitor.start()
        try:
            assert done.wait(3), "Replay worker stalled"
            calls = play_calls[before:]
            visits = 2 if route == "second_visit" else 1
            expected = (["IN_GAME", "LOBBY"] if route == "already_playing" else ["LOADING", "IN_GAME", "LOBBY"])*visits
            assert [c[0] for c in calls] == expected, (route, calls)
            assert [c[4] for c in calls if c[0] == "IN_GAME"] == config["tracks"]["IN_GAME"]["files"][:visits]
            assert all(c[2] for c in calls), "Replay mixer failed to start"
            assert seen == [(state, None if state == "LOBBY" else "replay") for state in expected], (route, seen)
            results.append({"route": route, "battle_songs": visits, "no_result_music": True, "returns_to_lobby": True})
        finally:
            monitor.stop()
    return results


def check_training(core, extension, original_config, app_root, play_calls):
    results = []
    for route in ("loading_page", "already_in_training"):
        config = copy.deepcopy(original_config)
        # Use a known playable test song for the return-to-lobby assertion;
        # local development profiles may still point to moved lobby files.
        config["tracks"]["LOBBY"]["files"] = config["tracks"]["IN_GAME"]["files"][:1]
        config["crossfade_ms"] = 0
        config["poll_interval_sec"] = .01
        events = []
        finished = threading.Event()
        started = time.monotonic()
        step = [0]
        log_path = Path(app_root)/"diagnostics"/"test-training.txt"

        class TrainingTailer:
            def poll(self):
                elapsed = time.monotonic()-started
                if route == "loading_page":
                    if step[0] == 0:
                        step[0] = 1
                        lines = ["Load State TrainingV2.StateBattleTrainingV2 False",
                                 "[UI_LOG] PageBattleLoading.prefab IsShow:True",
                                 "LoadSceneAsync: trainingV2",
                                 "[UI_LOG] PageBattleLoading.prefab:DisActive",
                                 "[UI_LOG] PageBattleLoading.prefab:Destory"]
                        return [("Test", log_path, line) for line in lines]
                    if step[0] == 1 and elapsed > .04:
                        step[0] = 2
                        return [("Test", log_path, "[UI_LOG] PageBattleLoading.prefab:DisActive")]
                    if step[0] == 2 and elapsed > .12:
                        step[0] = 3
                        return [("Test", log_path, "Load State StateLobby False")]
                if elapsed > .20:
                    finished.set()
                return []
            def reset(self):
                pass

        class TrainingSource:
            def __init__(self, cfg, notify):
                self.game_root = Path(app_root)
                self.stage = 0
            def poll(self, now=None):
                if route == "already_in_training":
                    if self.stage == 0:
                        self.stage = 1
                        return [{"event": "training_started"}]
                    if self.stage == 1 and time.monotonic()-started > .04:
                        self.stage = 2
                        return [{"event": "training_started"}]
                    if self.stage == 2 and time.monotonic()-started > .12:
                        self.stage = 3
                        return [{"event": "training_exited", "state": "StateLobby"}]
                return []
            def close(self):
                pass

        extension.StateSource = TrainingSource
        monitor = core.LogBgmMonitor(config, on_event=events.append, dry_run=False, base_dir=Path(app_root)/"profile")
        monitor.tailer = TrainingTailer()
        before = len(play_calls)
        monitor.start()
        try:
            assert finished.wait(3), "Training playback checks did not finish"
            calls = play_calls[before:]
            assert len([c for c in calls if c[0] == "IN_GAME"]) == 1, calls
            assert not any(c[0] in ("RESULT_WIN", "RESULT_LOSE") for c in calls), calls
            assert any(c[0] == "LOBBY" for c in calls), calls
            assert any(e.state == "LOBBY" for e in events)
            assert any(e.state == "IN_GAME" for e in events)
            results.append({"route": route, "battle_music_started": True, "no_match_start_needed": True,
                            "no_restart_on_reset": True, "no_result_music": True, "returns_to_lobby": True})
        finally:
            monitor.stop()
    return results
