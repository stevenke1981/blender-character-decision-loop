# 頭部換角色：要重新描的點

> **省點數預設**：頭部參考圖預設整合成 **1 張 3×2 多視圖設定圖**（`refs/head_sheet.png`，列序 `front, left, right, back, top, bottom`），執行 `$PY split_head_sheet.py refs/head_sheet.png --layout 3x2 --out refs` 自動切分；360° 環繞影片預設**沿用全身那 1 支**，以 `$PY crop_head_orbit.py --src body/video/orbit.mp4 --out video/orbit.mp4` 裁切頭部區域使用，不額外生成第 2 支影片（除非 `head_only: true` 或使用者明確授權）。

先跑完 `align.py`、`measure.py`、`stills.py`。`align.py` 把頭頂放在第 106 列、脖子切口放在第 919 列，這些列號不用改。

座標單位是「參考像素」：

- `x`：離中線的距離，正面圖的欄減 512
- `v`：影像的列，往下變大
- `s`：側面圖的欄，直接讀圖
- `d`：從轉軸往鼻子方向的深度

用 `grid.py` 放大加格線來讀：

```bash
$PY grid.py refs/front.png 330,360,700,700 .work/face.png
$PY grid.py refs/left.png 540,420,720,620 .work/ear.png
```

## 自動處理，不用描

頭型外輪廓、側面中線（鼻、唇、下巴的側影）、髮際線、髮束明暗，都從影片與參考圖量出。

## `params.json`（正面圖與側面圖）

依這個順序改，每改一組就跑一次 `round.sh NN --no-judge`，看 `rounds/NN/closeup/` 的放大圖：

1. `skull`：被頭髮蓋住的頭皮與臉部大形。`W` 半寬，`F` 往前深度，`B` 往後深度，`n` 截面方圓（2 是橢圓，越大越方）。`F` 在臉部是不含鼻子與嘴唇的平滑深度，從臉頰估。
2. `jaw`：下頜邊緣在各方位角 `az` 的列 `v`。正面下巴、45°、耳下三處最重要。
3. `eye`：四條折線，都從內眼角往外描 `[x, v]`：`upper` 上眼緣（睫毛線下緣）、`lower` 下眼緣、`lash` 睫毛線上緣、`fold` 雙眼皮線。`upper` 與 `lower` 頭尾的 `x` 要相同。
   `iris`、`pupil` 是半徑；`glint` 是反光點 `[離虹膜中心 x, v, 半徑, 亮度]`。眼球中心 `x` 加上 `radius × sin(yaw)` 要等於正面圖虹膜中心；側面圖虹膜太寬就減少 `yaw`。單眼皮把 `crease` 與 `paint.fold` 設 0。
4. `brow`：上下緣折線。
5. `nose`：`alar` 是鼻翼 `[x, v, 寬, 高, 隆起]`，可見外緣約在 `x + 1.2 × 寬`；`nostril` 相同但為深度，`nostril_slant` 是傾斜（正值為內端較低）。
6. `midline`：鼻、唇、下巴各列往兩側擴散的寬度 `sigma` 與方圓 `power`。
7. `mouth`：半寬 `half`、唇線列 `v`。`upper`、`lower` 是 `[x, 離唇線的高度]` 折線；鼻樑不要太尖：`midline.power` 在鼻樑各列取 2.8 左右，`profile_blur` 4 可消除臉頰橫紋。`philtrum` 人中、`chin_dip` 唇下凹陷是 `[x, v, 寬, 高]`。
8. `ear`：`flare` 外張，`open` 是側面圖中外張的起訖欄，`spread` 各列外張比例。用 `rows.py front` 對到每側誤差 3 px 內。
9. `neck_cut`：從背面圖用 `grid.py` 讀出切口後緣中央的列，填入 `back_edge`，再跑 `fit_cut.py`。
10. `color` 與 `paint`：`paint.shade`、`paint.light` 是畫上去的暖色陰影與亮部 `[x, v, 寬, 高, 強度]`。用 `tones.py` 對到差值 15 以內。
    `paint.under_lip` 是下唇下方的陰影 `[強度, 離下唇, 寬, 高]`，`lip_edge`、`lip_depth` 是唇側與上唇靠唇線處的加色。大塊陰影（下巴、頸部）交給燈光，不要畫。
11. 改完 `skull.W` 或 `skull.F` 就跑 `fit_cheek.py`。

## `build_head.py`（側面圖與背面圖）

| 常數 | 內容 | 沒有這個特徵時 |
|---|---|---|
| `EAR` | 左側面圖的耳朵輪廓 `(s, v)`，頭尾同一點 | 必填 |
| `EAR_HOLLOW` | 耳輪內緣圍出的凹陷 `(s, v)`，閉合輪廓 | 必填 |
| `EAR_BOWL` | 其中更深的耳甲 `(s, v)`，閉合輪廓 | `ear.bowl` 設 0 |
| `PART` | 左側髮線分界 `(s, v)` | `hair.part` 設 0 |
| `LOCKS` | 右側瀏海髮束的下緣 `(s, v)`，欄要遞增 | `hair.lock` 設 `[0, 0]` |
| `HEM` | 背面圖後頸髮尾 `(欄 − 512, v)`，欄要遞增 | 必填，可用一條平線 |

`EAR` 中心、耳屏與耳屏下缺口的位置寫在 `build_ears`，以 `(617, 525)` 為中心，耳朵位置差很多時一起平移。

## 範本假設

- 單一塊狀短髮。長髮、馬尾、光頭、鬍子都要另外寫部件。
- `strand_relief` 把俯視圖當成 68° 高角度。新俯視圖對不上時，把 `hair.crown_strand` 設 0。
- 臉部左右對稱。頭髮不要求對稱；若參考圖存在真實不對稱，保留它。
- `compare.py` 的色塊取樣點在固定位置，髮型差很多時要移動。
- 水平環繞影片不含俯仰直接證據；除 8 視圖外，交付前額外檢查左右 `30° / 60°`、輕微俯仰（`±15°`）與 `360°` 環繞接縫，並確認遠眼尾到太陽穴的留白（詳見 [斜臉與多視角診斷](craft-diagnostics.md)）。
