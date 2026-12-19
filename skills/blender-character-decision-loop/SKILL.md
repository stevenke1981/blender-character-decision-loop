---
name: blender-character-decision-loop
description: >
  Build a stylized Blender character. For full bodies, show one Nano Banana 3 full-body design and wait for the user's
  approval before generating more views or an Omni Flash 1.2 orbit. Use eight views, lighting fits, enlarged comparisons
  and Gemini Decision 2 scores to refine the model. Build and inspect a complete reusable base body before separate clothing.
  Use when the user wants a Blender head, bust or full-body character from generated references, an orbit video turned into
  a model, or a score-and-fix loop with Gemini Decision 2. 中文: Blender 頭部建模, 全身建模, 八視圖, 45 度參考圖, 360 環繞影片,
  抽幀建模, 五官放大對照, 打燈對照, Decision 2 評分修正. 全身綁骨、手指建模、拇指對掌、指甲、基本動作、Blender 視窗錄影交付。
  Rig the full body, animate a basic movement test and capture the Blender window. Do NOT use for real people's likenesses, props,
  existing orthographic sheets without Gemini (ortho-reference-blockout), sculpting advice, or one-click image-to-3D.
---

# Blender 角色建模：參考圖、環繞影片、打燈對照、Decision 2 修正迴圈

目標是做出各角度都像參考圖的 Blender 頭部或全身，並留下每一輪的分數與證據。程式負責量測、求燈光、算圖、評分；你負責看圖判斷差在哪裡，再改參數或建模程式。

成品：`.blend`、`.glb`、`compare.mp4`（參考與模型同步旋轉）、`rounds/NN/`（並排圖、放大對照、參數、分數）。

## 開始前

- **順序**：全身任務從第 0 階段開始。先讓使用者確認一張全身圖，再完成頭部建模與修正，再做完整素體，八視圖檢查通過後才製作可替換服裝。全身靜態修正完成後綁骨、做基本動作並錄影交付。定稿和參考圖照常展示指定服裝。只做頭部時，在 `studio/character.json` 設 `"head_only": true`，直接做 A、C、D、F，不產生全身圖或動作錄影。
- **工具**：Blender 5.x 與 Cycles、Node 22.15+、Python 3.10+、bash、FFmpeg（含 libx264）與 ffprobe、Gemini API 金鑰。圖片用 Nano Banana 3，影片用 Omni Flash 1.2，評分用 Gemini Decision 2。
- **費用（省點數預設）**：全身任務預設**只生成 1 支 8 秒全身 360° 環繞影片**（`body/video/orbit.mp4`），頭部階段直接以 `crop_head_orbit.py` 從該支影片裁切共用，**不另外生成第 2 支頭部影片**（避免重複扣點；僅在使用者明確要求獨立高清頭部環繞影片，或 `head_only: true` 時才單獨生成 1 支頭部影片）。頭部參考圖預設**整合成 1 張 2K 多視圖設定圖**（`refs/head_sheet.png`，3×2 六視圖），再由 `split_head_sheet.py` 切分為 `front/left/right/back/top/bottom`，避免分開生成 6 次造成風格漂移與多餘用量。評審每輪約 11 萬（頭）或 6 萬（全身）input tokens。付費與資料傳送依使用者授權範圍執行，缺少授權時先說明並取得同意。
- **資料**：參考圖與算圖會送到 Google。只做虛構角色；使用者拿真人照片來時，改成做虛構角色。
- **金鑰**：只從環境變數 `GEMINI_API_KEY` 或 `GOOGLE_API_KEY` 讀取，不要印出或寫進檔案。

## 在 Codex 桌面逐階段展示（其他介面同樣適用）

直接在目前對話展示結果，不能只存檔、貼路徑或留在工具輸出。每個階段有新結果就展示，除原有定稿確認與必要授權外，不新增等待點。

