#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ComfyUI Storyboard Image Generator

Reads prompt.xlsx from output_dir, sends each T2I prompt to ComfyUI,
and saves images as 001.jpeg, 002.jpg ... NNN.jpg.

Usage:
  python generate_images.py <output_dir> --workflow <comfyui_workflow.json> [--api http://127.0.0.1:8188]
"""

import sys, os, json, time, copy, random, requests

COMFY_API = "http://127.0.0.1:8188"


def load_prompts(xlsx_path):
    """Extract T2I prompts from prompt.xlsx (column 2 or 3)."""
    import openpyxl
    wb = openpyxl.load_workbook(xlsx_path)
    ws = wb.active
    prompts = []
    for row in ws.iter_rows(min_row=2, values_only=True):
        if row[0] is not None:
            # Prefer English (col 3), fallback to Chinese (col 2)
            text = (row[2] or row[1] or "").strip()
            if text:
                prompts.append(text)
    return prompts


def wait_for_image(api, prompt_id, timeout=300):
    start = time.time()
    while time.time() - start < timeout:
        try:
            r = requests.get(f"{api}/history/{prompt_id}", timeout=10)
            if r.status_code == 200:
                data = r.json()
                if prompt_id in data:
                    for nid in data[prompt_id].get("outputs", {}):
                        for imgs in data[prompt_id]["outputs"][nid].values():
                            if isinstance(imgs, list):
                                for img in imgs:
                                    if isinstance(img, dict) and "filename" in img:
                                        return img["filename"], img.get("subfolder", "")
        except Exception:
            pass
        time.sleep(3)
    return None, "timeout"


def download_image(api, filename, subfolder, outpath):
    params = {"filename": filename}
    if subfolder:
        params["subfolder"] = subfolder
    r = requests.get(f"{api}/view", params=params, timeout=30)
    if r.status_code == 200:
        with open(outpath, "wb") as f:
            f.write(r.content)
        return True
    return False


def _find_nodes(workflow):
    """Auto-detect text, seed, resolution, and save nodes by class_type."""
    text_id, seed_id, res_id, save_id = None, None, None, None
    for nid, node in workflow.items():
        ct = node.get("class_type", "")
        ins = node.get("inputs", {})
        if "text" in ins and ("CLIPTextEncode" in ct or "String" in ct):
            text_id = nid
        if ("seed" in ins or "noise_seed" in ins) and ("KSampler" in ct or "RandomNoise" in ct):
            seed_id = nid
        if "width" in ins and "height" in ins and isinstance(ins.get("width"), (int, float)) and isinstance(ins.get("height"), (int, float)):
            res_id = nid
        if ct == "SaveImage":
            save_id = nid
    # Fallback: search for any node with 'text' or 'seed' inputs
    if not text_id:
        for nid, node in workflow.items():
            if "text" in node.get("inputs", {}):
                text_id = nid
                break
    if not seed_id:
        for nid, node in workflow.items():
            ins = node.get("inputs", {})
            if "seed" in ins or "noise_seed" in ins:
                seed_id = nid
                break
    if not res_id:
        for nid, node in workflow.items():
            ins = node.get("inputs", {})
            if "width" in ins and "height" in ins:
                res_id = nid
                break
    return text_id, seed_id, res_id, save_id


def generate(workflow_path, prompts, output_dir, api=COMFY_API,
             width=None, height=None):
    with open(workflow_path, "r", encoding="utf-8") as f:
        workflow = json.load(f)

    text_id, seed_id, res_id, save_id = _find_nodes(workflow)
    print(f"Detected: text={text_id}, seed={seed_id}, resolution={res_id}, save={save_id}")
    if width and height:
        print(f"Override resolution: {width}x{height}")

    if not text_id:
        print("ERROR: No text input node found in workflow")
        return

    base_seed = random.randint(0, 2**53)
    total = len(prompts)

    for i, text in enumerate(prompts):
        panel = i + 1
        outname = f"{panel:03d}.jpg"
        outpath = os.path.join(output_dir, outname)

        if os.path.exists(outpath):
            print(f"[{panel:02d}/{total}] skip (exists)")
            continue

        seed = base_seed + i
        wf = copy.deepcopy(workflow)

        # Set text prompt
        tn = wf.get(text_id)
        if tn and "inputs" in tn and "text" in tn["inputs"]:
            tn["inputs"]["text"] = text

        # Set seed
        if seed_id:
            sn = wf.get(seed_id)
            if sn and "inputs" in sn:
                if "noise_seed" in sn["inputs"]:
                    sn["inputs"]["noise_seed"] = seed
                elif "seed" in sn["inputs"]:
                    sn["inputs"]["seed"] = seed

        # Set resolution (width/height override)
        if res_id and width and height:
            rn = wf.get(res_id)
            if rn and "inputs" in rn:
                rn["inputs"]["width"] = width
                rn["inputs"]["height"] = height

        # Set filename prefix
        prefix = f"sb{seed % 1000000}"
        if save_id:
            sv = wf.get(save_id)
            if sv and "inputs" in sv and "filename_prefix" in sv["inputs"]:
                sv["inputs"]["filename_prefix"] = prefix

        # Queue prompt
        try:
            r = requests.post(f"{api}/prompt", json={"prompt": wf}, timeout=30)
        except requests.exceptions.ConnectionError:
            print(f"[{panel:02d}/{total}] ComfyUI not reachable at {api}")
            return

        if r.status_code != 200:
            print(f"[{panel:02d}/{total}] API error: {r.status_code}")
            continue

        pid = r.json().get("prompt_id")
        print(f"[{panel:02d}/{total}] q={pid[:8]}..", end=" ", flush=True)

        fn, sub = wait_for_image(api, pid)
        if fn is None:
            print("timeout")
            continue

        ok = download_image(api, fn, sub or "", outpath)
        if ok:
            sz = os.path.getsize(outpath)
            print(f"OK ({sz/1024:.0f}KB)")
        else:
            print("download fail")

        if i < total - 1:
            time.sleep(2)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("output_dir")
    parser.add_argument("--workflow", required=True)
    parser.add_argument("--api", default=COMFY_API)
    parser.add_argument("--width", type=int, help="Override image width (e.g. 1280 for 16:9)")
    parser.add_argument("--height", type=int, help="Override image height (e.g. 720 for 16:9)")
    args = parser.parse_args()

    xlsx = os.path.join(args.output_dir, "prompt.xlsx")
    if not os.path.exists(xlsx):
        print(f"prompt.xlsx not found in {args.output_dir}")
        sys.exit(1)

    prompts = load_prompts(xlsx)
    print(f"Loaded {len(prompts)} prompts from {xlsx}")
    generate(args.workflow, prompts, args.output_dir, args.api,
             width=args.width, height=args.height)
