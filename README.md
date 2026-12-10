# Starward Player

Starward（星之翼）的獨立 Windows 配樂播放器，採用深色介面與**台灣繁體中文**。

**v0.3.0 起完全獨立執行，不需要 NEW-SWplayer、其原始 EXE、`_internal` 或另外安裝 Python。** 音訊引擎、播放清單、設定處理、遊戲紀錄讀取與拖曳功能皆由本專案實作，執行檔內附獨立取得的 Python、Tcl/Tk 與 pygame-ce。

## 下載與啟動

前往 [GitHub Releases](https://github.com/Hinotse/starward-player/releases/latest)，下載 `StarwardPlayer-v…-win-x64.zip`，完整解壓縮至可寫入的資料夾，開啟 `StarwardPlayer.exe`。

第一次使用時，在「偏好設定」確認遊戲安裝資料夾；在「播放清單」加入自己的 MP3、OGG 或 WAV。程式不附音樂或遊戲資產。設定儲存在程式旁的 `profile`，適合攜帶整個資料夾使用。Windows 10/11 x64 支援。

## 功能

- 大廳、配對、確認、禁用與選角、載入、對戰、勝利及敗北播放清單。
- 唯讀遊戲狀態偵測：最後一次擊倒、隊伍剩餘分數歸零時，立即選擇正確勝敗配樂；後續結算通知不會重播。
- 訓練場自動使用對戰配樂，支援進入訓練後才啟動播放器；重設或練習擊倒不會換歌或播放勝敗配樂。
- 每場隨機選一首對戰歌曲，同一輪播放完所有歌曲再重抽；可改為依清單順序選曲。
- 檔案與資料夾匯入、原生檔案拖曳、試聽、暫停、下一首、音量、淡入及循環播放。
- 依遊戲事件適應排位、休閒與自訂對戰，無須手動選擇模式；不提供迷你播放器。
- OBS 曲名與狀態文字輸出至 `profile/obs`。
- Steam 啟動與關閉連動，以及 GitHub Releases 軟體更新。

v0.3.1 修正舊設定使用正規表示式作為紀錄檔名稱時無法自動播放的問題，並在播放器啟動時已處於大廳的情況下恢復大廳配樂。原有設定與播放清單不需重新建立。

## 從 v0.1／v0.2 升級

可在 v0.2 的「軟體更新」下載並安裝新版，或在完整解壓縮的新版資料夾中執行：

```powershell
.\Install.ps1 -Destination 'C:\SteamLibrary\steamapps\common\StarWings\NEW_SWplayer'
```

安裝前關閉遊戲與播放器。安裝程式保留現有 `profile`、音樂與設定，備份原有程式；既有的 `NEW_SWplayer.exe` 路徑與 Steam 啟動設定繼續有效。新版執行檔使用自己的 runtime，原播放器程式檔案不再參與執行。若尚無 `profile`，安裝程式可選擇性匯入舊設定檔。

`profile/new_swplayer_config.json` 保留既有檔名，確保播放清單相容。手動複製整個安裝時，也要保留音樂的實際檔案位置。

## 與 Steam 遊戲一起啟動與關閉

把播放器放在遊戲資料夾下的子資料夾，例如 `StarWings/StarwardPlayer`。在 Steam「內容 → 一般 → 啟動選項」填入，並替換為實際路徑：

```text
"C:\Games\StarWings\StarwardPlayer\StarwardWithBGM.exe" %command%
```

從 Steam 啟動遊戲時，播放器會一起開啟；遊戲結束後正常儲存設定並關閉。播放器原本已開啟時會重用既有視窗。既有 `NEW_SWplayer` 安裝的啟動選項無須調整。

## 軟體更新

「軟體更新」預設在啟動後於背景檢查最新的 GitHub 正式 Release，也可關閉自動檢查或手動檢查。下載與安裝由您按鈕觸發，網路失敗不影響配樂。

按「下載更新」，待 ZIP 與各檔案的 SHA-256 驗證完成後，再按「安裝更新」。遊戲未執行時，播放器會儲存、關閉、安裝並重新開啟；遊戲執行中則排定在遊戲與啟動器結束後安裝，並維持關閉。

更新保留音樂與 `profile`，安裝前建立 `Backup-before-update-*` 備份，複製失敗時嘗試還原。結果位於 `profile/update-status.json`。來源 Git checkout 不提供原地自動更新。

## 遊戲相容性

即時偵測會檢查 `GameAssembly.dll` 指紋與欄位配置；不相容的遊戲更新使用本專案的遊戲紀錄偵測。一般紀錄勝敗偵測需要在「偏好設定」填入正確的遊戲名稱。

偵測只查詢程序、讀取記憶體，不注入程式碼、不寫入遊戲記憶體或遊戲檔案。本專案非官方產品，沒有官方背書。歌曲本身的開頭空白會保留。

## 開發與建置

建置需要 Windows x64、Python 3.12（含 Tk）與 .NET Framework C# 編譯器。一般使用者下載發行版即可，不需要安裝這些開發工具。

```powershell
.\Build.ps1
.\.venv\Scripts\python.exe -m unittest discover -s . -p 'test_*.py' -v
.\StarwardPlayer.Diagnostics.exe --self-test
.\StarwardPlayer.Diagnostics.exe --check-ui
.\.venv\Scripts\python.exe launcher_checks.py
```

`Build.ps1` 建立獨立的 `.venv`，從固定版本的 `requirements-build.txt` 安裝開源依賴，再以 PyInstaller 建立單一執行檔。可用 `-Python 'C:\Python312\python.exe'` 指定建立環境的 Python。音樂測試使用自行產生的靜音 WAV、MP3 與 OGG，不需要舊播放器或個人音樂。

`--inspect` 將執行檔、版本與 bundled runtime 資訊寫入 `diagnostics/runtime.json`。測試使用獨立設定及靜音輸出。

發佈時更新 `VERSION`、提交來源，再執行 `.\Package.ps1`。將 `.artifacts/releases` 中的 ZIP 與 `SHA256SUMS.txt` 上傳至對應的 `vX.Y.Z` 正式 GitHub Release，並設為最新正式版。發行包採明確檔案清單，包含版本、來源提交、檔案指紋與第三方授權文字；不含個人設定、音樂、遊戲資料或原播放器。

## 程式結構

| 檔案 | 用途 |
| --- | --- |
| `bootstrap.py`、`app_paths.py` | 獨立啟動與程式資料位置 |
| `player_core.py` | 自行實作的音訊、設定、播放清單與遊戲紀錄引擎 |
| `native_drop.py`、`modern_ui.py` | 原生檔案拖曳與深色繁體中文介面 |
| `player_extension.py` | 播放執行緒、操作指令與遊戲事件整合 |
| `automatic_flow.py`、`battle_music.py`、`training_flow.py` | 對戰流程、選曲與訓練場 |
| `state_source.py`、`outcome_observer.py`、`runtime_inspector.py` | 唯讀遊戲狀態偵測 |
| `GameLauncher.cs`、`game_lifecycle.py` | 遊戲啟動與關閉連動 |
| `update_service.py`、`UpdateHelper.cs` | GitHub 更新、驗證、備份與還原 |

第三方元件資訊見 `THIRD_PARTY_NOTICES.txt` 與發行包中的 `BUNDLED-LICENSES.txt`。專案早期版本曾作為 NEW-SWplayer 擴充；歷史作者資訊保留於 `NOTICE.txt`。

## English

Starward Player v0.3.0 is a standalone Windows x64 custom music player. Its executable bundles its own independently obtained Python, Tcl/Tk and pygame-ce runtime; NEW-SWplayer and a system Python installation are not required. Extract the release and run `StarwardPlayer.exe`. Existing installations can upgrade while preserving their playlists, music paths and Steam integration.