1. **提示詞**。在生成定稿、改稿、多視圖或影片時，貼出實際送出的完整提示詞、模型及尺寸。多視圖可把共用原文貼一次，再列每個角度的差異。影片另列秒數、比例與四張輸入圖順序。每次成功取回媒體後，`media.js` 會印出本機 `.work/prompts/` 紀錄路徑。用輸出 SHA-256 核對原檔，對齊後以 raw_ 開頭的備份為準。未送出的標為草稿，舊檔無紀錄時註明是依設定還原。禁止展示金鑰、請求標頭、私密資訊或圖片編碼。
2. **圖片與截圖**。全身任務先嵌入定稿。頭部與全身各自先展示四視圖，影片抽幀後再展示八視圖，標明方位和來源。操作 Blender 視窗時擷取限於本案的視窗截圖。背景模式直接展示實際算圖並標明來源。每輪展示同角度修正前後、關鍵局部放大圖和灰模，說明 Decision 2 的分數、IoU 與取捨，缺分要寫原因。
3. **影片**。頭部、全身的 `video/orbit.mp4` 與最終 `compare.mp4` 各自在產生或沿用後先驗證可解碼、實際長度及內容。立即嵌入影片，附可開啟的 MP4 連結與實際影片擷取的首幀、四分之一、中段、四分之三及尾幀拼圖。可使用 `frames.py` 的 `--orbit` 輸出。若介面不支援播放，仍須直接展示拼圖並附影片連結。缺檔、僅預檢、生成失敗或驗收未過時明列狀態及原因，禁止拿靜態參考、其他專案影片或假連結充當成品。
4. **顯示方式**。Codex 桌面用 `![說明](絕對路徑)` 嵌入本機媒體，另附 `[開啟原檔](絕對路徑)`。Windows 路徑用正斜線，空白寫成 `%20`。使用檔案實際存在且已檢視的路徑。最終回覆再附採用版預覽、影片及檔案連結。其他只支援文字的介面提供可直接開啟的本機連結，說明預覽限制。

## 建立專案

```bash
python <技能資料夾>/scripts/new_project.py <新資料夾> [--ffmpeg <ffmpeg 路徑>] [--hand-skill <本機手部技能根目錄>]
```

結束碼 3 表示已建立但缺工具，依 `MISSING` 行補齊。以下指令都在 `<專案>/studio` 執行；`PY` 是 `.venv/Scripts/python.exe`（Windows）或 `.venv/bin/python`。

**一套工具、兩個主體。** 不設定時做頭部，檔案在 `studio/`；加上 `SUBJECT=body` 就做全身，檔案在 `studio/body/`。範本參數是另一個角色的完成品，換角色要重新描點。

## 0. 全身角色定稿（先出一張，等使用者確認）

1. 依使用者指定的角色版本、服裝、髮型、配件與畫風，編輯 `body/character.json` 的 `base`、`look`、`views.front`。移除範例角色特徵。單人正面、平視、A 字站姿，頭頂到鞋底完整，手臂與軀幹分開，純淡藍背景。若有獲准傳送的設計參考，可在 `design_identity` 填相對於 `studio/` 的圖片路徑陣列。`identity` 留給後續頭部參考。
2. 只執行 `node refs.js preview`。檢視並在回覆中直接展示 `design/<ID>.png`，附檔案連結，請使用者確認外觀或指出要改的地方。**在此結束本輪，等待回覆。** 等待期間不生成其他角度、頭部圖或影片，不建模、不評分。付費授權與選定服裝都不代表已確認圖稿。
3. 使用者要求改稿時，更新描述後執行一次 `node refs.js revise`，展示新圖，再次等待。舊圖保留。恢復工作先用 `node refs.js preview` 查看目前版本，已有圖時不重新計費。
4. 使用者明確確認目前展示的圖後，才由代理執行 `node refs.js approve <ID>`，ID 是該圖檔名去掉副檔名的完整值。核對 `design/current.json`。若已核准，從尚未完成的步驟接續。若使用者只要定稿圖，交付後停在這裡。

## A. 頭部

