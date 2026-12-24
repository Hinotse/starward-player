"""Background GitHub Releases checks and handoff to the standalone updater."""

import json
import os
from pathlib import Path
import queue
import re
import shutil
import subprocess
import sys
import threading
from support_paths import bundle_root


REPOSITORY = "Hinotse/starward-player"
RELEASES_URL = f"https://github.com/{REPOSITORY}/releases/latest"


def job_id():
    return os.urandom(16).hex()


def version_tuple(value):
    match = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", value.strip())
    if not match:
        raise ValueError("Invalid stable release version")
    return tuple(map(int, match.groups()))


def current_version(root):
    candidates = [Path(root)/"VERSION"]
    if getattr(sys, "frozen", False):
        candidates.insert(0, Path(sys._MEIPASS)/"VERSION")
    for path in candidates:
        try:
            value = path.read_text(encoding="utf-8-sig").strip()
            version_tuple(value)
            return value
        except (OSError, ValueError):
            continue
    return "0.0.0"


ERRORS = {
    "network_error": "無法連線至 GitHub，請稍後再試。",
    "invalid_release": "此發佈的更新資訊無效，請查看 GitHub 發佈頁面。",
    "missing_assets": "此發佈尚未提供完整的 Windows 更新檔案。",
    "invalid_package": "更新套件不完整或格式不符，已取消安裝。",
    "checksum_mismatch": "更新檔案驗證失敗，已取消安裝。請重新下載。",
    "not_installed": "請使用 GitHub 發佈的 StarwardPlayer.exe。",
    "player_running": "更新已安裝，請重新開啟播放器。遊戲可繼續執行。",
    "restart_failed": "更新已安裝，請手動開啟播放器。遊戲可繼續執行。",
    "update_in_progress": "更新正在進行中，請稍候。",
    "already_current": "此版本已安裝，無須再次更新。",
    "install_failed": "無法安裝更新，請確認播放器資料夾可寫入後再試。",
    "helper_missing": "找不到更新元件，請從 GitHub 下載完整安裝包。",
}


class UpdateError(Exception):
    def __init__(self, code):
        self.code = code
        super().__init__(ERRORS.get(code, ERRORS["install_failed"]))


class UpdateService:
    def __init__(self, root, profile):
        self.root = Path(root).resolve()
        self.profile = Path(profile)
        self.version = current_version(self.root)
        self.helper = bundle_root()/"StarwardPlayer.Updater.exe" if getattr(sys, "frozen", False) else self.root/"StarwardPlayer.Updater.exe"
        self.installed = not (self.root/".git").exists() and ((self.root/"VERSION").is_file() or getattr(sys, "frozen", False)) and any((self.root/name).is_file() for name in (
            "StarwardPlayer.exe", "NEW_SWplayer.exe"))
        self.state = "idle"
        self.error = ""
        self.release = None
        self.prepared = None
        self.worker = None
        self.pending = queue.Queue()
        self.apply_process = None
        self.last_result = self._read_result()

    def _read_result(self):
        try:
            value = json.loads((self.profile/"update-status.json").read_text(encoding="utf-8-sig"))
            return value if isinstance(value, dict) else {}
        except (OSError, ValueError):
            return {}

    def _call(self, *arguments, timeout=100):
        if not self.helper.is_file():
            raise UpdateError("helper_missing")
        folder = self.profile/"updates"
        folder.mkdir(parents=True, exist_ok=True)
        output = folder/("response-"+job_id()+".json")
        try:
            result = subprocess.run([str(self.helper), *map(str, arguments), "--output", str(output)],
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=timeout)
            payload = json.loads(output.read_text(encoding="utf-8-sig"))
            if result.returncode or payload.get("status") == "error":
                raise UpdateError(payload.get("code", "network_error"))
            return payload
        finally:
            if output.exists():
                output.unlink()

    def _start(self, state, operation):
        if self.state in ("checking", "downloading", "scheduling", "scheduled", "installing"):
            return False
        self.state = state
        self.error = ""

        def run():
            try:
                self.pending.put(operation())
            except UpdateError as error:
                self.pending.put(("error", error.code))
            except Exception:
                self.pending.put(("error", "network_error" if state == "checking" else "install_failed"))

        self.worker = threading.Thread(target=run, daemon=True, name="player-updates")
        self.worker.start()
        return True

    def check(self):
        def operation():
            release = self._call("--check")
            if release.get("repository") != REPOSITORY:
                raise UpdateError("invalid_release")
            state = "available" if version_tuple(release["version"]) > version_tuple(self.version) else "current"
            return state, release
        return self._start("checking", operation)

    def download(self):
        if self.state != "available" or not self.release:
            return False
        if not self.installed:
            self.state, self.error = "error", "not_installed"
            return False

        def operation():
            if self._call("--status", "--target", self.root).get("update_running"):
                return "scheduled", None
            folder = self.profile/"updates"
            folder.mkdir(parents=True, exist_ok=True)
            metadata = folder/("release-"+job_id()+".json")
            metadata.write_text(json.dumps(self.release, ensure_ascii=False), encoding="utf-8")
            try:
                return "ready", self._call("--download", "--release", metadata, "--target", self.root, timeout=240)
            finally:
                metadata.unlink(missing_ok=True)
        return self._start("downloading", operation)

    def install(self, game_pid=None, resume=None):
        if self.state != "ready" or not self.prepared or not self.installed:
            return False

        def operation():
            status = self._call("--status", "--target", self.root)
            if status.get("update_running"):
                return "scheduled", None
            plan = dict(self.prepared, restart=True)
            if game_pid:
                plan["game_pid"] = int(game_pid)
                if resume:
                    plan["resume_battle"] = resume
            job = Path(plan["job"]).resolve()
            job.relative_to((self.root/"profile"/"updates").resolve())
            plan_path = job/"install-plan.json"
            plan_path.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
            helper_copy = job/"StarwardPlayer.Updater.exe"
            shutil.copy2(self.helper, helper_copy)
            (self.profile/"update-status.json").write_text(json.dumps({"status": "starting"}), encoding="utf-8")
            self.apply_process = subprocess.Popen(
                [str(helper_copy), "--apply", "--plan", str(plan_path), "--parent-pid", str(os.getpid())],
                cwd=str(self.root), env=dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1"),
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            # Keep the UI alive until the helper verifies and swaps the EXE.
            return "scheduled", None
        return self._start("scheduling", operation)

    def poll(self):
        """Apply worker results on the UI thread; return whether the view changed."""
        changed = False
        while True:
            try:
                state, value = self.pending.get_nowait()
            except queue.Empty:
                break
            self.state = state
            if state in ("available", "current"):
                self.release, self.prepared = value, None
            elif state == "ready":
                self.prepared = value
            elif state == "error":
                self.error = value
            changed = True
        if self.state == "scheduled":
            result = self._read_result()
            if result.get("status") == "closing":
                self.state, changed = "installing", True
            elif result.get("status") == "error":
                self.state, self.error, changed = "error", result.get("code", "install_failed"), True
            elif self.apply_process and self.apply_process.poll() is not None:
                self.state, self.error, changed = "error", "install_failed", True
        return changed
