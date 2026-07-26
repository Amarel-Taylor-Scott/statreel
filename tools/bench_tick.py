#!/usr/bin/env python3
"""Per-frame engine cost IN THE SCENE (not the title card) at a given size."""
import sys, time
from pathlib import Path
from playwright.sync_api import sync_playwright

REEL = sys.argv[1]
N = int(sys.argv[2]) if len(sys.argv) > 2 else 30
W, H = (int(x) for x in (sys.argv[3] if len(sys.argv) > 3 else "1080x1920").split("x"))
url = Path(REEL).resolve().as_uri() + "?hud=0&autostart=1&fixedstep=1"
JS = """(function(n){
  const D = window.__DURATION__;
  window.__seek(D * 0.45);                 // mid-scene, past the crossfade
  window.__tick(1/60);
  const a = performance.now();
  for (let i = 0; i < n; i++) window.__tick(1/600);   // stay inside the scene
  return (performance.now() - a) / n;
})"""
with sync_playwright() as pw:
    b = pw.chromium.launch(channel="chrome", args=["--hide-scrollbars", "--force-color-profile=srgb",
        "--disable-background-timer-throttling", "--disable-renderer-backgrounding"])
    ctx = b.new_context(viewport={"width": W, "height": H}, device_scale_factor=1)
    page = ctx.new_page(); page.goto(url)
    page.wait_for_function("window.__READY__ === true", timeout=30000)
    page.evaluate("window.__start && window.__start()")
    ms = page.evaluate(JS, N)
    print(f"{Path(REEL).stem[:30]:32s} {W}x{H}: {ms:6.1f} ms/frame → {1000/ms:5.1f} fps realtime")
    ctx.close(); b.close()