1. **參考圖（整合成 1 張頭部設定圖）**：取消 `SUBJECT`，依定稿編輯 `character.json` 的 `base`、各視角及影片描述，背景保持純淡藍色。**預設只生成 1 張 2K 橫向 3×2 多視圖頭部設定圖 `refs/head_sheet.png`**（列序左→右、上→下固定為 `front, left, right, back, top, bottom`；若僅需水平四視圖可用 `--layout 2x2`），統一眼高、頭顱尺度、髮飾與配色，再執行：
   ```bash
   $PY split_head_sheet.py refs/head_sheet.png --layout 3x2 --out refs
   $PY align.py
   ```
   逐格檢查切分後的臉、髮型與配件無裁切或混邊；必要時以 `--margin` 微調內縮比例（預設 `0.02`）。僅在使用者明確要求單獨重畫某角度時，才額外呼叫 `node refs.js <view>`。
2. **共用 1 支 360° 影片（預設不額外生成第 2 支）**：全身任務改為先補齊全身參考圖並只生成 **1 支全身 360° 影片** `body/video/orbit.mp4`，再從該支影片裁切頭部區域共用給頭部階段，**現省 50% 影片點數**：
   ```bash
   $PY crop_head_orbit.py --src body/video/orbit.mp4 --out video/orbit.mp4 --top-frac 0.0 --height-frac 0.28
   $PY frames.py video/orbit.mp4 .work/head-orbit --orbit
   ```
   - 僅在 `head_only: true`（無全身影片）或使用者明確授權加拍獨立特寫影片時，才對頭部單獨執行 `node video.js`（或於網頁平台只生成 **1 支**）。`--check` 只做離線預檢，不算完成影片。
   - 打開 `.work/head-orbit/orbit.jpg` 與必要的原尺寸幀，核對正面 → 鼻尖朝畫面左 → 背面 → 鼻尖朝畫面右 → 回正，並檢查有無倒轉、眨眼、變臉、配件增減/換邊、尺度漂移或裁切。出現倒轉時須切分只留可用區段，不可把經過時間比例直接換算成角度；水平環繞影片不含仰角/俯角直接證據，頭頂與下巴底面須另外參考或明標推測。若影片改動臉型，以核准原圖為優先。通過後才進入量測。缺影片時保留進度，說明阻礙；不要自行另畫兩張斜側圖充當影片抽幀。
3. **量測與 8 視圖**：`$PY measure.py && $PY stills.py`。`stills.py` 印出側面圖的真實角度，並從影片截出左右 45°（`left45`、`right45`）；加上前、後、左、右、上、下共 8 張。**生成的「90° 側面」通常不準**，比對一律用算出的角度。
4. **第一版**：讀 [references/new-head.md](references/new-head.md) 照清單描點，再跑 `bash round.sh 01 --no-judge`。
5. **校正影片角度**：第一版認得出角色後：
   ```bash
   bash run.sh .work/tt $(seq 0 5 355 | awk '{printf "t%03d=%d ",$1,$1}')
   $PY fit_yaw.py .work/tt && $PY measure.py && $PY stills.py
   ```
6. **打燈**：做 C 節，然後進入 D 節的修正迴圈。

## B. 全身建模先做素體，再做可替換服裝

頭部修正完成並儲存 `head.blend` 後，照 [references/new-body.md](references/new-body.md) 做。依定稿調整其餘視角與影片描述。程式會將核准圖複製到 `body/refs/front.png`。**整個角色流程預設只生成這 1 支全身 360° 環繞影片**（`body/video/orbit.mp4`），頭部階段直接以 `crop_head_orbit.py` 裁切共用，避免重複生成 2 支影片浪費點數。指定角度會重畫該張並計費，全身正面則固定沿用定稿。

```bash
export SUBJECT=body
node refs.js                                    # 首次補左、右、背面，檢查四張與定稿一致
$PY align.py                                    # 對齊工作副本，保留定稿原圖
node video.js                                   # 確認旋轉一圈、方向固定、姿勢不變
$PY frames.py body/video/orbit.mp4 .work/body-orbit --orbit
$PY measure_body.py                             # 求影片鏡頭的俯角與透視，用剪影切出立體外殼
$PY stills.py                                   # 8 視圖：前後左右與四個 45°，並檢查姿勢是否一致
$PY sections.py                                 # 穿衣剪影只用作外部尺寸上限
$PY fit_arm.py                                  # 依 8 個剪影擬合手臂與手的骨架
# B1 先調整 body/params.json 的 base、chest、arm、head
blender -b --factory-startup --python-exit-code 1 -P build_body.py -- --stage base
blender -b body/base.blend --python-exit-code 1 -P render.py -- body/base-views front=0 left45=45 left=90 left135=135 back=180 right135=225 right=270 right45=315
```

