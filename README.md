# Starward Player

星之翼的自訂配樂播放器，提供深色介面與台灣繁體中文。支援 Windows 10/11 x64，**可獨立執行，無須另外安裝 Python**。

## 1. 下載程式

1. [下載 StarwardPlayer.exe](https://github.com/Hinotse/starward-player/releases/latest/download/StarwardPlayer.exe)，不用解壓縮或安裝。
2. 在星之翼的 **`StarWings`** 資料夾內建立 **`StarwardPlayer`** 資料夾，把 EXE 放進去：

```text
StarWings\
├─ XZYPlay.exe
└─ StarwardPlayer\
   └─ StarwardPlayer.exe
```

找不到遊戲資料夾時：Steam → 星之翼 → 內容 → 已安裝檔案 → 瀏覽。

## 2. 加入自己的音樂

1. 開啟 `StarwardPlayer.exe`。
2. 在「偏好設定」選擇包含 `XZYPlay.exe` 的 **`StarWings`** 資料夾，填入遊戲內名稱並儲存。
3. 在「播放清單」為大廳、對戰、勝利、敗北等階段加入 **MP3、OGG 或 WAV**。
4. 確認音量不為 0，並勾選「啟動播放器時自動監聽」。建議關閉遊戲內的 BGM，避免音樂重疊。

首次開啟會自動產生 `profile` 資料夾及供 Steam 使用的 `LaunchStarward.bat`。所需的執行元件已包含在 EXE 內。

## 3. 設定 Steam 啟動選項

Steam → 星之翼 → 內容 → 一般 → **啟動選項**，貼上：

```text
".\StarwardPlayer\LaunchStarward.bat" %command%
```

之後從 **Steam 按「開始遊戲」**，播放器便會一起開啟並自動切換配樂；遊戲結束後，播放器也會關閉。命令提示字元視窗會在啟動後立即關閉。

也可讓 Steam 直接執行 EXE，將下列路徑替換為自己的位置：

```text
"C:\Games\StarWings\StarwardPlayer\StarwardPlayer.exe" --launch-game %command%
```

直接執行 EXE 的方式不會開啟命令提示字元。

## 更新與保留設定

在播放器的「軟體更新」檢查、下載及安裝新版。更新會保留音樂與播放清單；遊戲執行中會等到遊戲結束後安裝。

請保留自己的音樂檔案與程式旁的 **`profile`** 資料夾。軟體不附音樂。

[開發與測試說明](https://github.com/Hinotse/starward-player/blob/main/DEVELOPMENT.md)
