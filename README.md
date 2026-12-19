# blender-character-decision-loop

讓 AI 代理在 Blender 做出風格化角色（頭部或穿衣全身），再依參考圖一輪一輪量測、打燈、放大對照並修正的技能。支援 Claude Code、Codex、Gemini CLI 等可讀 `SKILL.md` 的工具。

![全身：上排參考，下排模型](docs/media/body.jpg)

![頭部：上排參考，下排模型](docs/media/head.jpg)

上排是參考圖，下排是 Blender 模型。角色是虛構的成年人。旋轉對照影片：[頭部](docs/media/head.mp4)、[全身](docs/media/body.mp4)。

## 在對話中查看進度

代理會分階段展示生成提示詞、參考圖、Blender 截圖或背景算圖、每輪修正前後與評分。Codex 桌面會收到影片、播放連結與實際抽幀拼圖。若無法內嵌播放，可從拼圖下方開啟原檔。缺少影片或評分時會說明原因。新專案會在各主體的 `.work/prompts/` 留下成功取回的圖片與影片提示詞，僅存本機。

## 流程

1. 全身任務先用 **Nano Banana 3** 生成一張 2K 全身正面圖，等你確認造型。需要改稿時只重畫這張。確認後，代理依定稿製作頭部，再沿用同一張正面圖補齊全身其他角度。兩個階段各用 **Omni Flash 1.2** 產生 360° 環繞影片。只做頭部時可直接從頭部參考圖開始。
2. 從影片截出 45° 畫面，湊成 8 視圖；同時量出鏡頭角度、剪影與截面。
3. 在 Blender 先建含手腳的完整素體，保存 `body/base.blend`，確認八視圖後才分件製作衣服、鞋和配件。穿衣版另存 `body/body.blend`，可在 Outliner 切換集合，並以穿脫測試檢查換裝。
4. 從參考圖反推燈光，打燈算圖後才對照。另算一組灰模，分辨差異來自造型還是顏色。
5. 整體與各部位放大並排，由 **Gemini Decision 2** 逐項評分；代理看圖修正，再跑下一輪。
6. 全身模型保留靜態原檔，再建立骨架和可編輯的待機、點頭、揮手及屈膝動作。交付一支乾淨動作影片和一支可看見骨架的 Blender 視窗逐格錄影。

![下巴放大對照：參考、模型、疊上參考輪廓、灰模](docs/media/closeup-jaw.jpg)

本機並列安裝 `blender-hand-modeling` v2.2 後，新專案會接入雙手網格、甲床、甲緣和指骨，從 20 骨擴充至 58 骨。可用 `--hand-skill` 指定來源目錄。手部模組需另備，詳見 [五指建模、輕握與近拍](skills/blender-character-decision-loop/references/hands.md)。

在新版 `studio/` 執行 `python auto_motion.py "body/body.blend" --out body/motion-01`，可沿用相容骨架、自動修正屈膝衣襬、驗證靜態蒙皮 GLB，並在視窗幀號或選單錯位時重錄一次。以 `--check-only` 略過錄影。在具備 Pillow、NumPy 的專案環境從儲存庫根目錄執行 `python -B test/test_motion_auto.py`，可離線測試幀號、選單和重錄判斷。

詳細指令見 [全身綁骨與錄影](skills/blender-character-decision-loop/references/motion.md)。使用現有模型做測試不需要呼叫 Gemini。錄影預設 8 秒、24 fps、無聲，另有模型、接地量測與成片抽幀圖。視窗錄影需要可用的 Blender 桌面環境。

## 安裝

```sh
git clone https://github.com/stevenke1981/blender-character-decision-loop.git
cd blender-character-decision-loop
python install.py ~/.claude/skills      # Codex 等工具改成自己的技能資料夾
```

之後直接說「用 8 視圖做一個 Blender 全身角色，並用 Decision 2 修正」，或以 `/blender-character-decision-loop` 指定。

需要 Blender 5.x（建議有 GPU）、Node 22.15+、Python 3.10+、bash、ffmpeg、ffprobe，以及環境變數 `GEMINI_API_KEY` 或 `GOOGLE_API_KEY`。產生參考圖、影片與評審都會計費，參考圖與算圖會送到 Google。

## 範例的分數

Decision 2 分數是 0–4。同一張圖跟自己比約 3.7，這才是實際滿分；「拿錯角度」是同一角色但角度不同的對照組。

| | 模型 | 同一張圖 | 拿錯角度 | 剪影 IoU |
|---|---|---|---|---|
| 頭部整體（第 13 輪） | 2.47 | 3.65 | 2.45 | 0.972 |
| 頭部輪廓 | 2.56 | 3.70 | 2.38 | |
| 全身整體（第 3 輪） | 2.88 | 3.71 | 2.81 | 0.925 |
| 全身輪廓 | 2.96 | 3.79 | 1.47 | |

**整體總分只略高於「拿錯角度」，不要單看它。** 修正時看放大對照圖、各部位分數與 IoU。模型認得出是同一個角色，細節仍有看得出的差異。

## 已知限制

- 範本是成人、塊狀短髮、短袖上衣、長褲、包鞋。裙子、長髮、鬍子、配件要另外寫建模程式。
- 全身最弱的是鞋帶（0.84）、拇指（1.13）與褲子皺褶（1.49）；頭部最弱的是耳垂（1.61）與鼻孔（1.69）。
- 原始範例沒有骨架或重新拓樸。新增的測試骨架支援範本體型，可選配獨立指骨，未附手指 IK 控制器與臉部綁定。頭部約 56 萬個三角面，全身約 119 萬個，適合靜態展示或當雕刻底稿。
- GLB 不含燈光，換檢視器後陰影會不同。
- 換角色要重新描點，`params.json` 是範例角色的數值。清單：[頭部](skills/blender-character-decision-loop/references/new-head.md)、[全身](skills/blender-character-decision-loop/references/new-body.md)。
- 不要用在真人肖像。

## 開發

```sh
npm test      # 不需要 Blender 或金鑰
```

程式碼只有一份，在 `skills/blender-character-decision-loop/assets/project`。實測過程的教訓在 [lessons.md](skills/blender-character-decision-loop/references/lessons.md)。「45° 留作驗收」與「灰模對照」參考自 [anime-character-studio](https://github.com/ycwdjb599-hub/anime-character-studio)。
