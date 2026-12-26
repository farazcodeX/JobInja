/*
 * Research-only Figma Plugin API helper. Paste function into use_figma with
 * return await jobinjaRtlAcceptance(figma, {mode:"audit"});
 * This file does not run independently or mutate by default.
 */
async function jobinjaRtlAcceptance(figma, options = {}) {
  const mappings = [
    ["6:6","6:12"],["6:18","6:24"],["6:30","6:36"],["6:43","6:49"],
    ["6:55","6:61"],["6:67","6:73"],["6:80","6:86"],["6:92","6:98"],
    ["6:104","6:110"],["6:117","6:123"],["6:129","6:135"],["6:141","6:147"],
    ["6:154","6:160"],["6:166","6:172"]
  ];
  const knownComponents = new Set(["5:249","5:251","5:254","5:256","5:259",
    "5:261","5:264","5:266","5:269","5:271"]);
  const mode = options.mode || "audit";
  const eps = 0.5;
  const mutatedNodeIds = [];
  if (!["audit","repair"].includes(mode)) throw new Error("Unrecognized mode");
  const pageId = mode === "audit" ? "2:5" : "2:4";
  const page = await figma.getNodeByIdAsync(pageId);
  if (!page || page.type !== "PAGE") return {status:"BLOCKED", reason:"Page not found", pageId, mutatedNodeIds};
  await figma.setCurrentPageAsync(page);

  function directText(node) {
    if (!node || !("children" in node) || node.children.length !== 1) return null;
    const t = node.children[0];
    return t && t.type === "TEXT" && t.parent?.id === node.id ? t : null;
  }
  function metrics(node, t) {
    const auto = node.layoutMode !== "NONE";
    const left = auto ? node.paddingLeft : 0;
    const right = auto ? node.paddingRight : 0;
    const top = auto ? node.paddingTop : 0;
    const bottom = auto ? node.paddingBottom : 0;
    return {
      id:node.id, width:node.width, height:node.height, layout:node.layoutMode,
      clipsContent:node.clipsContent, textId:t.id, textWidth:t.width, textHeight:t.height,
      textX:t.x, textY:t.y, contentWidth:node.width-left-right,
      contentOverflowX: t.x < left-eps || t.x+t.width > node.width-right+eps,
      contentOverflowY: t.y < top-eps || t.y+t.height > node.height-bottom+eps,
      textAutoResize:t.textAutoResize, horizontalSizing:t.layoutSizingHorizontal,
      textAlign:t.textAlignHorizontal, rtlCharacters:/[\u0600-\u06ff]/u.test(t.characters),
      textStyleId:typeof t.textStyleId === "string" ? t.textStyleId : "mixed",
      font:typeof t.fontName === "symbol" ? "mixed" : t.fontName,
      boundPaintVariableIds:(Array.isArray(t.fills) ? t.fills : []).flatMap(p=>p.boundVariables?.color?.id ? [p.boundVariables.color.id] : [])
    };
  }
  if (mode === "audit") {
    const results=[];
    for (const [frameId,instanceId] of mappings) {
      const frame=await figma.getNodeByIdAsync(frameId);
      const inst=await figma.getNodeByIdAsync(instanceId);
      if (!frame || frame.type !== "FRAME" || !inst || inst.type !== "INSTANCE" || inst.parent?.id !== frameId) {
        results.push({frameId,instanceId,status:"NOT TESTED",reason:"Expected frame or instance relationship not resolved"});continue;
      }
      const main=await inst.getMainComponentAsync();
      const t=directText(inst);
      if (!main || !knownComponents.has(main.id) || !t) {
        results.push({frameId,instanceId,status:"NOT TESTED",reason:"Expected component and single direct text child not resolved"});continue;
      }
      const observed=metrics(inst,t);
      results.push({frameId,instanceId,mainId:main.id,frameSize:[frame.width,frame.height],
        mainWidth:main.width, ...observed,
        status:observed.contentOverflowX||observed.contentOverflowY?"PARTIAL":"PASS — VERIFIED",
        visualAcceptance:"NOT TESTED"});
    }
    return {mode,results,mutatedNodeIds};
  }

  // Repair mode requires specific component IDs proven by a live audit, not the offline ledger alone.
  const ids = [...new Set(options.componentIds || [])];
  if (!ids.length || ids.some(id=>!knownComponents.has(id))) {
    return {status:"BLOCKED",reason:"Supply existing main component IDs from a current overflow audit",mutatedNodeIds};
  }
  const candidates=[], results=[];
  for (const id of ids) {
    const node=await figma.getNodeByIdAsync(id);
    const t=node?.type==="COMPONENT" ? directText(node) : null;
    if (!node || !t || Math.abs(node.width-460)>1 || Math.abs(t.rotation)>eps) {
      results.push({id,status:"NOT TESTED",reason:"Source structure/460px width does not match expected condition"});continue;
    }
    const before=metrics(node,t);
    const auto=node.layoutMode==="HORIZONTAL"||node.layoutMode==="VERTICAL";
    if (auto && t.layoutPositioning!=="AUTO") {
      results.push({id,status:"NOT TESTED",reason:"Absolute-positioned child; requires manual inspection"});continue;
    }
    const inner=auto ? node.width-node.paddingLeft-node.paddingRight : t.width;
    if (inner<=0 || t.x<0 || t.x+t.width>node.width+eps) {
      results.push({id,status:"NOT TESTED",reason:"Unexpected source geometry"});continue;
    }
    candidates.push({node,t,before,auto,inner});
  }
  if (options.apply !== true) return {mode:"repair-preview",candidates:candidates.map(c=>c.before),results,mutatedNodeIds};
  // Load all existing text fonts before the first mutation. No typography substitutions.
  for (const {t} of candidates) {
    const fonts=t.characters.length ? t.getRangeAllFontNames(0,t.characters.length) : [t.fontName];
    for (const font of fonts) await figma.loadFontAsync(font);
  }
  for (const {node,t,before,auto,inner} of candidates) {
    // Preserve component, labels, position, bindings, typography and visual styling.
    // Configure only the child width/wrapping; never resize a mapping frame or detach an instance.
    t.textAutoResize="HEIGHT";
    t.resize(inner,t.height);
    if (auto) t.layoutSizingHorizontal="FILL";
    else t.constraints={horizontal:"STRETCH",vertical:t.constraints.vertical};
    mutatedNodeIds.push(t.id);
    results.push({id:node.id,before,after:metrics(node,t),status:"PARTIAL",visualAcceptance:"NOT TESTED"});
  }
  return {mode:"repair",results,mutatedNodeIds,requires:"Re-run audit on 14 actual mapped instances, check source and instance geometry, styles/bindings, and visually inspect every changed frame at native size."};
}
