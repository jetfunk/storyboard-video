---
name: storyboard-video
description: >-
   Turns any text article, news story, or narrative into a complete storyboard video.
  Generates N storyboard panels (user-configurable, default 30) with consistent character descriptions, T2I+I2V prompts,
  TTS narration (via local IndexTTS2), and Ken Burns animated clips combined into one MP4.
  Use when user says "生成故事影片", "影片", "video from story", "storyboard video",
  "新聞影片", "把故事做成影片", or provides an article/text and wants a video adaptation.
  This skill handles the full pipeline — story adaptation, prompt generation, image rendering
  via ComfyUI, TTS audio via IndexTTS2, and final video compilation.
  Make sure to use this whenever a user wants to turn a text article into a narrated video,
  even if they don't explicitly name all the steps.
compatibility:
  requires:
    anyTools:
      - ComfyUI API (http://127.0.0.1:8188)
      - IndexTTS2 API (Docker or local)
    bundledFiles:
      - references/comfyui/Z_Image文生图（gguf-Q8）.json  ← Default ComfyUI workflow
      - references/indextts2/examples/             ← Reference voices for TTS
---

# Storyboard Video Generator

Transform any article or narrative into a **30-panel storyboard video** with consistent characters, T2I-generated visuals, TTS narration, Ken Burns animation, and final MP4 output.

## Pipeline Overview

```
User Provides Story
    │
    ▼
Step 1: Configure Settings
  ├── Panel count (user-input or AI-decided)
  ├── Art style (user-input or AI-decided)
  ├── Emotion control (AI-auto / none / manual)
  ├── Aspect ratio (16:9 / 9:16)
  ├── ComfyUI workflow (pick from bundled list)
  └── TTS reference voice (pick from bundled list)
    │
    ▼
Step 2: Content Generation
  ├── Story adaptation (N panels with narration)
  ├── T2I prompts (Chinese + English) with consistent character descriptions
  ├── I2V prompts
  ├── Viral title + YouTube description
  └── prompt.xlsx + story.txt + youtube.txt
    
Step 3: Image Generation (ComfyUI)
  ├── For each of N panels
  ├── Output: 001.jpg ... NNN.jpg
  └── Resolution: as defined by workflow
    │
    ▼
Step 4: TTS Audio (IndexTTS2)
  ├── Upload selected reference voice (cache speaker embedding)
  ├── For each narration → /tts_cached
  └── Output: 001.wav ... NNN.wav
    │
    ▼
Step 5: Video Assembly
  ├── Ken Burns effect per clip (random: zoom in/out, pan left/right, combos)
  ├── Clip duration = WAV duration
  ├── Save individual clips as 001.mp4 ... NNN.mp4
  └── Combine all N clips → {ViralTitle}.mp4
```

## Workflow

### Step 0: User Provides Story

Ask the user to paste the story/article text, share a URL, or upload a file.

### Step 1: Configure Settings (ask in one batch after story is received)

1. **分鏡數目** — 兩個選項：
   - 由使用者自行填入：讓使用者輸入一個數字（例如 20、30、40）
   - 由 AI 決定：AI 根據故事長度自動判斷（預設 30 幕）

2. **圖片風格** — 兩個選項：
   - 由使用者自行填入：讓使用者輸入風格描述（如「水墨畫」、「寫實攝影」、「2D動畫」）
   - 由 AI 決定：AI 根據故事內容決定風格（預設 claymation）

3. **圖片生成模型** — 列出 `references/comfyui/*.json` 的所有檔案讓使用者選擇

4. **聲音樣本** — 列出 `references/indextts2/examples/*.wav` 和 `*.flac` 的所有檔案讓使用者選擇

5. **情緒控制** — 三個選項：
   - **由 AI 自動分配**（⭐ 推薦）：AI 根據每幕的劇情氛圍（緊張、溫馨、懸疑、歡樂…）自動分配最適合的情緒，逐幕變化。情緒值寫入 content JSON 的 `emotion` / `emotion_strength` 欄位，`generate_tts.py` 生成語音時自動套用。
   - **全程不帶情緒**：所有幕統一 neutral，語音平鋪直敘。適合新聞報導、紀實類內容。
   - **由使用者手動指定**：提供 12 種可選情緒列表（happy/sad/angry/fearful/surprised/disgusted/excited/calm/serious/curious/neutral），讓使用者自訂每幕或全域情緒。

6. **畫面比例** — 兩個選項：
   - **16:9 橫式**（⭐ 預設）：適合 YouTube、一般影片平台。`generate_images.py` 會以 `--width 1280 --height 720` 注入 workflow。
   - **9:16 直式**：適合 Shorts、Reels、TikTok。`generate_images.py` 會以 `--width 720 --height 1280` 注入 workflow。
   - 同一個 ComfyUI workflow JSON 適用所有比例，寬高由腳本動態覆寫，不需自備多個 workflow。

### Step 2: Generate Content

> **輸出目錄命名**：使用 viral_title（爆款標題）作為輸出目錄名，去掉【】等特殊符號並截短至合理長度（≤30 字）。例如 `output/割頸案真相海外YTR一支影片破245萬/`，不要使用英文佔位名稱（如 `school_knife_case`）。


Run `scripts/generate_content.py` with the story text. This produces:

- `story.txt` — N-panel adaptation with narration (user-defined count)
- `prompt.xlsx` — T2I (ZH+EN), I2V prompts, narration, emotion per panel
- `youtube.txt` — viral title + YouTube description + tags
- `emotions.json` — per-panel emotion config (fed to `generate_tts.py`)

**Consistent characters are critical.** Every T2I prompt must include full physical descriptions (age, gender, hair, skin, clothing, accessories) so the image model generates the same person across panels. Define 5-6 characters max per story.

The script will prompt for:
- `VIRAL_TITLE` — auto-generated from the story
- `STORYBOARDS` — 30 panels with narration and prompts

## Step 3: Generate Images (ComfyUI)

### Requirements

- ComfyUI running at `http://127.0.0.1:8188`
- A workflow JSON file (saved from ComfyUI) that includes:
  - Node for CLIP text encoding (with a `text` input field)
  - Node for seed control (with a `seed` input field)
  - Node for SaveImage (with a `filename_prefix` field)

### Procedure

1. Run `scripts/generate_images.py`，指定 workflow 和解析度：
   ```bash
   # 16:9 橫式
   PYTHONIOENCODING=utf-8 python scripts/generate_images.py <output_dir> \
       --workflow references/comfyui/xxx.json \
       --width 1280 --height 720

   # 9:16 直式
   PYTHONIOENCODING=utf-8 python scripts/generate_images.py <output_dir> \
       --workflow references/comfyui/xxx.json \
       --width 720 --height 1280
   ```
   腳本會自動偵測 workflow 中的解析度節點並注入 `--width` / `--height`，無需為不同比例準備多個 workflow JSON。
   - Loads the workflow JSON
   - For each panel: sets prompt text → random seed → **resolution** → filename prefix
   - Posts to `POST /prompt`
   - Polls `GET /history/{prompt_id}` until complete (timeout: 300s)
   - Downloads via `GET /view?filename=...`
   - Saves as `NNN.jpg` (001.jpg ... 030.jpg)
2. Report progress per panel. If an image already exists, skip it (resume support).

## Step 4: Generate TTS Audio (IndexTTS2)

### Requirements

- IndexTTS2 API endpoint (typically `http://host.docker.internal:8002` or local)
- `pip install pypinyin`（拼音模式需要，**強烈建議安裝**）

### 字幕安全設計

拼音模式的關鍵優勢：**只改變送給 TTS 的讀音，不改變旁白原文**。

```
字幕檔案（story.txt）：  "接著，他著手調查這起事件"
                            ↓ 保留原始漢字給字幕
送 TTS 的文字：          "jie1 zhe5 ， ta1 kai1 shi3 diao4 cha2 zhe4 qi3 shi4 jian4"
                            ↓ IndexTTS2 讀拼音，發音正確
輸出語音：               正確讀出「接著，他開始調查這起事件」
                            ↓
字幕 + 語音：            ✅ 完全對應，沒有任何不一致
```

對比文字校正模式的問題：
```
字幕：  "接著"    ← 原始漢字
語音：  "接下來"  ← 被校正替換了
結果：  ❌ 字幕與語音不一致
```

### Procedure

**⭐ 推薦：預設自動拼音模式**

```bash
# 安裝 pypinyin（一次性）
pip install pypinyin

# 直接生成 — 若已安裝 pypinyin 會自動啟用拼音模式
PYTHONIOENCODING=utf-8 python scripts/generate_tts.py <output_dir> --voice <ref.flac>
```

**先掃描多音字（可選）**：

```bash
PYTHONIOENCODING=utf-8 python scripts/generate_tts.py <output_dir> --check-polyphones
```

### 三種運作模式

| 模式 | 如何啟用 | 字幕安全 | 覆蓋率 |
|------|----------|:---:|:---:|
| **拼音模式**（預設） | 自動（裝了 pypinyin 就啟用） | ✅ 安全 | 所有多音字 |
| **純漢字模式** | `--no-pinyin` | ✅ 安全 | 靠 IndexTTS2 自己判斷 |
| **文字校正**（⚠ 備案） | `--no-pinyin --corrections <json>` | ❌ 文字被替換 | 僅字典內 |

### 拼音模式詳情

`pypinyin` 做 G2P（字→音）轉換，輸出拼音不帶歧義，IndexTTS2 讀拼音就不會誤讀。

**自訂片語詞典**（`references/indextts2/phrases_dict.json`）：

pypinyin 內建詞庫對部分多音詞判斷不準（如「接著」誤判為 `jie1 zhu4`）。此 JSON 透過 `load_phrases_dict()` 指定正確讀音，在 G2P 轉換前自動載入。內建 100+ 條常見多音詞（著/便/率/重/調/傳/樂/行/會/還/長/得 等）。

若遇到新的誤讀，在此 JSON 加入詞組即可，完全不影響原文與字幕：

```json
"片語": [["音1"], ["音2"]]
// 例: "接著": [["jie1"], ["zhe5"]]  數字 = 聲調 (1-5, 5=輕聲)
```

**拼音格式選項**（`--pinyin-style`）：

| 值 | 範例 | 說明 |
|----|------|------|
| `tone3`（預設） | `jie1 zhe5` | 數字聲調，最通用 |
| `tone` | `jiē zhe` | Unicode 聲調符號 |
| `tone2` | `jiē zhe` | Unicode 聲調（替代標記） |
| `normal` | `jie zhe` | 無聲調 |

**如果 IndexTTS2 不吃拼音格式**，代表它的 text encoder 只訓練在漢字上。這種情況：
1. 先用 `--no-pinyin` 純漢字模式測試看看實際誤讀程度
2. 若仍需校正，用 `--no-pinyin --corrections tts_corrections.json`（接受字幕不一致）
3. 長遠建議換用支援拼音輸入或自帶 G2P 前端的 TTS 引擎（GPT-SoVITS v3、CosyVoice 2.0）

### 情緒控制（🎭 IndexTTS2 emo_vector）

IndexTTS2 支援 8 維情緒向量控制。若內容 JSON 的 panel 有 `emotion` 欄位，`generate_content.py` 會輸出 `emotions.json`，`generate_tts.py` 會自動讀取並逐幕套用。

**可用情緒**：

| emotion | 說明 | emotion | 說明 |
|----------|------|----------|------|
| `neutral` | 正常（預設） | `surprised` | 驚訝 |
| `happy` | 快樂 | `disgusted` | 厭惡 |
| `sad` | 傷心 | `excited` | 興奮（happy+surprised 混合） |
| `angry` | 生氣 | `calm` | 平靜 |
| `fearful` | 恐懼 | `serious` | 嚴肅 |

**emotion_strength**（0~1，預設 1.0）控制該情緒的強度。

在內容 JSON 的每個 panel 中指定：
```json
{"narration": "我們成功了！", "emotion": "excited", "emotion_strength": 0.9}
```

關閉情緒控制：`--no-emotion`

### 文字校正模式（⚠ 僅備案，字幕不安全）

需 explicit 指定 `--corrections` 才會啟用。腳本啟動時會印出字幕不一致的警告。

```bash
PYTHONIOENCODING=utf-8 python scripts/generate_tts.py <output_dir> --no-pinyin \
    --corrections references/indextts2/tts_corrections.json \
    --voice <ref.flac>
```

校正規則寫在 `references/indextts2/tts_corrections.json`，使用 regex 替換。每條規則有 `subtitle_safe: false` 標記。

## Step 5: Generate Video

Run `scripts/generate_video.py`. This:

1. For each panel, creates a video clip:
   - Image + audio (duration = WAV duration)
   - Ken Burns effect randomly picked from:
     - `zoom_in` / `zoom_out` (15% range)
     - `pan_left` / `pan_right` (80px range)
     - `zoom_in_left` / `zoom_in_right`
     - `zoom_out_left` / `zoom_out_right`
   - **Narration subtitle** overlaid at bottom（白字 + 半透明黑底，自動換行）
   - Output resolution: same as input image
   - Codec: libx264, audio: aac, fps: 24
2. Concatenates all clips into one MP4
3. Output: `{ViralTitle}.mp4` in the story folder

### 字幕設定

字幕預設啟用，自動從 `story.txt` 讀取每幕旁白。使用 PIL 渲染以確保 CJK 相容性。

```bash
# 預設（自動偵測系統中文字型）
PYTHONIOENCODING=utf-8 python scripts/generate_video.py <output_dir>

# 停用字幕
PYTHONIOENCODING=utf-8 python scripts/generate_video.py <output_dir> --no-subtitles

# 指定字型與大小
PYTHONIOENCODING=utf-8 python scripts/generate_video.py <output_dir> --subtitle-font "C:/Windows/Fonts/kaiu.ttf" --subtitle-size 56
```

字幕樣式：白色文字 + 2px 黑色陰影 → 半透明黑底（alpha=160）橫條 → 置於影片底部。

### Ken Burns Implementation

Uses moviepy `CompositeVideoClip` with:
- Black background at original image size
- Oversized image (resized with time-varying lambda)
- Position offset (time-varying for pan)
- Result composited to fixed output size

## Output Directory Structure

```
output/{ViralTitle}/
├── story.txt              ← 30-panel story adaptation
├── youtube.txt            ← YouTube title + description + tags
├── prompt.xlsx            ← T2I/I2V prompts + narration + emotion
├── emotions.json          ← Per-panel emotion config
├── 001.jpg ... 030.jpg    ← 30 panel images
├── 001.wav ... 030.wav    ← TTS narration audio (with emotion)
├── 001.mp4 ... 030.mp4    ← Individual Ken Burns animated clips
└── {ViralTitle}.mp4       ← Final combined video
```

## Scripts

All scripts live in the `scripts/` subdirectory. They accept `output_dir` (the story folder path) as a parameter where applicable.

| Script | Purpose | Dependencies |
|--------|---------|-------------|
| `generate_content.py` | Story adaptation + prompt generation | openpyxl |
| `generate_images.py` | ComfyUI image generation (dynamic resolution via `--width`/`--height`) | requests, json |
| `generate_tts.py` | IndexTTS2 narration audio (pinyin G2P + correction fallback) | requests, pypinyin (選用) |
| `generate_video.py` | Ken Burns clips + final MP4 | moviepy (2.x), numpy |

## Design Decisions & Why

- **Panel count** defaults to 30, which provides enough coverage for a narrative arc (setup → conflict → resolution) with room for character development. Fewer panels compress the story, more panels dilute quality. Users can override.
- **Claymation style** works well for consistent character rendering across prompts. If the user wants a different visual style, mention it in the T2I prompt body.
- **English T2I prompts** produce more reliable results with most image models. Include Chinese versions in the xlsx for reference.
- **Random Ken Burns effects** prevent visual monotony across 30 consecutive clips. The `random.seed(42)` ensures reproducibility.
- **Resume support** (skip existing files) is critical since generation takes 30+ minutes total.

## Troubleshooting

### ComfyUI hangs
- Check queue: `GET /queue` — if running=1 and pending>0, wait
- If a prompt never completes, check the ComfyUI terminal for CUDA OOM errors
- Reduce resolution in the workflow JSON if needed

### IndexTTS2 returns 500
- The `spk_audio_prompt` parameter must reference a valid audio file on the server
- Use `/upload_speaker` first to cache the speaker embedding, then use `/tts_cached` with the returned `speaker_id`

### Chinese pronunciation errors (多音字誤讀)
- **Root fix**: Install `pypinyin` and use `--pinyin` mode — G2P conversion eliminates all polyphone ambiguity at once.
- **Diagnose first**: Run `--check-polyphones` to see every polyphonic character and its predicted reading before generation.
- **If IndexTTS2 doesn't accept pinyin**: Its text encoder may be character-only. Fall back to `tts_corrections.json` for known cases, and report new mispronunciations to add to the dictionary.
- **Alternative**: Consider switching to a TTS engine with native Chinese polyphone support (Azure TTS, Edge TTS, etc.) if IndexTTS2's polyphone handling is insufficient for your use case.

### moviepy errors
- Ensure moviepy 2.x is installed (`pip install moviepy numpy`)
- If `ImageClip(size=..., color=...)` fails, use `ImageClip(numpy.zeros(...))` instead
