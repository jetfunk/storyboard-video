#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
IndexTTS2 Audio Generator（拼音 G2P 預設啟用 — 字幕安全）

Reads narrations from story.txt, converts to pinyin via pypinyin (default),
generates WAV files using IndexTTS2 API.

關鍵設計：拼音模式只改變送給 TTS 的「讀音」，不改變旁白原文。
         字幕仍使用原始漢字，與聲音完全對應。

Usage:
  # 預設：自動拼音模式（若已安裝 pypinyin）
  python generate_tts.py <output_dir> --voice <ref.flac>

  # 強制拼音模式
  python generate_tts.py <output_dir> --pinyin --voice <ref.flac>

  # 拼音格式指定
  python generate_tts.py <output_dir> --pinyin --pinyin-style tone

  # 多音字掃描（預覽，不生成音檔）
  python generate_tts.py <output_dir> --check-polyphones

  # 若 IndexTTS2 不吃拼音，關閉拼音模式（純漢字）
  python generate_tts.py <output_dir> --no-pinyin --voice <ref.flac>

  # 文字校正模式（⚠ 會改變文字，字幕可能不同步）
  python generate_tts.py <output_dir> --no-pinyin --corrections tts_corrections.json --voice <ref.flac>
"""

import sys, os, re, json, requests

API_BASE = "http://host.docker.internal:8002"

# ---------------------------------------------------------------------------
# 情緒對照表（8 維向量 → IndexTTS2 emo_vector）
# 經實測確認的維度對應：
#   dim0=快樂, dim1=生氣, dim2=傷心, dim3=恐懼,
#   dim4=興奮, dim5=正常, dim6=驚訝, dim7=厭惡
# ---------------------------------------------------------------------------
EMOTION_MAP = {
    "neutral":   [0, 0, 0, 0, 0, 1, 0, 0],
    "happy":     [1, 0, 0, 0, 0, 0, 0, 0],
    "sad":       [0, 0, 1, 0, 0, 0, 0, 0],
    "angry":     [0, 1, 0, 0, 0, 0, 0, 0],
    "fearful":   [0, 0, 0, 1, 0, 0, 0, 0],
    "surprised": [0, 0, 0, 0, 0, 0, 1, 0],
    "disgusted": [0, 0, 0, 0, 0, 0, 0, 1],
    "excited":   [0.7, 0, 0, 0, 0.3, 0, 0, 0],
    "calm":      [0, 0, 0, 0, 0, 0.7, 0, 0.3],
    "serious":   [0, 0.3, 0, 0, 0, 0.7, 0, 0],
    "curious":   [0.3, 0, 0, 0, 0.2, 0, 0.5, 0],
}
EMOTION_DEFAULT = "neutral"

# ---------------------------------------------------------------------------
# pypinyin（選用依賴）
# ---------------------------------------------------------------------------
_HAS_PYPINYIN = False
_pinyin_fn = None
_POLYPHONE_CHARS = set()

try:
    from pypinyin import pinyin, Style, load_phrases_dict

    _HAS_PYPINYIN = True
    _pinyin_fn = pinyin
    _load_phrases = load_phrases_dict

    # 建立多音字集合（用於掃描報告）
    try:
        from pypinyin.pinyin_dict import pinyin_dict
        for ch, readings in pinyin_dict.pinyin_dict.items():
            if isinstance(readings, tuple) and len(readings) > 1:
                _POLYPHONE_CHARS.add(chr(ch))
    except Exception:
        _POLYPHONE_CHARS = set(
            "著了得地的便重行調傳率還會樂長種只中少數幾處別當相應"
            "把被打倒好乾將強教正大空要興都更沒假問覺稱說看"
        )
except ImportError:
    _load_phrases = None
    pass

# pypinyin style 對照
_PINYIN_STYLES = {
    "tone3": Style.TONE3,       # jie1 zhe5
    "tone":  Style.TONE,        # jiē zhe
    "tone2": Style.TONE2,       # jiē zhe (alt)
    "normal": Style.NORMAL,     # jie zhe
    "initials": Style.INITIALS, # j zh
    "first":  Style.FIRST_LETTER,  # j z
} if _HAS_PYPINYIN else {}

# ---------------------------------------------------------------------------
# 預設檔案路徑
# ---------------------------------------------------------------------------
_DEFAULT_CORRECTIONS = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "references", "indextts2", "tts_corrections.json"
)
_DEFAULT_PHRASES = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "references", "indextts2", "phrases_dict.json"
)

_SUBTITLE_WARNING = """
╔══════════════════════════════════════════════════════════════╗
║  ⚠ 文字校正模式已啟用                                        ║
║                                                              ║
║  校正會「替換原文詞彙」（如「接著」→「接下來」），             ║
║  這會導致字幕文字與 TTS 語音不一致。                           ║
║                                                              ║
║  ✅ 若需字幕一致，請改用拼音模式：                             ║
║     pip install pypinyin                                     ║
║     python generate_tts.py <dir> --pinyin --voice <ref>      ║
║                                                              ║
║  拼音模式只改變讀音，不改變文字，字幕與聲音完全對應。          ║
╚══════════════════════════════════════════════════════════════╝
"""


# ===================================================================
# 文字校正（⚠ 非預設，必須 explicit --corrections 才會啟用）
# ===================================================================

def load_corrections(corrections_path):
    """Load pronunciation correction rules from a JSON file."""
    if not corrections_path or not os.path.exists(corrections_path):
        return []
    with open(corrections_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    entries = data.get("corrections", [])
    rules = []
    for entry in entries:
        pattern = entry.get("pattern", "")
        replacement = entry.get("replacement", "")
        if pattern and replacement:
            try:
                rules.append((re.compile(pattern), replacement, entry.get("reason", "")))
            except re.error as e:
                print(f"  ⚠ 無效的正則式 '{pattern}': {e}")
    return rules


def apply_corrections(text, rules):
    """Apply pronunciation correction rules to text."""
    corrected = text
    changes = []
    for regex, replacement, reason in rules:
        matches = list(regex.finditer(corrected))
        if matches:
            corrected = regex.sub(replacement, corrected)
            for m in matches:
                changes.append((m.group(), replacement, reason))
    return corrected, changes


# ===================================================================
# 拼音轉換（預設模式 — 字幕安全）
# ===================================================================

def load_phrases_dict(phrases_path):
    """
    從 JSON 載入自訂片語詞典並註冊到 pypinyin。
    回傳載入的片語數量。若 pypinyin 不可用或檔案不存在，回傳 0。
    """
    if not _HAS_PYPINYIN or _load_phrases is None:
        return 0
    if not phrases_path or not os.path.exists(phrases_path):
        return 0
    with open(phrases_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    phrases = data.get("phrases", {})
    if phrases:
        _load_phrases(phrases)
    return len(phrases)


def text_to_pinyin(text, style="tone3"):
    """
    使用 pypinyin 將中文文字轉為拼音字串。
    只改變讀音，不改變原文——字幕仍用原始漢字。

    style: tone3 | tone | tone2 | normal | initials | first
    """
    if not _HAS_PYPINYIN:
        raise RuntimeError("拼音模式需要 pypinyin。請執行: pip install pypinyin")

    p_style = _PINYIN_STYLES.get(style, Style.TONE3)
    segments = _pinyin_fn(text, style=p_style, heteronym=False, errors="ignore")

    result_parts = []
    for i, seg in enumerate(segments):
        if i >= len(text):
            break
        if seg:
            result_parts.append(seg[0])
        else:
            # 非中文字元（數字、英文、標點、空白）→ 保留原文
            # IndexTTS2 可處理混合拼音+數字+英文，不會被略過
            result_parts.append(text[i])

    return " ".join(result_parts)


def detect_polyphones(text):
    """掃描文字中所有多音字，回傳 [(字元, 正確拼音), ...]"""
    if not _HAS_PYPINYIN:
        return []
    results = []
    segments = _pinyin_fn(text, style=Style.TONE3, heteronym=False, errors="ignore")
    for i, seg in enumerate(segments):
        if i >= len(text):
            break
        if text[i] in _POLYPHONE_CHARS and seg:
            results.append((text[i], seg[0]))
    return results


def print_polyphone_report(narrations):
    """列印所有旁白中的多音字報告。"""
    print("=" * 60)
    print("  多音字掃描報告（拼音為 pypinyin 消歧後的預測讀音）")
    print("=" * 60)

    total_polyphones = 0
    for i, text in enumerate(narrations):
        panel = i + 1
        found = detect_polyphones(text)
        if not found:
            continue
        total_polyphones += len(found)
        print(f"\n【第{panel}幕】({len(found)} 個多音字)")
        display = text[:120] + ("..." if len(text) > 120 else "")
        print(f"  {display}")
        print("  ", end="")
        for char, py in found:
            print(f"「{char}」→ {py}  ", end="")
        print()

    affected = sum(1 for t in narrations if detect_polyphones(t))
    print(f"\n共 {total_polyphones} 個多音字，分布在 {affected} 幕中")
    if total_polyphones > 0 and _HAS_PYPINYIN:
        print("✅ 使用 --pinyin 模式即可一次解決，且字幕不受影響。")
    return total_polyphones


# ===================================================================
# 旁白解析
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
# IndexTTS2 API
# ===================================================================

def upload_voice(api, voice_path, name="narrator"):
    with open(voice_path, "rb") as f:
        r = requests.post(
            f"{api}/upload_speaker",
            files={"audio": (os.path.basename(voice_path), f, "audio/flac")},
            data={"speaker_name": name},
            timeout=30
        )
    if r.status_code == 200:
        data = r.json()
        print(f"Voice uploaded: {data.get('speaker_id')}")
        return data.get("speaker_id")
    else:
        print(f"Upload failed: {r.text[:200]}")
        return None


def load_emotions(output_dir):
    """
    Read emotions.json from output_dir.
    Returns dict mapping panel_number (1-based) → {emotion, emo_vector, emo_alpha}.
    Returns empty dict if file not found.
    """
    path = os.path.join(output_dir, "emotions.json")
    if not os.path.exists(path):
        return {}
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    result = {}
    for entry in data.get("panels", []):
        panel = entry.get("panel", 0)
        emo_name = entry.get("emotion", EMOTION_DEFAULT)
        strength = float(entry.get("emotion_strength", 1.0))
        vec = EMOTION_MAP.get(emo_name, EMOTION_MAP[EMOTION_DEFAULT])
        result[panel] = {
            "emotion": emo_name,
            "emo_vector": vec,
            "emo_alpha": max(0.0, min(1.0, strength))
        }
    return result


def generate_tts(api, text, speaker_id, output_path, timeout=300,
                 emo_vector=None, emo_alpha=None):
    payload = {"text": text, "speaker_id": speaker_id}
    if emo_vector is not None:
        payload["emo_vector"] = emo_vector
    if emo_alpha is not None:
        payload["emo_alpha"] = emo_alpha
    r = requests.post(
        f"{api}/tts_cached",
        json=payload,
        timeout=timeout
    )
    if r.status_code != 200:
        return False, f"HTTP {r.status_code}: {r.text[:200]}"
    ct = r.headers.get("Content-Type", "")
    if "audio" not in ct and "octet" not in ct:
        return False, f"bad Content-Type: {ct}"
    with open(output_path, "wb") as f:
        f.write(r.content)
    return True, len(r.content)


# ===================================================================
# 主流程
# ===================================================================

def generate(output_dir, api=API_BASE, speaker_id=None, voice_path=None,
             use_pinyin=None,     # None=auto, True=force, False=force off
             pinyin_style="tone3",
             corrections_path=None,  # None=不載入校正
             use_emotion=True,       # 是否讀取 emotions.json 並套用情緒
             tts_timeout=300,        # IndexTTS2 每段語音生成 timeout（秒）
             check_only=False):
    story_path = os.path.join(output_dir, "story.txt")
    if not os.path.exists(story_path):
        print(f"story.txt not found in {output_dir}")
        return

    narrations = parse_narrations(story_path)
    total = len(narrations)
    print(f"Found {total} narrations")

    # ── 多音字掃描模式 ──
    if check_only:
        if not _HAS_PYPINYIN:
            print("ERROR: 多音字掃描需要 pypinyin。請執行: pip install pypinyin")
            return
        print_polyphone_report(narrations)
        return

    # ── 載入自訂片語詞典（根治多音字誤讀） ──
    phrases_loaded = 0
    if _HAS_PYPINYIN:
        phrases_loaded = load_phrases_dict(_DEFAULT_PHRASES)
    if phrases_loaded > 0:
        print(f"載入 {phrases_loaded} 條自訂片語拼音")

    # ── 載入情緒設定 ──
    emotions = {}
    if use_emotion:
        emotions = load_emotions(output_dir)
    if emotions:
        # 統計情緒分布
        from collections import Counter
        dist = Counter(e["emotion"] for e in emotions.values())
        dist_str = "、".join(f"{k}×{v}" for k, v in dist.most_common())
        print(f"🎭 情緒設定: {dist_str}")

    # ── 決定拼音模式 ──
    if use_pinyin is None:
        # 自動：有 pypinyin 就啟用
        use_pinyin = _HAS_PYPINYIN

    # ── 決定文字校正模式 ──
    rules = []
    use_corrections = corrections_path is not None
    if use_corrections:
        rules = load_corrections(corrections_path)
        if rules:
            print(_SUBTITLE_WARNING)
        else:
            print("文字校正檔案為空或不存在，將使用原始文字")
            use_corrections = False

    # ── 顯示當前模式 ──
    poly_count = 0
    if _HAS_PYPINYIN:
        poly_count = sum(len(detect_polyphones(t)) for t in narrations)

    if use_pinyin:
        print(f"🔤 拼音模式（style={pinyin_style}）— 字幕安全 ✅")
        if poly_count > 0:
            print(f"   將消歧 {poly_count} 個多音字")
        print(f"   字幕仍使用原始漢字，與語音完全對應")
    elif use_corrections:
        print(f"⚠ 文字校正模式 — {len(rules)} 條規則，字幕可能不同步")
    else:
        if poly_count > 0:
            print(f"⚠ 純漢字模式 — 偵測到 {poly_count} 個多音字，可能被誤讀")
            if not _HAS_PYPINYIN:
                print(f"   建議: pip install pypinyin 後使用拼音模式")
        else:
            print(f"純漢字模式（未偵測到多音字）")

    # ── 上傳聲音 ──
    if speaker_id is None and voice_path:
        speaker_id = upload_voice(api, voice_path)
        if speaker_id is None:
            return
    if speaker_id is None:
        print("No speaker_id available. Use --voice to upload one.")
        return

    # ── 逐幕生成 ──
    ok_count = 0
    total_corrections = 0

    for i, text in enumerate(narrations):
        panel = i + 1
        outname = f"{panel:03d}.wav"
        outpath = os.path.join(output_dir, outname)

        if os.path.exists(outpath):
            print(f"[{panel:02d}/{total}] skip")
            ok_count += 1
            continue

        # ── 文字處理 ──
        final_text = text
        changes = []

        if use_pinyin:
            final_text = text_to_pinyin(text, style=pinyin_style)
        elif use_corrections:
            final_text, changes = apply_corrections(text, rules)
            total_corrections += len(changes)

        # ── 顯示變更 ──
        for orig, repl, reason in changes:
            print(f"  ✎ 「{orig}」→「{repl}」({reason})")
            print(f"     ⚠ 字幕將顯示「{orig}」但語音說「{repl}」")

        if use_pinyin and panel <= 3:
            preview = final_text[:100] + ("..." if len(final_text) > 100 else "")
            print(f"  🔤 [{panel:02d}] {preview}")

        # ── TTS ──
        emo = emotions.get(panel, {})
        emo_vec = emo.get("emo_vector")
        emo_alpha = emo.get("emo_alpha")
        emo_label = f" {emo['emotion']}" if emo else ""

        print(f"[{panel:02d}/{total}]{emo_label} gen..", end=" ", flush=True)
        ok, result = generate_tts(api, final_text, speaker_id, outpath,
                                  emo_vector=emo_vec, emo_alpha=emo_alpha,
                                  timeout=tts_timeout)
        if ok:
            print(f"OK ({result/1024:.0f}KB)")
            ok_count += 1
        else:
            print(f"FAIL: {result}")

    print(f"Done: {ok_count}/{total}")
    if use_pinyin:
        print("拼音模式 — 所有多音字已消歧，字幕與語音一致。")
    elif total_corrections > 0:
        print(f"⚠ 套用了 {total_corrections} 次文字替換，請確認字幕是否需要同步調整。")


# ===================================================================
# CLI
# ===================================================================

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(
        description="IndexTTS2 TTS — 拼音 G2P 預設啟用，字幕安全。",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
範例:
  %(prog)s ./output/story01 --voice ref.flac       # 預設拼音模式（字幕安全）
  %(prog)s ./output/story01 --check-polyphones      # 掃描多音字
  %(prog)s ./output/story01 --no-pinyin --voice ref.flac   # 純漢字（若 TTS 不吃拼音）
        """
    )
    parser.add_argument("output_dir", help="Story output directory (contains story.txt)")
    parser.add_argument("--api", default=API_BASE, help="IndexTTS2 API base URL")

    pinyin_group = parser.add_mutually_exclusive_group()
    pinyin_group.add_argument("--pinyin", action="store_true", default=None,
                              help="強制拼音模式")
    pinyin_group.add_argument("--no-pinyin", action="store_false", dest="pinyin",
                              help="關閉拼音，使用純漢字")

    parser.add_argument("--pinyin-style", default="tone3",
                        choices=list(_PINYIN_STYLES.keys()) if _PINYIN_STYLES else ["tone3"],
                        help="拼音格式 (預設 tone3)")

    parser.add_argument("--speaker_id", help="Cached speaker ID")
    parser.add_argument("--voice", help="Reference voice file (.wav/.flac)")
    parser.add_argument("--corrections", default=None,
                        help="⚠ 文字校正 JSON 路徑（會改變原文，導致字幕不同步）")
    parser.add_argument("--check-polyphones", action="store_true",
                        help="掃描多音字並顯示預測讀音（不生成音檔）")
    parser.add_argument("--no-emotion", action="store_false", dest="use_emotion",
                        help="停用情緒控制（忽略 emotions.json）")
    parser.add_argument("--timeout", type=int, default=300,
                        help="TTS 每段語音生成 timeout 秒數（預設 300）")
    args = parser.parse_args()

    if args.check_polyphones:
        generate(args.output_dir, api=args.api, check_only=True)
    else:
        generate(
            args.output_dir,
            api=args.api,
            speaker_id=args.speaker_id,
            voice_path=args.voice,
            use_pinyin=args.pinyin,
            pinyin_style=args.pinyin_style,
            corrections_path=args.corrections,
            use_emotion=args.use_emotion,
            tts_timeout=args.timeout,
        )
