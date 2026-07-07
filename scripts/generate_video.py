#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Ken Burns Video Generator（含字幕疊加）

Saves individual clips as 001.mp4–NNN.mp4 in the story folder,
each with narration subtitles overlaid, then concatenates into final MP4.

Usage:
  python generate_video.py <output_dir> [--fps 24] [--vtitle "title"]
                                       [--no-subtitles] [--subtitle-font <path>]
                                       [--subtitle-size 48]
"""

import sys, os, re, glob, textwrap
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from moviepy import (
    ImageClip, AudioFileClip, CompositeVideoClip, VideoFileClip,
    concatenate_videoclips
)

random = __import__("random")
random.seed(42)

ZOOM_RANGE = 0.15
PAN_RANGE = 80
FPS = 24
EFFECTS = ["zoom_in", "zoom_out", "pan_left", "pan_right",
           "zoom_in_left", "zoom_in_right",
           "zoom_out_left", "zoom_out_right"]

# ── 中文字型（依 OS 自動偵測） ──
_CJK_FONT_CANDIDATES = [
    "C:/Windows/Fonts/msjh.ttc",   # 微軟正黑體 (Windows)
    "C:/Windows/Fonts/msyh.ttc",   # 微軟雅黑體 (Windows)
    "C:/Windows/Fonts/mingliu.ttc",# 細明體 (Windows)
    "C:/Windows/Fonts/kaiu.ttf",   # 標楷體 (Windows)
    "/System/Library/Fonts/PingFang.ttc",           # macOS
    "/System/Library/Fonts/Hiragino Sans GB.ttc",   # macOS
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",  # Linux
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",          # Linux
]


def _find_cjk_font():
    """Auto-detect an available CJK font."""
    for path in _CJK_FONT_CANDIDATES:
        if os.path.exists(path):
            return path
    return None


# ===================================================================
# 旁白解析（與 generate_tts.py 相同邏輯）
# ===================================================================

def parse_narrations(story_path):
    """Extract narration text from story.txt. Only collects text after the first【第X幕】marker."""
    narrations = []
    with open(story_path, "r", encoding="utf-8") as f:
        lines = f.readlines()
    current = []
    in_panels = False  # 只在進入第一個【第X幕】後才開始收集
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("【第") and "幕】" in stripped:
            if current:
                narrations.append("".join(current))
                current = []
            in_panels = True
        elif in_panels and stripped and not stripped.startswith("#") and not stripped.startswith("---"):
            current.append(stripped)
    if current:
        narrations.append("".join(current))
    return narrations


# ===================================================================
# 字幕渲染（PIL — 可靠處理 CJK）
# ===================================================================

def render_subtitle(text, video_width, font_path, font_size=48,
                    text_color=(255, 255, 255, 255),
                    bg_color=(0, 0, 0, 160),
                    padding=24, margin_x=60):
    """
    Render subtitle text as a semi-transparent RGBA image.
    Returns a numpy array suitable for ImageClip.

    - Auto-wraps long text to fit within video_width - 2*margin_x
    - Draws white text on a semi-transparent dark background bar
    - Bar spans full video width, positioned at bottom
    """
    font = ImageFont.truetype(font_path, font_size) if font_path else ImageFont.load_default()

    # ── 計算換行 ──
    # 用 PIL 測量字元寬度來估算每行最大字數
    test_char = "測"
    try:
        char_width = font.getbbox(test_char)[2]
    except AttributeError:
        # PIL >= 10.0 用 getbbox, 舊版用 getsize
        char_width = font.getsize(test_char)[0]  # type: ignore

    if char_width <= 0:
        char_width = font_size  # fallback

    max_chars_per_line = max(1, (video_width - 2 * margin_x) // char_width)

    # 手動換行（保留中英文混合）
    wrapped_lines = []
    for paragraph in text.split("\n"):
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        # 按字元數大致換行
        while len(paragraph) > max_chars_per_line:
            # 嘗試在標點處斷行
            split_at = max_chars_per_line
            for punct in "，。！？；：、」》":
                pos = paragraph.rfind(punct, 0, max_chars_per_line)
                if pos > max_chars_per_line // 2:
                    split_at = pos + 1
                    break
            wrapped_lines.append(paragraph[:split_at])
            paragraph = paragraph[split_at:]
        wrapped_lines.append(paragraph)

    if not wrapped_lines:
        wrapped_lines = [" "]

    # ── 量測文字區塊尺寸 ──
    line_heights = []
    line_widths = []
    for line in wrapped_lines:
        try:
            bbox = font.getbbox(line)
            lw = bbox[2] - bbox[0]
            lh = bbox[3] - bbox[1]
        except AttributeError:
            lw, lh = font.getsize(line)  # type: ignore
        line_widths.append(lw)
        line_heights.append(lh)

    max_line_w = max(line_widths) if line_widths else 0
    line_h = max(line_heights) if line_heights else font_size
    line_spacing = int(line_h * 0.3)
    total_text_h = len(wrapped_lines) * line_h + (len(wrapped_lines) - 1) * line_spacing

    # 字幕背景條高度
    bar_height = total_text_h + padding * 2

    # ── 建立 RGBA 圖片 ──
    img = Image.new("RGBA", (video_width, bar_height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # 半透明背景
    draw.rectangle([(0, 0), (video_width, bar_height)], fill=bg_color)

    # 逐行繪製文字（置中）
    y_offset = padding
    for i, line in enumerate(wrapped_lines):
        lw = line_widths[i]
        x = (video_width - lw) // 2
        # 文字陰影（增加可讀性）
        draw.text((x + 2, y_offset + 2), line, font=font, fill=(0, 0, 0, 200))
        # 主文字
        draw.text((x, y_offset), line, font=font, fill=text_color)
        y_offset += line_h + line_spacing

    return np.array(img)


def make_subtitle_clip(narration, duration, video_size, font_path, font_size, fps):
    """
    Create a subtitle clip positioned at the bottom of the video frame.
    """
    w, h = video_size
    subtitle_img = render_subtitle(narration, w, font_path, font_size)
    bar_h = subtitle_img.shape[0]

    clip = (ImageClip(subtitle_img)
            .with_duration(duration)
            .with_position(("center", h - bar_h)))
    return clip


# ===================================================================
# Ken Burns 動畫片段
# ===================================================================

def make_clip(image_path, audio_path, effect, w, h, fps=FPS,
              narration="", font_path=None, font_size=48):
    audio = AudioFileClip(audio_path)
    dur = audio.duration

    if effect == "zoom_in":
        sf = lambda t, d=dur: 1.0 + ZOOM_RANGE * (t / d)
        ox = lambda t: 0
        oy = lambda t: 0
    elif effect == "zoom_out":
        sf = lambda t, d=dur: 1.0 + ZOOM_RANGE * (1 - t / d)
        ox = lambda t: 0
        oy = lambda t: 0
    elif effect == "pan_left":
        sf = lambda t: 1.0
        ox = lambda t, d=dur: PAN_RANGE * (1 - t / d) - PAN_RANGE / 2
        oy = lambda t: 0
    elif effect == "pan_right":
        sf = lambda t: 1.0
        ox = lambda t, d=dur: PAN_RANGE * (t / d) - PAN_RANGE / 2
        oy = lambda t: 0
    elif effect == "zoom_in_left":
        sf = lambda t, d=dur: 1.0 + ZOOM_RANGE * (t / d)
        ox = lambda t, d=dur: -PAN_RANGE / 2 * (1 - t / d)
        oy = lambda t: 0
    elif effect == "zoom_in_right":
        sf = lambda t, d=dur: 1.0 + ZOOM_RANGE * (t / d)
        ox = lambda t, d=dur: PAN_RANGE / 2 * (t / d)
        oy = lambda t: 0
    elif effect == "zoom_out_left":
        sf = lambda t, d=dur: 1.0 + ZOOM_RANGE * (1 - t / d)
        ox = lambda t, d=dur: -PAN_RANGE / 2 * (1 - t / d)
        oy = lambda t: 0
    elif effect == "zoom_out_right":
        sf = lambda t, d=dur: 1.0 + ZOOM_RANGE * (1 - t / d)
        ox = lambda t, d=dur: PAN_RANGE / 2 * (t / d)
        oy = lambda t: 0
    else:
        sf = lambda t: 1.0
        ox = lambda t: 0
        oy = lambda t: 0

    # Ken Burns 動畫層
    img = (ImageClip(image_path).with_duration(dur)
           .resized(lambda t, s=sf: s(t))
           .with_position(lambda t: (ox(t), oy(t))))
    bg = ImageClip(np.zeros((h, w, 3), dtype=np.uint8), duration=dur)

    layers = [bg, img]

    # 字幕層
    if narration and font_path:
        sub = make_subtitle_clip(narration, dur, (w, h), font_path, font_size, fps)
        layers.append(sub)

    clip = CompositeVideoClip(layers, size=(w, h))
    clip = clip.with_audio(audio).with_fps(fps)
    return clip


# ===================================================================
# 標題取得
# ===================================================================

def get_viral_title(output_dir):
    yt_path = os.path.join(output_dir, "youtube.txt")
    if os.path.exists(yt_path):
        with open(yt_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                # 第一行非空行就是影片標題（可能包含【】YouTube 風格標記）
                if line and not line.startswith("【標籤】"):
                    # 去掉【】括號（YouTube 風格標題），保留內部文字
                    title = line.replace("【", "").replace("】", "").strip()
                    return title
    story_path = os.path.join(output_dir, "story.txt")
    if os.path.exists(story_path):
        with open(story_path, "r", encoding="utf-8") as f:
            title = f.readline().strip()
            if title:
                return title
    return "故事影片"


# ===================================================================
# 主流程
# ===================================================================

def generate(output_dir, fps=FPS, vtitle=None,
             use_subtitles=True, subtitle_font=None, subtitle_size=48):
    imgs = sorted(glob.glob(os.path.join(output_dir, "*.jpg")) +
                  glob.glob(os.path.join(output_dir, "*.jpeg")))
    auds = sorted(glob.glob(os.path.join(output_dir, "*.wav")))
    total = len(imgs)

    if not imgs:
        print(f"No images in {output_dir}")
        return
    if len(imgs) != len(auds):
        print(f"Mismatch: {len(imgs)} images vs {len(auds)} audio")
        return

    # ── 字型 ──
    font_path = None
    if use_subtitles:
        font_path = subtitle_font or _find_cjk_font()
        if font_path:
            print(f"字幕字型: {os.path.basename(font_path)}")
        else:
            print("⚠ 找不到中文字型，字幕已停用")
            use_subtitles = False

    # ── 載入旁白 ──
    narrations = []
    if use_subtitles:
        story_path = os.path.join(output_dir, "story.txt")
        if os.path.exists(story_path):
            narrations = parse_narrations(story_path)
        if len(narrations) != total:
            print(f"⚠ 旁白數量 ({len(narrations)}) 與圖片數量 ({total}) 不符，字幕可能錯位")
            if len(narrations) < total:
                narrations.extend([""] * (total - len(narrations)))
            else:
                narrations = narrations[:total]

    # ── 自動偵測圖片尺寸 ──
    with Image.open(imgs[0]) as tmp:
        w, h = tmp.size
    print(f"Image dimensions: {w}x{h}")

    # ── 生成獨立片段 ──
    print(f"Generating {total} clips...")
    loaded = []

    for i, (img, aud) in enumerate(zip(imgs, auds)):
        panel = i + 1
        clip_path = os.path.join(output_dir, f"{panel:03d}.mp4")
        narration = narrations[i] if i < len(narrations) else ""

        if os.path.exists(clip_path):
            print(f"  [{panel:02d}/{total}] skip")
            loaded.append(clip_path)
            continue

        effect = random.choice(EFFECTS)
        audio = AudioFileClip(aud)
        sub_hint = f" +sub" if narration else ""
        print(f"  [{panel:02d}/{total}] {effect} {audio.duration:.1f}s{sub_hint}..",
              end=" ", flush=True)

        clip = make_clip(img, aud, effect, w, h, fps,
                         narration=narration if use_subtitles else "",
                         font_path=font_path, font_size=subtitle_size)
        clip.write_videofile(clip_path, codec="libx264", audio_codec="aac",
                             fps=fps, logger=None)
        sz = os.path.getsize(clip_path)
        print(f"{sz // 1024}KB")
        clip.close()
        audio.close()
        loaded.append(clip_path)

    # ── 合併最終影片 ──
    print("Concatenating final video...")
    clips = []
    for path in loaded:
        clips.append(VideoFileClip(path))

    if not clips:
        print("No clips")
        return

    final = concatenate_videoclips(clips)

    title = vtitle or get_viral_title(output_dir)
    sanitized = re.sub(r'[\\/*?:"<>|]', "", title).strip()
    outpath = os.path.join(output_dir, f"{sanitized}.mp4")

    print(f"Writing {outpath}...")
    final.write_videofile(outpath, codec="libx264", audio_codec="aac", fps=fps)
    final.close()
    for c in clips:
        c.close()
    print("Done!")


# ===================================================================
# CLI
# ===================================================================

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(
        description="Generate Ken Burns video clips with narration subtitles."
    )
    parser.add_argument("output_dir")
    parser.add_argument("--fps", type=int, default=FPS)
    parser.add_argument("--vtitle")
    parser.add_argument("--no-subtitles", action="store_true",
                        help="Disable subtitle overlay")
    parser.add_argument("--subtitle-font",
                        help="Path to .ttf/.ttc font file for CJK subtitles")
    parser.add_argument("--subtitle-size", type=int, default=48,
                        help="Subtitle font size (default: 48)")
    args = parser.parse_args()
    generate(args.output_dir, args.fps, args.vtitle,
             use_subtitles=not args.no_subtitles,
             subtitle_font=args.subtitle_font,
             subtitle_size=args.subtitle_size)
