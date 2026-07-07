#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Storyboard Content Generator

Reads structured storyboard data (via JSON or stdin) and produces:
  - story.txt: N-panel adaptation with character sheet and narration
  - prompt.xlsx: T2I (ZH+EN), I2V prompts, narration per panel
  - youtube.txt: viral title + YouTube description + tags

Usage:
  # Structured JSON input (recommended):
  python generate_content.py <output_dir> --json <content.json>

  # Read raw story text from file, AI generates the rest (legacy):
  python generate_content.py <output_dir> <story_text_file>

JSON schema (--json mode):
  {
    "title": "故事標題",
    "viral_title": "YouTube 病毒式標題",
    "style": "claymation",
    "youtube_description": "影片描述...",
    "youtube_tags": ["tag1", "tag2", ...],
    "characters": [
      {"name": "主角", "description": "30歲男性，短黑髮，戴眼鏡，白色襯衫..."}
    ],
    "panels": [
      {
        "narration": "旁白文字...",
        "t2i_zh": "中文 T2I 提示詞",
        "t2i_en": "English T2I prompt",
        "i2v": "I2V prompt (optional)",
        "emotion": "happy",
        "emotion_strength": 0.8
      }
    ]
  }

Emotion values: neutral, happy, sad, angry, fearful, surprised, disgusted, excited, calm, serious
(emotion_strength 預設 1.0，範圍 0~1)
"""

import sys, os, json
import openpyxl
from openpyxl.styles import Font, Alignment, PatternFill, Border, Side


def write_story_txt(output_path, data):
    """Write story.txt with title, style, character sheet, and panels."""
    lines = []
    title = data.get("title", "未命名故事")
    style = data.get("style", "claymation")

    lines.append(f"# {title}")
    lines.append(f"風格：{style}")
    lines.append("")

    # Character sheet
    characters = data.get("characters", [])
    if characters:
        lines.append("## 角色設定")
        lines.append("")
        for ch in characters:
            name = ch.get("name", "未命名")
            desc = ch.get("description", "")
            lines.append(f"### {name}")
            lines.append(desc)
            lines.append("")

    # Panels with narration
    panels = data.get("panels", [])
    lines.append(f"## 分鏡（共 {len(panels)} 幕）")
    lines.append("")

    for i, panel in enumerate(panels):
        panel_num = i + 1
        # Build the panel header label
        # Use the field if provided, else generate it
        label = panel.get("label", "")
        if label:
            lines.append(f"【第{panel_num}幕】{label}")
        else:
            lines.append(f"【第{panel_num}幕】")
        narration = panel.get("narration", "")
        lines.append(narration)
        lines.append("")

    with open(output_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print(f"  [OK] story.txt ({len(panels)} panels)")


def write_prompt_xlsx(output_path, data):
    """Write prompt.xlsx with panel prompts and narration."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "分鏡提示詞"

    # Header style
    hfont = Font(bold=True, size=12, color="FFFFFF", name="Microsoft JhengHei")
    hfill = PatternFill(start_color="2F5496", end_color="2F5496", fill_type="solid")
    halign = Alignment(horizontal="center", vertical="center", wrap_text=True)
    thin_border = Border(
        left=Side(style="thin"), right=Side(style="thin"),
        top=Side(style="thin"), bottom=Side(style="thin")
    )

    headers = ["幕", "T2I 提示詞 (中文)", "T2I Prompt (English)", "I2V 提示詞", "旁白", "情緒", "強度"]
    for ci, h in enumerate(headers, 1):
        c = ws.cell(row=1, column=ci, value=h)
        c.font = hfont
        c.fill = hfill
        c.alignment = halign
        c.border = thin_border

    # Data rows
    panels = data.get("panels", [])
    for ri, panel in enumerate(panels):
        row_data = [
            ri + 1,
            panel.get("t2i_zh", ""),
            panel.get("t2i_en", ""),
            panel.get("i2v", ""),
            panel.get("narration", ""),
            panel.get("emotion", "neutral"),
            panel.get("emotion_strength", 1.0)
        ]
        for ci, val in enumerate(row_data, 1):
            c = ws.cell(row=ri + 2, column=ci, value=val)
            c.alignment = Alignment(wrap_text=True, vertical="top")
            c.border = thin_border
            c.font = Font(name="Microsoft JhengHei")

    # Column widths
    widths = [6, 48, 48, 38, 42, 10, 8]
    for i, w in enumerate(widths, 1):
        col_letter = openpyxl.utils.get_column_letter(i)
        ws.column_dimensions[col_letter].width = w

    # Row heights
    ws.row_dimensions[1].height = 30
    for ri in range(2, len(panels) + 2):
        ws.row_dimensions[ri].height = 80

    wb.save(output_path)
    print(f"  [OK] prompt.xlsx ({len(panels)} rows)")