**手部建模**。全身素體優先接入本機 `blender-hand-modeling`，依 [手掌、五指和指甲](references/hands.md) 核對模式。明確要求獨立手指時設 `arm.hand_mode=anatomical`，不得以舊手型交付。展示同角度雙手手背、掌心及側面。手背朝鏡頭時拇指向內，十片指甲的甲床與甲緣都要清楚。

**B1 素體檢查**。先保存獨立的 `body/base.blend` 和素體參數快照，並以 `blender -b --factory-startup --disable-autoexec body/base.blend --python-exit-code 1 -P audit_blend.py -- --static-orbit` 驗證無非有限頂點、無效驅動程式、未打包外部路徑或靜態繞拍漂移。檢視並展示八視圖，確認頭頸、軀幹、骨盆、雙臂與手指、雙腿及鞋內足部都有實體，接縫連續、比例合理。素體採中性不透明貼身底色，保持同一 A 姿勢、尺度與原點。不可用衣物填補身體或把衣物外形當作裸露部位的輪廓。檢查通過才進入 B2。沿用定稿授權，無須另等確認。

**B2 穿衣與換裝**。從已檢查的 `BASE` 副本開始，依定稿另建上衣、下裝、鞋、配件。各自獨立網格與集合，衣物改版保留原始素體。穿模先改服裝鬆量，必要時用可逆遮罩，不切掉身體、合併衣物與身體或在皮膚烘入服裝。變更體型、頭部或膚色後先重建並重檢素體。詳見 [換裝檢查](references/new-body.md)。

```bash
bash round.sh 01 --no-judge
blender -b body/body.blend --python-exit-code 1 -P check_wardrobe.py
$PY fit_tone.py .work/body-01/render            # 固定燈光，校正衣鞋材質，保留素體顏色
```

`stills.py` 會印出靜態圖與影片同角度的剪影重合度。**低於 0.93 代表姿勢不同**：把該張寫進 `body/view.json` 的 `detail_only`，它只用於放大圖，整體改用影片截圖比。不要叫模型同時符合兩種姿勢。

## C. 打燈後再對照

下巴、頸部、鼻底的明暗大半是影子。燈不對時，對的造型看起來也是錯的。

1. 先有能看的模型，再執行 `$PY fit_light.py`。它讓每盞候選燈單獨算圖，解出最接近參考的亮度，寫入 `lights.json`。
2. 看它印出的誤差。45° 標示 `held out`，沒有參與求解；它的誤差應和其他視角相近，明顯較大就代表燈光只是湊出來的。
3. 陰影由燈光投出。不要把下巴陰影畫在貼圖上（`neck_shadow.depth` 保持 0）。
4. `round.sh` 會另外算一組**灰模**，放在放大圖最右欄。灰模上還在的差異是造型問題，改形狀；灰模上消失的是顏色問題，改 `color` 或 `paint`。

燈光改過後，用新燈光重算上一輪模型再比分數。

## D. 修正迴圈（頭部與全身相同）

**先測評審**，換題目或換角色時重測：

```bash
$PY controls.py .work/02/pairs .work/ctl          # 全身的資料夾是 .work/body-02
for k in same wrong; do node judge.js .work/ctl/$k .work/ctl/$k.json; done
```

`same` 是實際滿分（約 3.7，不是 4）。`wrong` 是拿錯角度。分數要明顯高於 `wrong` 才有意義。
**範例的整圖總分沒過這一關**：頭部完成品 2.47、拿錯角度 2.45；全身 2.88 對 2.81。總分只能用來比較前後輪，不能證明相符。是否相符改看放大圖與 IoU；全身另看輪廓分數（2.96 對 1.47），頭部輪廓分數（2.56 對 2.38）也分不太開。

每輪：

