"""Research-only Playwright capture tool. Run outside Git; never publish its PNGs."""
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import argparse
import json
import re
import struct
from playwright.sync_api import sync_playwright

SIZES = ((1440, 1000), (1280, 800), (768, 1024), (390, 844), (360, 800))
ROUTES = {"landing": "https://applylink.ai/", "login": "https://applylink.ai/login"}
SAMPLES = {
    "persian-joins": "پژوهشگر فارسی، درخواست همکاری",
    "persian-arabic-variants": "کی ی ک ـ كي ي ك",
    "numerals": "۰۱۲۳۴۵۶۷۸۹ / ٠١٢٣٤٥٦٧٨٩ / 0123456789",
    "zwnj": "می‌روم، درخواست‌ها، هم‌کاری",
    "mixed-direction": "رزومه JobInja (CV-2026)، مرحله ۲",
    "diacritics": "عَلَم، مُتَقاضی، تَجربه",
}
METRICS = """() => {
 const data = (e) => {
   const c = getComputedStyle(e), r = e.getBoundingClientRect();
   const range = document.createRange(); range.selectNodeContents(e);
   return {tag:e.tagName,id:e.id||null,rect:[r.x,r.y,r.width,r.height],
     clientWidth:e.clientWidth,scrollWidth:e.scrollWidth,clientHeight:e.clientHeight,scrollHeight:e.scrollHeight,
     direction:c.direction,align:c.textAlign,display:c.display,visibility:c.visibility,
     fontFamily:c.fontFamily,fontSize:c.fontSize,fontWeight:c.fontWeight,lineHeight:c.lineHeight,
     margin:c.margin,padding:c.padding,gap:c.gap,radius:c.borderRadius,
     color:c.color,background:c.backgroundColor,overflowX:c.overflowX,
     textRects:[...range.getClientRects()].slice(0,30).map(a=>[a.x,a.y,a.width,a.height])};
 };
 const visible=e=>e.getBoundingClientRect().width>0&&e.getBoundingClientRect().height>0&&getComputedStyle(e).visibility!=='hidden';
 const selectors=['header','header nav','header button','h1','main','section','.warm-stat','footer','input','label','button[aria-expanded]'];
 const roles=Object.fromEntries(selectors.map(s=>[s,[...document.querySelectorAll(s)].filter(visible).slice(0,12).map(data)]));
 const outside=[...document.querySelectorAll('header,main,footer,section,h1,h2,input,button,.warm-stat')].filter(visible).filter(e=>{
   const r=e.getBoundingClientRect();return r.left<-.5||r.right>innerWidth+.5;
 }).slice(0,30).map(e=>{const r=e.getBoundingClientRect(); return {tag:e.tagName,id:e.id||null,left:r.left,right:r.right};});
 return {viewport:[innerWidth,innerHeight],dpr:devicePixelRatio,documentWidth:document.documentElement.scrollWidth,
 documentHeight:document.documentElement.scrollHeight,direction:getComputedStyle(document.documentElement).direction,
 fontFaces:[...document.fonts].map(f=>({family:f.family,weight:f.weight,status:f.status})),roles,outside};
}"""


def png_info(path):
    data = path.read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        raise ValueError(f"Not a PNG: {path.name}")
    return {"file": path.name, "pixels": list(struct.unpack(">II", data[16:24])),
            "sha256": sha256(data).hexdigest()}


def fonts_for(cdp, selectors):
    root = cdp.send("DOM.getDocument")["root"]["nodeId"]
    records = {}
    for selector in selectors:
        node = cdp.send("DOM.querySelector", {"nodeId": root, "selector": selector})["nodeId"]
        if not node:
            records[selector] = {"status": "NOT TESTED", "reason": "no matching node"}
            continue
        fonts = cdp.send("CSS.getPlatformFontsForNode", {"nodeId": node})["fonts"]
        records[selector] = {"status": "PASS — VERIFIED" if any(f.get("glyphCount", 0) > 0 for f in fonts) else "NOT TESTED",
                             "actualPlatformFonts": fonts}
    return records


