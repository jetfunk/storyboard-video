# Storyboard Video Generator 🎬

將任何文章、新聞報導或敘事文字轉換為 **完整故事影片** 的 Claude Code Skill。

- 📖 文章 → 🎞️ 分鏡劇本 → 🖼️ AI 圖片 → 🎤 TTS 語音 → 🎥 MP4 影片

## Pipeline

```
Story → Content Generation → Image Gen (ComfyUI) → TTS Audio (IndexTTS2) → Video Assembly (Ken Burns) → MP4
```

1. **內容生成** — 將文章改編為 N 幕分鏡劇本（預設 30 幕），產出 T2I/I2V prompts、旁白、爆款標題
2. **圖片生成** — 透過 ComfyUI API 逐幕生成圖片（支援多種 workflow，含 FLUX、SD、Ovis 等）
3. **語音合成** — 透過 IndexTTS2 生成旁白語音，支援拼音 G2P 多音字修正 + 情緒向量控制
4. **影片組裝** — Ken Burns 動畫效果 + 字幕疊加 → 最終 MP4

## 目錄結構

```
storyboard-video/
├── SKILL.md                        ← Claude Code skill 定義
├── scripts/
│   ├── generate_content.py         ← 內容生成（故事改編 + prompts）
│   ├── generate_images.py          ← ComfyUI 圖片生成
│   ├── generate_tts.py             ← IndexTTS2 語音合成（拼音 G2P + 情緒控制）
│   └── generate_video.py           ← Ken Burns 動畫 + 字幕 + MP4 輸出
└── references/
    ├── comfyui/                    ← ComfyUI workflow JSON 範本
    │   ├── Z_Image文生图（gguf-Q8）.json
    │   ├── ERNIE-Image-Turbo+文生图.json
    │   ├── image_ovis_text_to_image.json
    │   └── image_flux2_klein_text_to_image.json
    └── indextts2/                  ← IndexTTS2 參考資源
        ├── examples/               ← 參考語音樣本（24 個）
        ├── tts_corrections.json    ← 多音字校正規則
        └── phrases_dict.json       ← pypinyin 自訂片語詞典（100+ 條）
```

## 依賴

| 元件 | 用途 | 安裝方式 |
|------|------|---------|
| Python 3.10+ | 所有腳本 | — |
| ComfyUI | 圖片生成 | [ComfyUI](https://github.com/comfyanonymous/ComfyUI) @ `127.0.0.1:8188` |
| IndexTTS2 | 語音合成 | Docker 或本地部署 |
| openpyxl | prompt.xlsx 輸出 | `pip install openpyxl` |
| requests | API 呼叫 | `pip install requests` |
| moviepy 2.x | 影片合成 | `pip install moviepy numpy` |
| pypinyin | 多音字 G2P 修正 | `pip install pypinyin`（選用，推薦） |

## 快速開始

```bash
# 1. 生成內容（故事 → 分鏡 + prompts）
PYTHONIOENCODING=utf-8 python scripts/generate_content.py

# 2. 生成圖片（需 ComfyUI 運行中）
PYTHONIOENCODING=utf-8 python scripts/generate_images.py output/<story_dir> \
    --workflow references/comfyui/Z_Image文生图（gguf-Q8）.json \
    --width 1280 --height 720

# 3. 生成語音（需 IndexTTS2 運行中）
PYTHONIOENCODING=utf-8 python scripts/generate_tts.py output/<story_dir> \
    --voice references/indextts2/examples/沉穩男聲.flac

# 4. 組裝影片
PYTHONIOENCODING=utf-8 python scripts/generate_video.py output/<story_dir>
```

## 功能特色

- 🎭 **情緒向量控制** — IndexTTS2 emo_vector：快樂、傷心、生氣、恐懼、驚訝、厭惡、興奮、平靜、嚴肅、好奇、中性
- 📐 **雙比例支援** — 16:9 橫式（YouTube）與 9:16 直式（Shorts/Reels/TikTok）
- 🔤 **拼音 G2P 多音字修正** — pypinyin 自動轉換，字幕安全（不改變原文）
- 🎬 **Ken Burns 動畫** — 9 種隨機運鏡（zoom in/out, pan left/right, 四角組合）
- 📝 **中文字幕** — 白字黑色陰影 + 半透明黑底，自動換行
- ⚡ **中斷續傳** — 已存在的圖片/音檔自動跳過
- 🎨 **多種 ComfyUI workflow** — FLUX、SD GGUF、Ovis、ERNIE-Image-Turbo

## 輸出結構

```
output/{影片標題}/
├── story.txt              ← N 幕故事改編文本
├── youtube.txt            ← YouTube 標題 + 描述 + 標籤
├── prompt.xlsx            ← T2I/I2V prompts + 旁白 + 情緒
├── emotions.json          ← 逐幕情緒設定
├── 001.jpg ... NNN.jpg    ← N 張分鏡圖片
├── 001.wav ... NNN.wav    ← N 段 TTS 語音
├── 001.mp4 ... NNN.mp4    ← N 段 Ken Burns 動畫片段
└── {影片標題}.mp4          ← 最終合併影片
```

## 語音樣本

`references/indextts2/examples/` 提供 24 個中文語音參考樣本：

| 類別 | 語音 |
|------|------|
| 台灣女聲 | voice_01 ~ voice_12 |
| 台灣男聲 | L01 ~ L15 |
| 中文描述 | 沉穩男聲、溫潤男聲、甜美女聲、活⼒女聲、溫暖少女、成熟女聲、淡雅女聲、少年男聲、不羈男聲、搞笑大爺、老年女聲、可愛兒童男聲、可愛兒童女聲、聰明兒童男聲 |

## License

MIT
