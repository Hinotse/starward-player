# 開發說明

請先從 GitHub 取得完整原始碼，再執行以下開發指令。一般使用者只需依 [README.md](README.md) 使用發行版。

## 開發與建置

建置需要 Windows x64、Python 3.12（含 Tk）與 .NET Framework C# 編譯器。一般使用者下載發行版即可，不需要安裝這些開發工具。

```powershell
.\Build.ps1
.\.venv\Scripts\python.exe -m unittest discover -s . -p 'test_*.py' -v
.\StarwardPlayer.Diagnostics.exe --self-test
.\StarwardPlayer.Diagnostics.exe --check-ui
.\.venv\Scripts\python.exe launcher_checks.py
.\.venv\Scripts\python.exe batch_launcher_checks.py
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
| `LaunchStarward.bat` | 相對 Steam 啟動路徑，啟動後立即結束命令視窗 |
| `update_service.py`、`UpdateHelper.cs` | GitHub 更新、驗證、備份與還原 |

第三方元件資訊見 `THIRD_PARTY_NOTICES.txt` 與發行包中的 `BUNDLED-LICENSES.txt`。專案早期版本曾作為 NEW-SWplayer 擴充；歷史作者資訊保留於 `NOTICE.txt`。

