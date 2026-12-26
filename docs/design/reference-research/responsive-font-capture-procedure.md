# Exact viewport and font capture procedure

**Status: BLOCKED in the current environment.** Local Chromium is missing, official download returned HTTP 403, and cloud Playwright does not expose viewport control. The following research-only procedure is provided for a working, authorized local Chromium; it is not evidence that these captures have been taken. Run in a private folder outside any Git worktree. No login, form submission, or data mutation. Do not publish screenshots without permission.

Use installed Playwright and its matching Chromium. Set headless Chromium to each actual width and height, device scale factor 1, capture public Persian landing and login with empty fields. Verify document dimensions, use CDP CSS.getPlatformFontsForNode instead of assuming font aliases. Platform fonts report actual fonts used by the selected DOM node; record glyph counts and distinguish custom fonts. Use representative Persian headings and mixed-script text on the real webpage (no content substitution). Inspect visually for overflow, clipping, RTL alignment and controls.

```python
from datetime import datetime, timezone
from pathlib import Path
import json
from playwright.sync_api import sync_playwright

OUT = Path.home() / "jobinja-reference-private-captures"
OUT.mkdir(exist_ok=True)
SIZES = [(1440,1000), (1280,800), (768,1024), (390,844), (360,800)]
ROUTES = {"landing": "https://applylink.ai/", "login": "https://applylink.ai/login"}
with sync_playwright() as pw:
    browser = pw.chromium.launch()
    for w, h in SIZES:
        context = browser.new_context(viewport={"width": w, "height": h}, device_scale_factor=1)
        page = context.new_page()
        for role, url in ROUTES.items():
            page.goto(url, wait_until="domcontentloaded")
            page.evaluate("document.fonts.ready.then(() => true)")
            page.locator("h1").first.wait_for(state="visible")
            cdp = context.new_cdp_session(page)
            cdp.send("DOM.enable")
            cdp.send("CSS.enable")
            root = cdp.send("DOM.getDocument")["root"]["nodeId"]
            selectors = ["h1", "h2", "main p", "label", "button"]
            fonts = {}
            for sel in selectors:
                node = cdp.send("DOM.querySelector", {"nodeId": root, "selector": sel})["nodeId"]
                if node:
                    fonts[sel] = cdp.send("CSS.getPlatformFontsForNode", {"nodeId": node})["fonts"]
            evidence = page.evaluate("""() => ({
              viewport: [innerWidth, innerHeight], dpr: devicePixelRatio,
              scrollWidth: document.documentElement.scrollWidth,
              direction: getComputedStyle(document.documentElement).direction,
              fonts: [...document.fonts].map(f => ({family:f.family, weight:f.weight, status:f.status})),
              elements: [...document.querySelectorAll('h1,h2,input,label,button,.warm-stat')].slice(0,20).map(e => {
                const c=getComputedStyle(e), r=e.getBoundingClientRect();
                return {tag:e.tagName,w:r.width,h:r.height,
                  fontFamily:c.fontFamily,fontSize:c.fontSize,fontWeight:c.fontWeight,
                  lineHeight:c.lineHeight,color:c.color,background:c.backgroundColor,
                  radius:c.borderRadius,padding:c.padding,gap:c.gap};
              })
            })""")
            assert evidence["viewport"] == [w,h]
            evidence.update(url=page.url, requested=url, platformFonts=fonts,
                            utc=datetime.now(timezone.utc).isoformat())
            stem = OUT / f"{role}-{w}x{h}"
            page.screenshot(path=str(stem)+".png", full_page=False)
            Path(str(stem)+".json").write_text(json.dumps(evidence, indent=2))
            cdp.detach()
        context.close()
    browser.close()
```

Record whether each result meets the target dimensions; if a route redirects, record actual destination. Inspect each image at native resolution. Document overflow when scrollWidth exceeds innerWidth, actual font family and glyph counts, and any remaining uncertainty. Preserve the existing capture IDs; assign new IDs only to newly taken captures. If Chromium fails, retain BLOCKED. Do not claim font coverage based solely on a loaded font inventory.
