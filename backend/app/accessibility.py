import re

NAMED = {
    "black": "#000000", "white": "#ffffff", "red": "#ff0000",
    "blue": "#0000ff", "gray": "#808080", "grey": "#808080"
}


def rgb(value):
    if not value:
        return None
    value = NAMED.get(value.strip().lower(), value.strip().lower())
    match = re.fullmatch(r"#([0-9a-f]{3}|[0-9a-f]{6})", value)
    if match:
        h = match.group(1)
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    match = re.fullmatch(r"rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)", value)
    return tuple(map(int, match.groups())) if match else None


def luminance(color):
    values = [x / 255 for x in color]
    values = [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in values]
    return 0.2126 * values[0] + 0.7152 * values[1] + 0.0722 * values[2]


def contrast(a, b):
    if not a or not b:
        return None
    high, low = sorted((luminance(a), luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def _grouped_finding(title, severity, evidence, recommendation, count, examples=None):
    result = {
        "category": "Accessibility", "severity": severity, "title": title,
        "evidence": evidence, "recommendation": recommendation,
        "affected_count": count
    }
    if examples:
        result["examples"] = examples[:5]
    return result


def check_accessibility(page):
    """Return concise, page-level accessibility findings; ignore hidden UI and group repeats."""
    findings = []

    controls = page.locator("input:not([type=hidden]), textarea, select").evaluate_all("""
        els => els.filter(el => {
          const s = getComputedStyle(el), r = el.getBoundingClientRect();
          return s.display !== 'none' && s.visibility !== 'hidden' && r.width > 0 && r.height > 0;
        }).map(el => {
          const id = el.id;
          const explicit = id && Array.from(document.querySelectorAll('label')).some(x => x.htmlFor === id);
          const wrapped = !!el.closest('label');
          const labelledBy = (el.getAttribute('aria-labelledby') || '').trim().split(/\\s+/).filter(Boolean);
          const labelled = labelledBy.some(x => document.getElementById(x)?.textContent?.trim());
          const aria = !!(el.getAttribute('aria-label') || '').trim();
          const type = (el.getAttribute('type') || el.tagName).toUpperCase();
          return {tag: el.tagName, type, valid: !!(explicit || wrapped || labelled || aria),
                  sample: el.getAttribute('name') || el.id || el.getAttribute('placeholder') || type};
        })
    """)
    missing = [x for x in controls if not x["valid"]]
    if missing:
        examples = list(dict.fromkeys(x["sample"] for x in missing))
        findings.append(_grouped_finding(
            "Form controls have no accessible label", "High",
            f"{len(missing)} of {len(controls)} visible form control(s) have no associated accessible label."
            + (f" Examples: {', '.join(examples[:5])}." if examples else ""),
            "Add a visible label, or a valid aria-label/aria-labelledby association to each affected control.",
            len(missing), examples
        ))

    images = page.locator("img").evaluate_all("""
        els => els.filter(el => {
          const s=getComputedStyle(el), r=el.getBoundingClientRect();
          return s.display !== 'none' && s.visibility !== 'hidden' && r.width > 0 && r.height > 0;
        }).map(el => ({missing: !el.hasAttribute('alt'), src: (el.currentSrc || el.src || '').split('/').pop()}))
    """)
    missing_images = [x for x in images if x["missing"]]
    if missing_images:
        findings.append(_grouped_finding(
            "Images are missing alternative text", "Medium",
            f"{len(missing_images)} of {len(images)} visible image(s) have no alt attribute.",
            "Add appropriate alternative text to informative images; use alt=\"\" for decorative images.",
            len(missing_images), [x["src"] for x in missing_images]
        ))

    interactive = page.locator("button, a[href], input:not([type=hidden]), select, textarea, [role=button]").evaluate_all("""
        els => els.filter(el => {
          const s=getComputedStyle(el), r=el.getBoundingClientRect();
          return s.display !== 'none' && s.visibility !== 'hidden' && r.width > 0 && r.height > 0;
        }).map(el => {
          const labelledBy = (el.getAttribute('aria-labelledby') || '').trim().split(/\\s+/).filter(Boolean)
            .map(id => document.getElementById(id)?.textContent?.trim() || '').join(' ');
          const labels = el.labels ? Array.from(el.labels).map(x => x.textContent.trim()).join(' ') : '';
          const name = [el.getAttribute('aria-label'), labelledBy, labels,
            el.innerText, el.value, el.getAttribute('title'), el.getAttribute('alt')]
            .filter(Boolean).join(' ').trim();
          return {name: !!name, tag: el.tagName, role: el.getAttribute('role'),
                  sample: (el.innerText || el.getAttribute('title') || el.getAttribute('type') || el.tagName).trim().slice(0,60)};
        })
    """)
    unnamed = [x for x in interactive if not x["name"]]
    if unnamed:
        findings.append(_grouped_finding(
            "Interactive controls have no accessible name", "High",
            f"{len(unnamed)} of {len(interactive)} visible interactive control(s) have no detectable accessible name.",
            "Give each affected control a meaningful accessible name using visible text, a label, aria-label, or aria-labelledby.",
            len(unnamed), [x["sample"] for x in unnamed]
        ))

    # Negative tabindex is not automatically a defect (dialogs and composite widgets use it).
    # Only report visible, enabled interactive controls with tabindex=-1 and no managed widget context.
    negative = page.locator("button, a[href], input:not([type=hidden]), select, textarea, [role=button][tabindex='-1']").evaluate_all("""
        els => els.filter(el => {
          const s=getComputedStyle(el), r=el.getBoundingClientRect();
          return s.display !== 'none' && s.visibility !== 'hidden' && r.width > 0 && r.height > 0 &&
                 !el.disabled && el.getAttribute('tabindex') === '-1' &&
                 !el.closest('[role=dialog], [role=menu], [role=tablist], [role=tree], [role=listbox]');
        }).map(el => (el.innerText || el.getAttribute('aria-label') || el.tagName).trim().slice(0,60))
    """)
    if negative:
        findings.append(_grouped_finding(
            "Interactive controls use tabindex=-1", "Medium",
            f"{len(negative)} visible interactive control(s) use tabindex=-1 outside common managed-widget containers. Verify whether they are intentionally programmatically focused.",
            "Ensure controls that users need to reach are keyboard accessible; use tabindex=-1 only when focus is managed intentionally.",
            len(negative), negative
        ))

    # A single Tab smoke test. It is diagnostic, not a full keyboard accessibility audit.
    try:
        page.evaluate("""() => { if (document.activeElement) document.activeElement.blur(); document.body.setAttribute('tabindex','-1'); document.body.focus(); }""")
        page.keyboard.press("Tab")
        focus = page.evaluate("""() => ({body: document.activeElement === document.body || document.activeElement === document.documentElement,
          tag: document.activeElement?.tagName || 'UNKNOWN', outline: getComputedStyle(document.activeElement).outlineStyle})""")
        if focus["body"]:
            findings.append(_grouped_finding(
                "Keyboard Tab did not move focus to a control", "Medium",
                "A single Tab key press did not move focus from the document body to another element.",
                "Manually verify the page's keyboard focus order; this smoke test alone cannot establish a WCAG failure.", 1
            ))
    except Exception:
        pass

    # Contrast sampling: exclude body-wide repetition and group similar failing ratios.
    elements = page.locator("button, a, input, h1, h2, h3, p, label").evaluate_all("""
        els => els.filter(el => {
          const s=getComputedStyle(el), r=el.getBoundingClientRect();
          return s.display !== 'none' && s.visibility !== 'hidden' && r.width > 0 && r.height > 0 &&
                 (el.innerText || el.value || el.tagName === 'INPUT');
        }).map(el => {
          const s=getComputedStyle(el); let node=el, bg='rgba(0, 0, 0, 0)';
          while(node) { const c=getComputedStyle(node).backgroundColor;
            if(c && c !== 'rgba(0, 0, 0, 0)' && c !== 'transparent') { bg=c; break; }
            node=node.parentElement;
          }
          return {tag:el.tagName,text:(el.innerText || el.value || '').trim().slice(0,50),fg:s.color,bg,size:parseFloat(s.fontSize),weight:s.fontWeight};
        })
    """)
    low_contrast = []
    for item in elements:
        ratio = contrast(rgb(item["fg"]), rgb(item["bg"]))
        if ratio is None:
            continue
        try:
            weight = int(item["weight"])
        except (TypeError, ValueError):
            weight = 400
        large = item["size"] >= 24 or (item["size"] >= 18.66 and weight >= 700)
        if ratio < (3.0 if large else 4.5):
            low_contrast.append((item["tag"], item["text"], ratio))
    if low_contrast:
        min_ratio = min(x[2] for x in low_contrast)
        findings.append(_grouped_finding(
            "Text may have insufficient color contrast", "High" if min_ratio < 3 else "Medium",
            f"{len(low_contrast)} sampled visible text element(s) are below the estimated WCAG AA contrast threshold; lowest estimated ratio {min_ratio:.2f}:1.",
            "Check each reported foreground/background pair and adjust colors to meet WCAG AA (4.5:1 normal text, 3:1 large text).",
            len(low_contrast), [f"{tag}: {text[:35]} ({ratio:.2f}:1)" for tag, text, ratio in low_contrast]
        ))

    return findings