1. 讀 `judge.json` 與 `closeup/judge.json` 的 `parts`（最弱的在前），挑 2–4 項。
2. **放大對照，不可省略。** 開啟 `rounds/NN/closeup/*.jpg`，每列由左到右是參考、模型、疊上參考輪廓（綠線）、灰模。頭部看眼、鼻、嘴、耳、下巴、頸、髮際線；全身看頭、領口、上衣、手、褲、鞋。
   - 寫出具體差異與方向，例如「鼻孔應往外 7 px、外端較高」。只寫「不太像」不算完成。
   - `shift` 是位移（px，右、下為正），`match` 是吻合度，`colour` 是色差。多個視角都超過 3 px（全身 8 px）才是位置錯；只有單一視角多半是參考圖彼此不一致。
   - 45° 最容易露餡：看遠側眼睛露出多少、臉頰從哪裡開始往下巴收。正面和側面都對，45° 錯，問題在截面的方圓。
   - `fixes` 的建議只當線索。
3. 能量就不要猜：

   | 要量什麼 | 工具 |
   |---|---|
   | 輪廓逐列寬度 | `rows.py <render> front 430 620` |
   | 特徵座標 | `grid.py refs/right.png 240,100,800,460 .work/grid.png` |
   | 同一點的顏色差 | `tones.py <render>` |
   | 3/4 視角臉頰胖瘦 | `fit_cheek.py` |
   | 頸部切口斜面 | `fit_cut.py` |
   | 手臂位置 | `fit_arm.py` |
   | 材質顏色 | `fit_tone.py <render>` |

4. 改 `params.json`；參數表達不了的造型才改建模程式，並把新的量做成參數。
5. 頭部可用 `bash trial.sh A=.work/a.json B=.work/b.json` 一次比較幾組互不相關的修改。
6. 採用最好的一組，跑 `bash round.sh NN+1`，看過並排圖與放大圖再決定保留。

**保留條件**：整體分數上升、平均 IoU 沒有下降超過 0.002，而且問題角度、相鄰過渡角、對側與已核准正面看圖都未退步。**單一可靠視角明顯失真（如換臉感、視線失效、剪影破裂或轉動突變）不可被高均分抵消。** 整體差距小於 0.05 視為平手，以看圖為準。退步就退回，並記下原因。

**停止條件**：使用者指定的輪數已到；或連續兩輪整體進步都小於 0.05；或出現明確停滯（plateau，須先記錄多種實質不同嘗試為何失敗）；或剩下的差異需要手工雕刻。

遇到斜臉、遠眼貼臉邊、灰模與著色差異、膚色分層或領口橫線時，讀 [references/craft-diagnostics.md](references/craft-diagnostics.md)；分數卡住、退步或破圖時，讀 [references/lessons.md](references/lessons.md)。

## E. 全身綁骨、基本動作與錄影

全身任務預設執行本節，使用者只要靜態檔時略過。若這次只要求在已有模型上綁骨或錄影，直接接續可用的模型，不重跑定稿或付費生成。

1. 閱讀 [綁骨與動作錄影](references/motion.md)，預設從新版 `studio/` 執行 `"$PY" auto_motion.py "角色.blend" --out body/motion-01`。代入實際來源及全新目錄。已有模型可直接從技能範本呼叫，不覆寫專案腳本。自動沿用相容骨架、權重和舊 Action，僅為未綁定範本建骨。遇到不相容結構需依診斷處理，禁止清空後重綁。
2. 檢閱 `automation.json` 各階段、`binding.json` 和 `motion-check.json`。核對可換裝集合、接地、待機、點頭、揮手與屈膝回正。檢視 `hem-preview/` 的正側面，說明外層修正效果及內襯殘留。確認 `skin-check.json` 的靜態蒙皮重匯結果。測試用人偶只能標示為示範。
3. 有獨立指骨時先測試輕握與鬆開。確認手掌與前臂共用腕環。逐幀檢查自交和十指相對掌心的位移，放大檢視兩側虎口、掌心正面和斜面、腕部至前臂的收放及甲色。拇指旁大魚際應微凸。翻掌時不可出現縱向深溝或接縫。用固定鏡頭和腕部角度量測確認揮手時不會翻折。依手部說明另錄 `--hands` 近拍，展示手背首幀、`hands.mp4` 與 `hands.jpg`。
4. 核對自動產出的乾淨算圖和專用 Blender 視窗錄影。視窗驗證失敗時程式保留證據並另開視窗重錄一次。按 `window_audit_directory` 找到通過的 `window-frames.json`，確認完整解碼並目視抽查。缺少任何一支影片時，說明原因與未完成範圍。

