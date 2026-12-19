# 全身骨架、動作測試與視窗錄影

## 適用條件

使用已完成的全身靜態副本。已有合適專案時直接接續，無須為綁骨重做參考圖、呼叫 Google 或再次計費。以下指令從 `studio/` 執行，需 Blender 5.x、Python 環境中的 Pillow，以及 PATH 上的 ffmpeg（含 libx264）和 ffprobe。預設輸入為 `body/body.blend`，自訂角色請換成實際路徑。每次改版使用新資料夾。

- 自動綁定支援範本的對稱 A 姿、短袖、長褲、雙鞋。角色看向 -Y，左手在 +X，地面為 Z=0，單位公尺。依 `body/params.json` 和 `body/view.json` 取得關節，骨盆、脊柱、胸、頸、頭與左右鎖骨、上臂、前臂、手、大腿、小腿、腳共用同一骨架。基本 20 骨含不變形的 root。接入 [本機手部技能](hands.md) 後每側增加 19 骨，全身共 58 骨。舊版一體式手指跟隨手掌。
- 不同體型可加 `--joints landmarks.json`，每個值為世界座標 [x,y,z]。中央點用 neck、crown，角色左側用 hip、knee、ankle、toe、shoulder、elbow、wrist、hand。hand 指掌骨末端，右側鏡射。必須對照正面和側面確認肩肘、腕、髖、膝及踝的位置。
- 自訂剛性零件以物件字串屬性 `rig_bone` 指定骨名，例如 head、chest、pelvis、forearm.R、hand.R、foot.L。非角色布景另設布林屬性 `stage`。裙襬、長髮、長袖、盔甲和描線需分別處理。軟性衣物應從素體轉移或另外繪製權重，在 `rig_motion.py` 的 bind 中加入規則，逐件檢查，不能把整套衣服鎖到單一骨頭。
- 保留 BASE 等集合。缺乏對應、既有骨架、形態鍵、已存在權重或共用網格時先檢查原檔，在獨立工作副本調整。不得清除既有骨架或動畫來強行通過。綁定為測試用變形骨架及關鍵幀，可直接編輯獨立指骨，尚未提供手指 IK 控制器、臉部表情或布料物理。

## 建立並驗證

```bash
take=body/motion-01
blender -b body/body.blend --python-exit-code 1 -P rig_motion.py -- --out "$take"
blender -b "$take/rigged.blend" --python-exit-code 1 -P check_motion.py
blender -b "$take/rigged.blend" --python-exit-code 1 -P check_wardrobe.py
blender -b "$take/rigged.blend" --python-exit-code 1 -P record_motion.py -- --preview
```

每行成功才繼續。換裝檢查只套用在有換裝集合的專案。保留所有靜態交付檔，動作另存為一條可編輯的 Action，時間軸有分段標記。預設 24 fps 共 192 幀，8 秒無聲。

| 幀 | 動作 | 看圖檢查 |
|---|---|---|
| 1–26 | 呼吸待機 | 肩胸微動，重心穩定 |
| 12–60 | 獨立指骨同步測試輕握與鬆開 | 四指先彎、拇指稍後對掌，檢查虎口與指腹 |
| 27–58 | 點頭、回正 | 頸部接縫、下巴和衣領 |
| 59–144 | 右手抬起、揮手、放下 | 手掌方向、手臉間距、腋下和袖口，衣襬不可被手臂帶走 |
| 145–192 | 屈膝、站直、回到起始姿勢 | 髖膝彎曲、鞋底貼地、服裝穿模與循環接點 |

揮手以掌面方向和前臂長軸定出抬手姿勢。由前臂帶動手掌，腕部只做小幅側彎。不要在換向時讓手掌和前臂分別追蹤兩個方向。對照固定鏡頭與手部近拍，檢查手腕有沒有突然扭轉或折角。

