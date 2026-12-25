# Starward Player

星之翼的自訂配樂播放器，提供深色介面與台灣繁體中文。支援 Windows 10/11 x64，**可獨立執行，無須另外安裝 Python**。

## 1. 下載程式

1. [下載 StarwardPlayer.exe](https://github.com/Hinotse/starward-player/releases/latest/download/StarwardPlayer.exe)，不用解壓縮或安裝。
2. 放在任何可寫入的資料夾，例如文件中的 `StarwardPlayer` 資料夾；不需要放進遊戲資料夾。

## 2. 放入自己的音樂

1. 開啟 `StarwardPlayer.exe`。
2. 在「偏好設定」選擇包含 `XZYPlay.exe` 的 **`StarWings`** 資料夾，填入遊戲內名稱並儲存。
3. 將 **MP3、OGG 或 WAV** 直接放入 EXE 旁的 `Sound` 子資料夾，不需要在程式內匯入：

```text
Sound/
├─ lobby/       大廳
├─ battle/      對戰、訓練場與對戰回放
├─ loading/     載入
├─ win/         勝利
├─ lose/        敗北
├─ rank/        排位禁用／選角
├─ matching/    配對中（選用）
└─ prepare/     確認對戰（選用）
```

4. 確認音量不為 0，並勾選「啟動播放器時自動監聽」。建議關閉遊戲內的 BGM，避免音樂重疊。

程式會自動建立這些資料夾並偵測歌曲變更。可在「音樂資料夾」開啟對應位置或重新掃描；對戰每場隨機選一首，關閉隨機選曲則依檔名順序播放。

觀看對戰回放時，載入完成後會從 `Sound/battle` 選一首歌。暫停、快轉或倒帶不會重新選曲，離開回放後會切回大廳配樂。

左下角「即時勝敗」顯示「已連線」時，對戰中任一隊的戰力歸零並判定勝負後，就會播放 `win` 或 `lose` 的音樂。若遊戲更新後顯示「一般偵測模式」，會等到結算通知才播放，請到「軟體更新」檢查新版。

首次開啟會自動產生 `Sound`、`profile` 及供 Steam 使用的 `LaunchStarward.bat`。升級時會整理既有歌曲並備份原設定。所需執行元件已包含在 EXE 內。

找不到遊戲資料夾時：Steam → 星之翼 → 內容 → 已安裝檔案 → 瀏覽。

## 3. 設定 Steam 啟動選項

1. 在播放器左側選擇 **「Steam 啟動」**。
2. 按 **「複製啟動選項」**，程式會自動帶入目前 EXE 的完整路徑。
3. Steam → 星之翼 → 內容 → 一般 → **啟動選項**，貼上整行指令。

之後從 **Steam 按「開始遊戲」**，遊戲與播放器會一起啟動，遊戲結束後播放器自動關閉。此方式不會開啟命令提示字元。

移動 EXE 後，請重新按「複製啟動選項」並更新 Steam；不需要手動修改路徑。

## 更新與保留設定

在播放器的「軟體更新」檢查、下載及安裝新版。從 v0.3.8 起，更新只會重新啟動播放器，音樂會短暫中斷。遊戲可以繼續執行，音樂、偏好設定及 Steam 啟動選項都會保留。

請保留自己的音樂檔案與程式旁的 **`profile`** 資料夾。軟體不附音樂。

[開發與測試說明](https://github.com/Hinotse/starward-player/blob/main/DEVELOPMENT.md)
