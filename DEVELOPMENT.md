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
.\.venv\Scripts\python.exe single_exe_checks.py
```

`Build.ps1` 建立獨立的 `.venv`，從固定版本的 `requirements-build.txt` 安裝開源依賴，再以 PyInstaller 建立單一執行檔。可用 `-Python 'C:\Python312\python.exe'` 指定建立環境的 Python。音樂測試使用自行產生的靜音 WAV、MP3 與 OGG，不需要舊播放器或個人音樂。

`--inspect` 將執行檔、版本與 bundled runtime 資訊寫入 `diagnostics/runtime.json`。測試使用獨立設定及靜音輸出。

發佈時更新 `VERSION`、提交來源，再執行 `.\Package.ps1`，將產物上傳至對應的 `vX.Y.Z` 正式 GitHub Release，並設為最新正式版。若上一版仍在等待安裝或驗證，可用 `-OutputDirectory .artifacts\releases\vX.Y.Z` 避免覆蓋同名檔案。

- `StarwardPlayer.exe`：使用者下載的單檔程式，內含 Python runtime、音訊引擎、更新元件、Steam 啟動器及授權文字。來源、測試、診斷程式及安裝腳本留在 Git 儲存庫。
- `StarwardPlayer-vX.Y.Z-win-x64.zip`：僅供自動更新使用的相容包，保留舊更新元件要求的輔助程式、版本資訊及 3 個 Python 檔案。新程式只安裝主 EXE，不依賴這些外部檔案。
- `SHA256SUMS.txt`：EXE 與相容更新 ZIP 的 SHA-256 檢查碼。

自動更新元件使用相容包，但新版只安裝主程式。程式啟動後，已知的舊版外部支援檔案會移至 `profile/maintenance` 備份，保留音樂、設定與自訂檔案。Git checkout 不執行這項整理。執行元件從 EXE 的暫存解壓位置載入；設定、正常執行紀錄及 OBS 文字位於 `profile`。授權可透過「偏好設定 → 授權資訊」匯出閱讀。

從 v0.3.8 起，更新元件驗證套件後透過 Windows `File.Replace` 置換主程式，在同一個更新目錄的 `rollback-*` 保留舊檔。Steam 啟動程序可繼續使用舊映像。播放器收到 `closing` 才儲存並關閉，更新元件只等待播放器的 PID。重新啟動時會驗證原有遊戲程序與建立時間，在相同對戰中沿用原曲。舊版內建的更新元件仍採用舊版安裝流程。

升級時保留已存在的 `StarwardWithBGM.exe` 相容入口，避免破壞直接指向它的舊 Steam 設定；全新下載不需要這個外部檔案。

`StarwardPlayer.exe --launch-game <game.exe> [arguments]` 使用內附啟動器啟動遊戲，再啟動同一個 EXE 的播放器模式。這個模式不取得播放器的單一執行個體鎖；兩者透過獨立的程序與程序建立時間／具名事件協調生命週期。

Steam 提供的遊戲執行路徑可位於任意資料夾；啟動器會記錄經驗證的遊戲程序及路徑，播放器據此同步紀錄來源。`steam_setup.py` 以目前執行檔位置產生可複製的完整 Steam 啟動指令。

應用程式圖示位於 `assets`，包含 Q版 Sky Saber 主圖、多尺寸 ICO 與 Tk 使用的 64px PNG；參考來源與生成 prompt 一併記錄於該資料夾。

## 程式結構

| 檔案 | 用途 |
| --- | --- |
| `bootstrap.py`、`app_paths.py` | 獨立啟動與程式資料位置 |
| `player_core.py` | 自行實作的音訊、設定、播放清單與遊戲紀錄引擎 |
| `sound_library.py`、`modern_ui.py` | Sound 資料夾掃描、歌曲整理與深色繁體中文介面 |
| `player_extension.py` | 播放執行緒、操作指令與遊戲事件整合 |
| `automatic_flow.py`、`battle_music.py`、`offline_flow.py` | 對戰流程、選曲、訓練場與回放 |
| `state_source.py`、`outcome_observer.py`、`runtime_inspector.py` | 唯讀遊戲狀態偵測 |
| `GameLauncher.cs`、`game_lifecycle.py` | 遊戲啟動與關閉連動 |
| `LaunchStarward.bat` | 相對 Steam 啟動路徑，啟動後立即結束命令視窗 |
| `update_service.py`、`UpdateHelper.cs` | GitHub 更新、驗證、備份與還原 |

第三方元件資訊見 `THIRD_PARTY_NOTICES.txt` 與發行包中的 `BUNDLED-LICENSES.txt`。專案早期版本曾作為 NEW-SWplayer 擴充；歷史作者資訊保留於 `NOTICE.txt`。


## 音樂資料夾

音樂以 EXE 旁的 `Sound` 資料夾為唯一來源。`rank` 對應 BAN 階段，`battle` 對應對戰、訓練與回放；`matching`、`prepare` 為選用階段。UI 與音訊執行緒定期掃描，只有內容變更才更新清單，不會因此重啟當場歌曲或重設無關的隨機袋。設定只儲存循環與隨機偏好，沒有匯入檔案列表；首次升級會備份舊設定並整理歌曲，外部或共用檔案使用複製。

回放使用 `StateBattleReplay`，沒有一般對戰的 `ON GAME START`。播放器會檢查回放是否已開始及載入畫面是否已關閉，也可從進入回放及關閉載入畫面的紀錄切換配樂。兩種來源共用一次選曲，回放不觸發線上對戰的勝敗音樂。

## 即時勝敗與遊戲更新

`runtime_inspector.py` 依實際載入的 `GameAssembly.dll` SHA-256 選用已驗證的原生資料表位置，支援原先版本及 Steam 3.4.0。未識別的版本保留一般結算通知。新增版本前，需先驗證該版本的資料表與實際對戰結果。

`outcome_observer.py` 在連線時依類別和欄位名稱取得位置，檢查型別、靜態屬性與範圍。對戰期間連續兩次讀到相同的勝負判定後，依本機隊伍選曲。已播放的結果不會因為收到較晚的結算通知或重新掃描音樂資料夾而重播。訓練場不觸發勝敗音樂。