在 `motion-check.json` 的 `wrists` 核對左右手。這段 24 fps 範本動作要求手腕相對前臂的相鄰幀轉角低於 3°、軸向扭轉低於 8°、彎曲低於 12°，前臂在骨架空間的相鄰幀轉角低於 15°。量測使用實際姿勢矩陣。其他手勢及幀率須另訂驗收範圍。

檢查 `motion-check.json`，需有雙腳接地、接觸點漂移與首尾網格取樣誤差各小於 1 mm。檢視 clean-preview 中的關鍵幀並展示。對照素體與穿衣版本，在肩、胯、手和鞋處檢查連續幀。量測通過不代表完全沒有穿模。失敗要修關節、動作或頂點權重後重測。需要看側面時另用新目錄加 `--azimuth 90`。

屈膝時若大腿穿出長外套或裙襬，先核對骨架與衣物權重。仍有局部穿模時，可依大腿相對骨盆的前抬幅度，為外套、裙褶、滾邊及飾線分別加入同步的修正形態鍵。站直時歸零。以相同鏡位比較修正前後，從正面和側面檢查開始彎曲、最低點及起身的相鄰幀，再重跑動作檢查。分開說明目視抽查與逐幀碰撞檢測的範圍。

## 只錄製本案的 Blender 視窗

```bash
blender -b "$take/rigged.blend" --python-exit-code 1 -P record_motion.py
"$PY" encode_motion.py "$take" clean
blender --factory-startup -p 40 60 1280 800 --disable-autoexec "$take/rigged.blend" --python-exit-code 1 -P record_motion.py -- --window
"$PY" encode_motion.py "$take" window
```

視窗錄製需要桌面。只在剛啟動的獨立 Blender 執行個體使用 `--window`，它會擷取目前 Blender 視窗的每一幀，完成後退出該執行個體。先確認畫面不含私人資訊。若有未儲存修改或使用者接手，保留視窗並報告。不能截取桌面、其他應用或使用者原本開啟的工作。若環境只能背景算圖，繼續交付能驗證的部分，明列缺少視窗錄影。

視窗錄影即使幀數正確且可解碼，也要核對原始截圖的時間軸幀號是否依序對應預期影格，並檢查固定選單有無橫移或重影。依當前版面定位檢查區域，勿套用舊視窗的固定像素。若幀號停住或介面錯位，保留失敗證據，另開專用執行個體並換新目錄重錄。Windows 上的 Blender 5.2.1 可嘗試以 `--gpu-backend opengl` 啟動，在本案視窗的 3D 區域上下文中，截圖前呼叫 `bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=1)`，並適度延長擷取間隔。重錄後逐幀比對，再解碼檢查成片。

分別交付 `motion.mp4`（乾淨的 Workbench 動作算圖）和 `blender-window.mp4`（有骨架、介面和幀號的逐格視窗錄影）。保留原始 PNG，不覆寫同名輸出。核對每支成片可完整解碼，查看頭尾、動作交界和關節最大彎曲處，驗證取景、可讀性、動作連續及無意外閃爍。有獨立指骨時依 [手部近拍](hands.md) 另交付 `hands.mp4`。貼出所有 MP4、對應 JPG 抽幀圖、`rigged.blend` 和檢查結果。交付時分列**可動部位、實測動作與未解穿插**；靜態 GLB、參考圖環繞影片與未經實際匯入測試的遊戲引擎相容性都須分開標示，不可混稱。

## 綁骨 GLB 重匯排錯

若重匯後多出未綁定網格，先比對 GLB 的網格節點、skin、關節與權重資料，再列出重匯物件的名稱、父層及骨架修改器。若懷疑匯入器建立了骨骼顯示用網格，在支援該參數的 Blender 版本另開空場景，以 `bpy.ops.import_scene.gltf(filepath=path, disable_bone_shape=True)` 重匯同一檔案。比對預期網格、骨名、實際綁定、尺寸與必要貼圖。不可只憑 `Icosphere` 等名稱排除物件，也不可略過仍未綁定的角色網格。