## F. 交付

```bash
bash run.sh .work/tt $(seq 0 10 350 | awk '{printf "t%03d=%d ",$1,$1}')     # 全身每個角度後面加 ,俯角,距離（compare.py --shots 會印出）
$PY side_by_side.py .work/tt compare.mp4
blender -b --factory-startup --disable-autoexec head.blend --python-exit-code 1 -P audit_blend.py -- --static-orbit --out .work/head-audit.json
blender -b head.blend --python-exit-code 1 -P export_glb.py -- head.glb     # 匯出後會重新匯入檢查；全身換成 body/body.blend
```

交付前另核對 `30° / 60°` 過渡角、輕微俯仰（`±15°`）與 `360°` 環繞首尾接縫（loop seam），並確認未對未見角度編造相似度。動作交付須在對話展示 `motion.mp4`、`blender-window.mp4` 與各自抽幀圖，附 `rigged.blend`、`motion-check.json`，說明可動部位、實測動作、長度、幀率與未解穿插（不宣稱未測遊戲引擎相容）。

全身交付須另附 `body/base.blend`、穿衣版 `body/body.blend`、集合切換方法、同角度素體與穿衣圖。重新開啟檔案跑 `audit_blend.py` 與換裝檢查，並檢查 GLB 的身體和服裝網格可分別選取。

確認 `params.json` 與最後採用的 `rounds/NN/params.json` 相同，再回報。GLB 不含燈光，在別的檢視器中下巴陰影會不同。

## 回報格式

```
第 NN 輪：整體 2.43 → 2.48（同圖 3.65、拿錯角度 2.45），平均 IoU 0.972
放大對照：下巴 2.11 → 2.34、鼻 1.89 → 2.21（同圖約 3.5）
沒用而退回：上衣加深皺褶（2.87 → 2.40）
仍不足：鞋帶、拇指
```

- 一定要附 `same` 與 `wrong` 的分數，只寫「2.48／4」會讓人誤會。
- 最終交付分開列出：**視覺審查**（同圖/錯角、放大圖、連貫影片與接縫）、**技術檢查**（`audit_blend.py`、`check_wardrobe.py`、`check_motion.py`、`export_glb.py`）與**使用者決策**（已接受的取捨或暫停點）。
- 題目、視角、燈光改過就註明前後輪不能直接比；不要把「認得出是同一角色」或「能打開/能匯出」說成「完全相符」。

## 例外處理

| 狀況 | 處理 |
|---|---|
| 沒有金鑰或不想付費 | 已有素材時用 `--no-judge` 跑 IoU 與並排圖，說明沒有評審分數 |
| 重啟或中斷 | 同名且輸入和影片雜湊相同時沿用。看見 `.pending.json` 或缺少收據時先核對服務端狀態及用量，避免重複送件。 |
| 影片沒轉滿一圈或變形 | 在授權範圍內以 `node video.js retry` 重做一次，抽幀複查。通過才備份舊的 MP4 和 JSON，將新的一對改名為 `orbit.mp4` 和 `orbit.json`。仍失敗就回報，不要硬量。 |
| 模型名稱回傳 404 | 名稱在 `media.js` 與 `src/google.js`，查官方文件後更新 |
| `HTTP`、`QUOTA` 錯誤 | `judge.js` 已重試兩次；仍失敗就停下回報 |
| 沒有 GPU | Cycles 自動改用 CPU，會很慢；調低 `render.py` 的取樣數 |
| 髮色不是深棕、背景不是淡藍，或衣服是藍色 | 改 `measure.py` 的 `is_hair`、`mask_of`，藍色衣服會被當成背景 |
| 裙子、長袍、長髮、盔甲 | 範本沒有這些部件，先說明要另外寫建模程式 |