def font_probe(page, cdp, stem):
    # Local transient fixture only, after genuine site captures. No form values or network write.
    page.evaluate("""samples => {
      const probe=document.createElement('section'); probe.id='jobinja-research-font-probe';
      probe.setAttribute('dir','rtl');
      const style=getComputedStyle(document.body);
      Object.assign(probe.style,{position:'relative',width:'100%',maxWidth:'760px',margin:'0 auto',
        padding:'12px',boxSizing:'border-box',background:'#fff',color:'#14201c',
        fontFamily:style.fontFamily,fontSize:style.fontSize,lineHeight:style.lineHeight,
        direction:'rtl',textAlign:'right',overflowWrap:'anywhere'});
      for (const [key,value] of Object.entries(samples)) {
        const row=document.createElement('div'); row.dataset.probe=key;
        Object.assign(row.style,{margin:'0 0 8px',border:'1px solid #d5dad7',padding:'8px',boxSizing:'border-box'});
        const text=document.createElement('span');text.className='jobinja-probe-text';text.textContent=value;
        const baseline=document.createElement('span');baseline.className='jobinja-probe-baseline';
        Object.assign(baseline.style,{display:'inline-block',width:'0px',height:'0px',verticalAlign:'baseline'});
        row.append(text,baseline);probe.append(row);
      }
      document.body.append(probe);
    }""", SAMPLES)
    try:
        page.evaluate("document.fonts.ready.then(() => true)")
        fixture = page.locator("#jobinja-research-font-probe")
        fixture.screenshot(path=str(stem))
        selectors = [f'[data-probe="{key}"] .jobinja-probe-text' for key in SAMPLES]
        result = fonts_for(cdp, selectors)
        geometry = page.evaluate("""() => [...document.querySelectorAll('#jobinja-research-font-probe [data-probe]')].map(e=>{
          const t=e.querySelector('.jobinja-probe-text'), b=e.querySelector('.jobinja-probe-baseline'), c=getComputedStyle(t);
          const range=document.createRange();range.selectNodeContents(t);
          const r=e.getBoundingClientRect(), br=b.getBoundingClientRect();
          return {key:e.dataset.probe,declaredFamily:c.fontFamily,fontSize:c.fontSize,lineHeight:c.lineHeight,
          width:r.width,height:r.height,scrollWidth:e.scrollWidth,clientWidth:e.clientWidth,
          lastLineBaselineFromTop:br.top-r.top,rects:[...range.getClientRects()].map(q=>[q.x-r.x,q.y-r.y,q.width,q.height])};
        })""")
        return {"synthetic": True, "purpose": "local runtime shaping diagnostic, not reference UI",
                "actualFonts": result, "geometry": geometry, "privateCapture": png_info(stem),
                "visualAcceptance": "NOT TESTED"}
    finally:
        page.evaluate("document.querySelector('#jobinja-research-font-probe')?.remove()")


def nav_probe(page, stem):
    # Only open an unambiguous visible menu toggle with a descriptive navigation label.
    buttons = page.locator("header button[aria-expanded], nav button[aria-expanded]")
    matches = []
    for button in buttons.all():
        if button.is_visible():
            label = (button.get_attribute("aria-label") or button.inner_text()).strip()
            if re.search(r"menu|navigation|منو|فهرست", label, re.I):
                matches.append(button)
    if len(matches) != 1:
        return {"status": "NOT TESTED", "reason": "no unambiguous visible menu toggle"}
    button = matches[0]
    before = button.get_attribute("aria-expanded")
    button.click()
    after = button.get_attribute("aria-expanded")
    page.screenshot(path=str(stem))
    return {"status": "PASS — VERIFIED" if before != after else "PARTIAL",
            "before": before, "after": after, "privateCapture": png_info(stem)}


def run(out):
    out.mkdir(parents=True, exist_ok=False)
    results = []
    # Matching Chromium must already be installed in this authorized environment.
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for w, h in SIZES:
            context = browser.new_context(viewport={"width": w, "height": h}, device_scale_factor=1)
            page = context.new_page()
            for role, url in ROUTES.items():
                stem = out / f"{role}-{w}x{h}"
                evidence = {"requested": url, "target": [w, h], "role": role}
                cdp = None
                try:
                    page.goto(url, wait_until="domcontentloaded", timeout=25000)
                    page.locator("h1").first.wait_for(state="visible", timeout=15000)
                    page.evaluate("document.fonts.ready.then(() => true)")
                    evidence.update(page.evaluate(METRICS))
                    evidence["actualUrl"] = page.url
                    assert evidence["viewport"] == [w, h] and evidence["dpr"] == 1
                    screenshot = stem.with_suffix(".png")
                    full = out / f"{stem.name}-full.png"
                    page.screenshot(path=str(screenshot), full_page=False)
                    page.screenshot(path=str(full), full_page=True)
                    evidence["privateCaptures"] = [png_info(screenshot), png_info(full)]
                    assert evidence["privateCaptures"][0]["pixels"] == [w, h]
                    cdp = context.new_cdp_session(page)
                    cdp.send("DOM.enable")
                    cdp.send("CSS.enable")
                    evidence["actualRenderedFonts"] = fonts_for(cdp, ["h1", "h2", "main p", "label", ".warm-stat-count"])
                    # Test the actual page font stack with synthetic glyph categories only once per viewport.
                    if role == "landing":
                        evidence["fontProbe"] = font_probe(page, cdp, out / f"{stem.name}-font-probe.png")
                        evidence["navigation"] = nav_probe(page, out / f"{stem.name}-nav.png")
                    evidence["captureStatus"] = "PASS — VERIFIED"
                    evidence["visualAcceptance"] = "NOT TESTED"
                except Exception as exc:
                    evidence["captureStatus"] = "PARTIAL" if "privateCaptures" in evidence else "BLOCKED"
                    evidence["errorType"] = type(exc).__name__
                    # Keep logs private; do not capture credentials, cookies, or visible text.
                    evidence["error"] = str(exc).splitlines()[0][:240]
                finally:
                    if cdp:
                        cdp.detach()
                    evidence["utc"] = datetime.now(timezone.utc).isoformat()
                    stem.with_suffix(".json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2))
                    results.append({"role": role, "target": [w, h], "status": evidence["captureStatus"],
                                    "evidence": stem.with_suffix(".json").name})
            context.close()
        browser.close()
    (out / "index.json").write_text(json.dumps(results, indent=2))
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path, help="New private output directory outside Git")
    args = parser.parse_args()
    out = args.output.resolve()
    if any((parent / ".git").exists() for parent in (out, *out.parents)):
        parser.error("output must be outside a Git working tree")
    results = run(out)
    print(json.dumps(results, indent=2))
    return 0 if all(r["status"] == "PASS — VERIFIED" for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
