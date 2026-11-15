"""Battle song ordering; automatic selection happens once at match start."""


def choose_battle_track(monitor):
    tracks = monitor.playlists.get("IN_GAME", [])
    shuffle = bool(monitor.config.get("battle_shuffle", True))
    signature = (shuffle, tuple(str(track.path) for track in tracks))
    if getattr(monitor, "_battle_order_signature", None) != signature:
        monitor._battle_order_signature = signature
        monitor._battle_order_index = 0
    if not tracks:
        return None
    if shuffle:
        # Retain the engine's shuffle bag: exhaust every song before refilling.
        return monitor.playlist_manager.choose("IN_GAME")
    index = monitor._battle_order_index % len(tracks)
    monitor._battle_order_index = index+1
    return tracks[index]