def write_youtube_txt(output_path, data):
    """Write youtube.txt with viral title, description, and tags."""
    lines = []
    viral_title = data.get("viral_title", data.get("title", "精彩故事"))
    description = data.get("youtube_description", "")
    tags = data.get("youtube_tags", [])

    lines.append(viral_title)
    lines.append("")
    lines.append(description)
    lines.append("")

    if tags:
        lines.append("【標籤】")
        lines.append(" ".join(tags))

    with open(output_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print(f"  [OK] youtube.txt")


def write_emotions_json(output_path, data):
    """
    Write emotions.json — per-panel emotion config consumed by generate_tts.py.
    """
    panels = data.get("panels", [])
    entries = []
    for i, panel in enumerate(panels):
        entries.append({
            "panel": i + 1,
            "emotion": panel.get("emotion", "neutral"),
            "emotion_strength": panel.get("emotion_strength", 1.0)
        })
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump({"panels": entries}, f, ensure_ascii=False, indent=2)
    print(f"  [OK] emotions.json ({len(entries)} panels)")


def generate(output_dir, data):
    """
    Main entry point. `data` is a dict conforming to the JSON schema.

    Produces story.txt, prompt.xlsx, and youtube.txt in output_dir.
    """
    os.makedirs(output_dir, exist_ok=True)

    panels = data.get("panels", [])
    if not panels:
        print("ERROR: No panels found in input data.")
        return False

    print(f"Generating content in {output_dir}/ ...")
    write_story_txt(os.path.join(output_dir, "story.txt"), data)
    write_prompt_xlsx(os.path.join(output_dir, "prompt.xlsx"), data)
    write_youtube_txt(os.path.join(output_dir, "youtube.txt"), data)
    write_emotions_json(os.path.join(output_dir, "emotions.json"), data)
    print("Done.")
    return True


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="Generate storyboard content files from structured JSON."
    )
    parser.add_argument("output_dir", help="Output directory for generated files")
    parser.add_argument("story_file", nargs="?", help="(legacy) Raw story text file")
    parser.add_argument("--json", dest="json_file", help="Path to structured JSON content file")
    args = parser.parse_args()

    if args.json_file:
        # -- Structured JSON mode (recommended) --
        if not os.path.exists(args.json_file):
            print(f"ERROR: JSON file not found: {args.json_file}")
            sys.exit(1)
        with open(args.json_file, "r", encoding="utf-8") as f:
            data = json.load(f)
        generate(args.output_dir, data)

    elif args.story_file:
        # -- Legacy mode: raw story text --
        # In this mode we produce a minimal story.txt and a placeholder
        # prompt.xlsx so the downstream pipeline doesn't break.
        # The AI is expected to have pre-filled the JSON; this path exists
        # only for backward compatibility.
        if not os.path.exists(args.story_file):
            print(f"ERROR: Story file not found: {args.story_file}")
            sys.exit(1)
        with open(args.story_file, "r", encoding="utf-8") as f:
            raw_text = f.read()

        # Build minimal data structure
        lines = [l.strip() for l in raw_text.split("\n") if l.strip()]
        panels = []
        current_narration = []
        for line in lines:
            if line.startswith("【第") and "幕】" in line:
                if current_narration:
                    panels.append({"narration": "".join(current_narration)})
                    current_narration = []
            else:
                current_narration.append(line)
        if current_narration:
            panels.append({"narration": "".join(current_narration)})

        data = {
            "title": "故事改編",
            "viral_title": "精彩故事影片",
            "style": "claymation",
            "youtube_description": "",
            "youtube_tags": [],
            "characters": [],
            "panels": panels
        }
        generate(args.output_dir, data)

    else:
        print("Usage: generate_content.py <output_dir> --json <content.json>")
        print("   or: generate_content.py <output_dir> <story_text_file>  (legacy)")
        sys.exit(1)
