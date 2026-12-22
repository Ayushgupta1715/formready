"""Add a natural neural English voiceover synced frame-by-frame to FormReady's live demo.

Uses `edge-tts` (`en-US-AndrewNeural`), captures exact live scenes from the running
local workbench (http://127.0.0.1:8080), measures each narration clip with `ffprobe`,
matches every scene's duration to its voiceover (+ breathing pause), and encodes a
universally playable 1080p H.264 + AAC MP4 via `ffmpeg`.

Output:
    demo/formready_demo_voiced.mp4
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from gtts import gTTS
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from demo.record_video import (  # noqa: E402
    ACCENT,
    FPS,
    RED,
    URL,
    _draw_closing_card,
    _draw_title_card,
    _overlay_caption,
)

OUT_MP4 = ROOT / "demo" / "formready_demo_voiced.mp4"
VOICE_SPEED = 1.18  # Crisp, natural launch-video pacing (atempo preserves pitch!)

SCENES: list[tuple[str, str]] = [
    (
        "00_title",
        "Meet FormReady — a local, privacy-first OpenClaw agent that keeps your exam, job, and visa forms ready, even when the official notice changes.",
    ),
    (
        "01_enroll",
        "Step one: enroll an official notice and your raw files. FormReady validates everything locally — flagging wrong format, size, dimensions, and missing DPI. Originals are never touched.",
    ),
    (
        "02_fix",
        "Step two: auto-fix locally. It crops to exact pixels, embeds DPI, and compresses into the exact kilobyte window — completely offline.",
    ),
    (
        "02b_wipe",
        "Drag the wipe slider to inspect every fix side by side.",
    ),
    (
        "03_approve",
        "Step three: a human approval gate. Approve the staged copies, and every check turns green — your form is ready.",
    ),
    (
        "04_heartbeat",
        "Step four: OpenClaw's heartbeat checks the notice hash in the background. Nothing changed? It replies NO REPLY — zero spam.",
    ),
    (
        "05_corrigendum",
        "Step five: Corrigendum two drops. FormReady catches the exact rule diff — photo limit halved, white background mandatory — flips Ready to Not Ready, and auto-re-fixes the photo right away.",
    ),
    (
        "06_trace",
        "Under the hood, every deterministic tool call is traced with real millisecond timings.",
    ),
    (
        "07_blurry",
        "And when a photo is blurry or the background is dark, FormReady refuses to fake it — flagging retake required instead.",
    ),
    (
        "09_close",
        "Built native for OpenClaw with SOUL, AGENTS, HEARTBEAT, MEMORY, and a ClawHub-ready skill. Check out FormReady on GitHub.",
    ),
]


def _ffprobe_duration(path: Path) -> float:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        raise RuntimeError("ffprobe not found in PATH")
    res = subprocess.run(
        [
            ffprobe, "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    return float(res.stdout.strip())


def _generate_voice_clips(audio_dir: Path) -> dict[str, tuple[Path, float]]:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg not found in PATH")
    results: dict[str, tuple[Path, float]] = {}
    for key, text in SCENES:
        raw_mp3 = audio_dir / f"{key}_raw.mp3"
        fast_mp3 = audio_dir / f"{key}.mp3"
        gTTS(text=text, lang="en", tld="com", slow=False).save(str(raw_mp3))
        # Apply pitch-preserving speed-up + gentle loudness normalization for crisp broadcast sound
        subprocess.run(
            [
                ffmpeg, "-y", "-i", str(raw_mp3),
                "-af", f"atempo={VOICE_SPEED},loudnorm=I=-16:TP=-1.5:LRA=11",
                "-c:a", "libmp3lame", "-q:a", "2",
                str(fast_mp3),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        dur = _ffprobe_duration(fast_mp3)
        results[key] = (fast_mp3, dur)
        print(f"  [TTS] {key}: {dur:.2f}s", flush=True)
    return results


def _capture_scene_images(work_dir: Path) -> dict[str, Path]:
    raw_dir = work_dir / "raw"
    cap_dir = work_dir / "cap"
    raw_dir.mkdir(parents=True, exist_ok=True)
    cap_dir.mkdir(parents=True, exist_ok=True)

    images: dict[str, Path] = {}
    t_png = cap_dir / "00_title.png"
    c_png = cap_dir / "09_close.png"
    _draw_title_card(t_png)
    _draw_closing_card(c_png)
    images["00_title"] = t_png
    images["09_close"] = c_png

    with sync_playwright() as p:
        try:
            browser = p.chromium.launch(channel="chrome", headless=True)
        except Exception:
            browser = p.chromium.launch(channel="msedge", headless=True)

        context = browser.new_context(viewport={"width": 1440, "height": 810}, device_scale_factor=1.333)
        page = context.new_page()
        page.goto(URL, wait_until="networkidle")
        page.wait_for_timeout(400)

        def snap(key: str, badge: str, head: str, sub: str, color: tuple[int, int, int]) -> None:
            raw = raw_dir / f"{key}.png"
            out = cap_dir / f"{key}.png"
            page.screenshot(path=str(raw))
            _overlay_caption(raw, out, badge, head, sub, badge_color=color)
            images[key] = out

        page.click("button:has-text('SSC Notice v1')")
        page.wait_for_timeout(500)
        snap(
            "01_enroll", "STEP 1 · ENROLL",
            "Reads official notice & audits every doc locally",
            "Raw PNG (8.7 KB, 900×900, no DPI) & signature flagged NOT READY. Original files are never modified.",
            RED,
        )

        page.click("button:has-text('Auto-Fix Locally')")
        page.wait_for_timeout(600)
        page.evaluate("applyWipe(35)")
        page.wait_for_timeout(200)
        snap(
            "02_fix", "STEP 2 · AUTO-FIX",
            "Fixes format, crop, DPI & exact KB range — 100% offline",
            "Smart-cropped 900×900 PNG → 276×354 JPEG at 200 DPI (54.0 KB). Drag slider to verify before approving.",
            (180, 83, 9),
        )

        page.evaluate("applyWipe(72)")
        page.wait_for_timeout(200)
        snap(
            "02b_wipe", "STEP 2 · INSPECT",
            "Real Before / After wipe slider + exact metrics",
            "Originals stay safe until you approve. Fixed candidates live in vault/staged/<form_id>/.",
            (180, 83, 9),
        )

        page.click("button:has-text('Approve Staged')")
        page.wait_for_timeout(500)
        page.evaluate("applyWipe(50)")
        page.wait_for_timeout(150)
        snap(
            "03_approve", "STEP 3 · APPROVE",
            "Human approval gate promotes files → Form is READY",
            "All photo, signature & ID PDF checks pass green. SHA-256 notice watcher is now live.",
            (22, 101, 52),
        )

        page.click("button:has-text('Heartbeat Check')")
        page.wait_for_timeout(500)
        snap(
            "04_heartbeat", "STEP 4 · HEARTBEAT",
            "OpenClaw HEARTBEAT.md stays silent when unchanged",
            "SHA-256 unchanged → returns NO_REPLY. Zero spam, minimal token usage.",
            ACCENT,
        )

        page.click("button:has-text('Simulate Corrigendum #2')")
        page.wait_for_timeout(700)
        snap(
            "05_corrigendum", "STEP 5 · CORRIGENDUM",
            "Rule changed? Instant READY → NOT READY alert + diff",
            "Photo limit tightened 100 KB → 50 KB & white BG mandatory. FormReady auto-re-fixed photo into staging.",
            RED,
        )

        page.click("#tab-trace")
        page.wait_for_timeout(350)
        snap(
            "06_trace", "UNDER THE HOOD",
            "Every local tool call traced with real ms timings",
            "parse_notice(), audit_form(), fix_image_document(), heartbeat.watch_check(), corrigendum_detected().",
            ACCENT,
        )

        page.click("button:has-text('US Passport (Blurry Test)')")
        page.wait_for_timeout(550)
        snap(
            "07_blurry", "HONEST GUARDRAIL",
            "Never fakes blurry photos or cuts out bad backgrounds",
            "Global US Passport 2×2 in preset flags sharpness 2.2 (min 42) as RETAKE REQUIRED instead of guessing.",
            RED,
        )

        page.click("button:has-text('SSC Notice v1')")
        page.wait_for_timeout(200)
        browser.close()

    return images


def _mux_voiced_video(
    images: dict[str, Path],
    audio: dict[str, tuple[Path, float]],
    out_mp4: Path,
) -> float:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg not found in PATH")

    total = 0.0
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        segs: list[Path] = []
        for idx, (key, _) in enumerate(SCENES):
            img_path = images[key]
            mp3_path, voice_dur = audio[key]
            # Crisp 0.25s lead-in + 0.55s breathing pause after each sentence
            lead_in = 0.25
            seg_dur = round(lead_in + voice_dur + 0.55, 3)
            if key == "09_close":
                seg_dur += 0.6
            total += seg_dur

            seg = tmp / f"seg_{idx:02d}.mp4"
            fade = min(0.32, seg_dur * 0.14)
            fade_out = max(0.0, seg_dur - fade)
            vf = f"fade=t=in:st=0:d={fade:.2f},fade=t=out:st={fade_out:.2f}:d={fade:.2f},format=yuv420p"
            af = f"adelay={int(lead_in * 1000)}|{int(lead_in * 1000)},apad=whole_dur={seg_dur:.3f},aresample=48000"

            subprocess.run(
                [
                    ffmpeg, "-y",
                    "-loop", "1", "-t", f"{seg_dur:.3f}", "-i", str(img_path),
                    "-i", str(mp3_path),
                    "-vf", vf,
                    "-af", af,
                    "-t", f"{seg_dur:.3f}",
                    "-r", str(FPS),
                    "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "192k", "-ac", "2",
                    str(seg),
                ],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            segs.append(seg)

        list_txt = tmp / "concat.txt"
        list_txt.write_text("\n".join(f"file '{p.as_posix()}'" for p in segs), encoding="utf-8")
        subprocess.run(
            [
                ffmpeg, "-y",
                "-f", "concat", "-safe", "0", "-i", str(list_txt),
                "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k", "-ac", "2",
                "-movflags", "+faststart",
                str(out_mp4),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    return total


def main() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        print(f"Generating voiceover (gTTS en-US, speed={VOICE_SPEED}x, loudnorm -16 LUFS) ...", flush=True)
        audio_dir = tmp / "audio"
        audio_dir.mkdir(exist_ok=True)
        audio = _generate_voice_clips(audio_dir)
        print("Capturing live workbench scenes ...")
        images = _capture_scene_images(tmp)
        print(f"Encoding voiced 1080p MP4 -> {OUT_MP4} ...")
        total = _mux_voiced_video(images, audio, OUT_MP4)
    size_mb = OUT_MP4.stat().st_size / (1024 * 1024)
    print(f"DONE: {OUT_MP4} ({size_mb:.2f} MB, {total:.1f}s, 1920x1080 @ {FPS}fps, AAC 192k)")


if __name__ == "__main__":
    main()
