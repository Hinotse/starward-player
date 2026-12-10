# Starward Player

Starward（星之翼）的 Windows 配樂播放器介面與即時勝敗擴充功能。採用深色介面與**台灣繁體中文**。

在遊戲回報最後一次擊倒、隊伍剩餘分數歸零時，選擇正確的勝利或敗北配樂；後續的一般結算通知不會重新播放同一段音樂。

## 下載 Windows 版本

前往 [GitHub Releases](https://github.com/Hinotse/starward-player/releases/latest) 下載 `StarwardPlayer-v…-win-x64.zip`，完整解壓縮後依 `INSTALL.txt` 安裝，不需要自行建置。

下載包仍需要另外取得的 NEW-SWplayer Ver1.3 原始程式與 runtime。每次發佈另附 `SHA256SUMS.txt`，ZIP 內的 `release-manifest.json` 記錄版本、來源提交及各檔案指紋。

## 功能

- 播放總覽、分階段播放清單與偏好設定。
- 大廳、配對、確認、禁用與選角、載入、對戰、勝利與敗北配樂。
- 歌曲與資料夾匯入、檔案拖曳、試聽、暫停、下一首、音量與循環播放。
- 對戰播放清單提供「隨機選曲」：每場只挑選一首，同一輪先播放完所有歌曲再重抽；關閉後依清單順序選曲。
- 即時勝敗偵測與後續重複通知過濾。
- 訓練場會自動使用「對戰中」播放清單，亦支援進入訓練後才開啟播放器。
- OBS 曲名與播放狀態文字輸出。
- 自動開始監聽，依遊戲事件自動適應排位、休閒與自訂對戰，無須手動選擇模式。
- 隨遊戲啟動播放器，遊戲關閉時儲存設定並自動結束播放器。
- 從 GitHub Releases 自動檢查新版，在「軟體更新」下載並安裝，保留音樂與設定。
- 介面不提供迷你播放器。

## 必要條件

- Windows x64。
- 已安裝 **NEW-SWplayer Ver1.3**，保留原始 EXE、`_internal` 與音樂檔案。
- 建置使用 Windows 內建的 .NET Framework C# 編譯器；執行時使用既有播放器的 Python 3.11 runtime。

本專案是自行撰寫的啟動器、介面與擴充程式，**不是 NEW-SWplayer 原始程式碼的分支**。原播放器、其 runtime、遊戲檔案與音樂皆未包含在此儲存庫。

原播放器下載與作者資訊：[星の翼 BGMチェンジャー](https://starward-unofficial-tools.nasuchan0417.chatgpt.site/bgm)。

## 建置與安裝

在此資料夾開啟 PowerShell：

```powershell
.\Build.ps1
.\Install.ps1 -Destination 'C:\Games\StarWings\NEW_SWplayer'
```

請將安裝位置改為自己的 NEW-SWplayer 資料夾，並先關閉遊戲與播放器。安裝程式會備份原有程式、保留播放清單，並將原始封裝程式另存為 `NEW_SWplayer.original.exe`。

安裝後仍使用原路徑的 `NEW_SWplayer.exe`，現有捷徑與遊戲啟動器可繼續使用。獨立建置的啟動器名稱為 `StarwardPlayer.exe`。

需要還原時，關閉遊戲與播放器，並執行備份資料夾中的 `Restore.ps1`。

### 與 Steam 遊戲一起啟動與關閉

在 Steam 的 Starward「內容 → 一般 → 啟動選項」填入下列內容，並替換為實際安裝路徑：

```text
"C:\Games\StarWings\NEW_SWplayer\StarwardWithBGM.exe" %command%
```

之後從 Steam 啟動遊戲，播放器便會一起開啟；遊戲結束後，播放器會儲存設定並自動關閉。若播放器原本已開啟，也會連接到這次遊戲，不會另開一個播放器。原本已使用此啟動器的安裝會直接套用新版行為。

直接手動開啟播放器仍可在遊戲啟動前編輯播放清單。這項整合不需要 Windows 開機常駐程式。

## 相容性

目前的即時偵測針對已檢查的 Starward Steam Windows x64 版本。啟動時會檢查 `GameAssembly.dll` 指紋及必要欄位配置；遊戲更新後若不相容，會使用原本的遊戲紀錄偵測。

偵測僅使用程序查詢與記憶體讀取權限，不注入遊戲程式碼、不寫入遊戲記憶體，也不修改遊戲檔案。這不代表遊戲官方對此擴充功能的背書或許可。

音樂本身的開頭空白會保留。

「隨機選曲」預設開啟，可在「播放清單 → 對戰中」切換。每場只自動選曲一次，歌曲不會在同一場結束時自動換歌；開啟「循環播放」會重複該場選中的歌曲。勝利與敗北配樂仍會在結算時立即接手。

訓練場每次進入時同樣選取一首對戰配樂；重設訓練不會重新抽歌，也不會因練習擊倒而播放勝敗配樂。離開訓練場後回到大廳配樂。

## 軟體更新

從 v0.2.0 開始，播放器預設在啟動後於背景檢查此儲存庫的最新正式 GitHub Release；可在「軟體更新」關閉自動檢查，也可隨時手動檢查。檢查失敗不會中斷播放。預覽與測試模式不會自動連線。

找到新版本後，按「下載更新」，待下載與 SHA-256 驗證完成後再按「安裝更新」。遊戲未執行時，播放器會儲存設定、關閉、安裝並重新開啟；遊戲執行中則排定在遊戲結束後安裝，並維持關閉。下載與安裝都由使用者按鈕觸發，不會在背景自行覆蓋程式。

更新只替換本專案的啟動器與支援程式，保留 `profile`、音樂、原始播放器、runtime 與本機路徑設定。安裝前會建立 `Backup-before-update-*` 備份，複製失敗時會嘗試還原；結果記錄於 `profile/update-status.json`。更新必須使用已透過 `Install.ps1` 安裝的版本，來源 checkout 只能檢查新版。

發佈新版時，請增加 `VERSION`，在乾淨的提交執行 `.\Package.ps1`，建立對應的 `vX.Y.Z` 正式 GitHub Release，並同時上傳 `StarwardPlayer-vX.Y.Z-win-x64.zip` 與 `SHA256SUMS.txt`。將該 Release 設為最新正式版後，現有播放器便可偵測。預發行版不會被自動選中。

## 開發與測試

純邏輯測試需要 Windows 上的 Python 3.11 或更新版本：

```powershell
python -m unittest discover -s . -p 'test_*.py' -v
```

使用既有安裝進行整合測試：

```powershell
Copy-Item original-player.example.txt original-player.txt
# 編輯 original-player.txt，填入既有播放器的資料夾。
# 若該資料夾已安裝此擴充功能，也需設定 original-archive.txt：
Copy-Item original-archive.example.txt original-archive.txt
.\StarwardPlayer.Diagnostics.exe --self-test
.\StarwardPlayer.Diagnostics.exe --check-ui
```

請先在既有播放器設定可播放的對戰、勝利與敗北歌曲。`--self-test` 透過實際播放器引擎與靜音輸出，檢查勝利、敗北、重複通知過濾與一般偵測備援。`--check-ui` 使用獨立測試設定，檢查介面、播放控制、播放清單與 OBS 輸出。

一般使用者建議直接使用安裝流程，由安裝程式產生本機路徑設定。

發佈維護者可在乾淨的來源提交執行 `.\Package.ps1`，依 `VERSION` 建置 ZIP 與 SHA-256 檢查碼；產物位於 `.artifacts/releases/`。

## 程式結構

| 檔案 | 用途 |
| --- | --- |
| `Host.cs` | 使用既有 runtime 的 Windows 啟動器 |
| `GameLauncher.cs` | 隨遊戲啟動播放器、轉送遊戲參數與結束通知 |
| `game_lifecycle.py` | 遊戲程序生命週期與正常關閉處理 |
| `update_service.py` | 背景檢查 GitHub Releases、下載與更新排程 |
| `UpdateHelper.cs` | 更新驗證、遊戲結束後安裝、備份與還原 |
| `bootstrap.py` | 載入原播放器並啟用新介面 |
| `modern_ui.py` | 深色台灣繁體中文介面 |
| `player_extension.py` | 播放執行緒、控制指令與即時結果整合 |
| `automatic_flow.py` | 自動辨識對戰流程與遊戲模式 |
| `training_flow.py` | 訓練場載入完成、進入與離開偵測 |
| `state_source.py` | 連接遊戲程序與讀取結果 |
| `outcome_observer.py` | 結果判斷及獨立觀察工具 |
| `runtime_inspector.py` | 唯讀 runtime 資訊讀取 |
| `result_gate.py` | 防止同場結算重複播放 |

`runtime_inspector.py` 的選用反組譯命令需要 `pefile` 和 `capstone`；一般播放與其他測試不需要這兩個套件。

`python launcher_checks.py` 會使用獨立、短暫的測試程式檢查啟動與關閉、既有播放器重用、避免重複程序，以及遊戲參數的正確轉送，不會啟動真正的遊戲。

## English overview

Starward Player is a Windows music-player extension with a dark Traditional Chinese (Taiwan) UI and earlier victory/defeat playback. It requires a separately obtained NEW-SWplayer Ver1.3 installation. This repository contains newly written extension source only; it does not redistribute the original player, its runtime, game assets, or music. Build with `Build.ps1`, then install with `Install.ps1 -Destination <existing-player-folder>`.
