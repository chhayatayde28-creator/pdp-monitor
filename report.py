"""Builds the HTML report and the short text summary sent with each run."""
import html
import json
from collections import Counter, defaultdict

SECTIONS = ["Listing images", "Flavour swatches", "Weight options", "Key benefits",
            "Lab reports", "A+ content", "Other images & links", "Page"]
SEV_ORDER = {"BROKEN": 0, "MISSING": 1, "CHECK": 2}
LABELS = {"desktop": "Desktop", "android": "Android", "ios": "iOS", "mobile": "Mobile"}


def dl(d):
    return LABELS.get(d, d.title())


def _counts(meta, issues):
    by = defaultdict(Counter)
    for i in issues:
        by[i["section"]][i["device"]] += 1
    return by


def summary_text(meta, issues, top=8):
    sev = Counter(i["severity"] for i in issues)
    by = _counts(meta, issues)
    devs = meta["devices"]
    lines = [
        f"BeastLife product page check — {meta['run_at']}",
        f"{meta['products']} products · {' + '.join(dl(d) for d in devs)} · {meta['duration_min']} min",
        "",
    ]
    if not issues:
        lines.append("Nothing broken or missing.")
    else:
        lines.append(f"Broken: {sev.get('BROKEN', 0)}   Missing: {sev.get('MISSING', 0)}   To check: {sev.get('CHECK', 0)}")
        uniq = {i["detail"] for i in issues if i["severity"] == "BROKEN" and i["detail"]}
        lines.append(f"{len(uniq)} unique broken images/links across {len({i['product'] for i in issues})} products")
        if not meta.get("first_run"):
            lines.append(f"New since last run: {meta['new']}   Fixed since last run: {meta['resolved']}")
        lines.append("")
        lines.append("By section (" + " / ".join(dl(d) for d in devs) + "):")
        for s in SECTIONS:
            if s in by:
                lines.append(f"  {s}: " + " / ".join(str(by[s].get(d, 0)) for d in devs))
        pick = [i for i in issues if i.get("new")] or issues
        pick = sorted(pick, key=lambda i: (SEV_ORDER.get(i["severity"], 9), i["section"]))[:top]
        lines.append("")
        lines.append("New issues:" if any(i.get("new") for i in issues) else "Top issues:")
        for i in pick:
            lines.append(f"  • [{i['severity']}] {i['product']} — {i['section']} ({dl(i['device'])}): {i['issue']}")
    for n in meta.get("notes") or []:
        lines.append("")
        lines.append("Note: " + n)
    if meta.get("not_verified"):
        lines.append("")
        lines.append(f"{meta['not_verified']} links couldn't be verified (the store asked us to slow down) — not counted as broken.")
    skipped = {d: meta["products"] - n for d, n in meta["pages_scanned"].items() if meta["products"] - n}
    if skipped:
        lines.append("")
        lines.append("Pages that couldn't be scanned: " + ", ".join(f"{dl(d)} {n}" for d, n in skipped.items()))
    lines.append("")
    lines.append("Full list in the attached report." + (f"\nRun: {meta['run_url']}" if meta.get("run_url") else ""))
    return "\n".join(lines)


def render(meta, issues):
    by = _counts(meta, issues)
    devs = meta["devices"]
    sev = Counter(i["severity"] for i in issues)
    products_hit = len({i["product"] for i in issues})
    issues = sorted(issues, key=lambda i: (SEV_ORDER.get(i["severity"], 9), i["section"], i["product"], i["device"]))
    rows = []
    for i in issues:
        d = html.escape(i["detail"] or "")
        if d.startswith("http"):
            d = f'<a href="{d}" target="_blank" rel="noopener">{html.escape(i["detail"][:90])}{"…" if len(i["detail"]) > 90 else ""}</a>'
        rows.append(
            f'<tr data-sev="{i["severity"]}" data-sec="{html.escape(i["section"])}" data-dev="{i["device"]}" data-new="{int(bool(i.get("new")))}">'
            f'<td><span class="sev {i["severity"].lower()}">{i["severity"].title()}</span>{"<span class=new>new</span>" if i.get("new") else ""}</td>'
            f'<td>{html.escape(i["section"])}</td><td>{dl(i["device"])}</td>'
            f'<td><a href="{html.escape(i["url"])}" target="_blank" rel="noopener">{html.escape(i["product"])}</a></td>'
            f'<td>{html.escape(i["issue"])}</td><td class="det">{d}</td></tr>'
        )
    sec_rows = "".join(
        f"<tr><td>{s}</td>" + "".join(f"<td>{by[s].get(d, 0) or '<span class=zero>0</span>'}</td>" for d in devs) + "</tr>"
        for s in SECTIONS if s in by or s not in ("Page",)
    )
    opts = lambda vals: "".join(f"<option>{html.escape(v)}</option>" for v in vals)
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>PDP check — {html.escape(meta['run_at'])}</title>
<style>
:root{{--ink:#1a1a1a;--mute:#6b6b6b;--line:#e4e2dd;--bg:#faf9f7;--red:#b42318;--amber:#a15c07;--blue:#2e5aac}}
*{{box-sizing:border-box}}body{{margin:0;font:14px/1.45 -apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;color:var(--ink);background:var(--bg)}}
.wrap{{max-width:1280px;margin:0 auto;padding:28px 20px 60px}}
h1{{font-size:20px;margin:0 0 4px}}.sub{{color:var(--mute);margin:0 0 22px}}
.cards{{display:flex;gap:12px;flex-wrap:wrap;margin-bottom:22px}}
.card{{background:#fff;border:1px solid var(--line);border-radius:8px;padding:12px 16px;min-width:130px}}
.card b{{display:block;font-size:22px}}.card span{{color:var(--mute);font-size:12px}}
.grid{{display:grid;grid-template-columns:minmax(260px,360px) 1fr;gap:20px;align-items:start}}
@media(max-width:860px){{.grid{{grid-template-columns:1fr}}}}
table{{border-collapse:collapse;width:100%;background:#fff;border:1px solid var(--line);border-radius:8px;overflow:hidden}}
th,td{{text-align:left;padding:8px 10px;border-bottom:1px solid var(--line);vertical-align:top}}
th{{font-size:12px;color:var(--mute);font-weight:600;background:#f3f2ef}}
td.det{{word-break:break-all;color:var(--mute);font-size:12px;max-width:340px}}
.zero{{color:#c4c2bc}}a{{color:var(--blue);text-decoration:none}}a:hover{{text-decoration:underline}}
.sev{{font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:.03em}}
.sev.broken{{color:var(--red)}}.sev.missing{{color:var(--amber)}}.sev.check{{color:var(--blue)}}
.new{{margin-left:6px;font-size:10px;background:var(--ink);color:#fff;border-radius:3px;padding:1px 4px}}
.filters{{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:10px}}
select,input{{font:inherit;padding:6px 8px;border:1px solid var(--line);border-radius:6px;background:#fff}}
input{{flex:1;min-width:180px}}#count{{color:var(--mute);align-self:center;font-size:12px}}
</style></head><body><div class="wrap">
<h1>Product page check — {html.escape(meta['site'].replace('https://', ''))}</h1>
<p class="sub">{html.escape(meta['run_at'])} · {meta['products']} products · {' + '.join(dl(d) for d in devs)} · {meta['assets_checked']} images and {meta['links_checked']} links checked · {meta['duration_min']} min</p>
{''.join(f'<p class="sub" style="color:#b42318">Note: {html.escape(n)}</p>' for n in meta.get('notes') or [])}
<div class="cards">
<div class="card"><b style="color:var(--red)">{sev.get('BROKEN', 0)}</b><span>Broken</span></div>
<div class="card"><b style="color:var(--amber)">{sev.get('MISSING', 0)}</b><span>Missing</span></div>
<div class="card"><b style="color:var(--blue)">{sev.get('CHECK', 0)}</b><span>To check</span></div>
<div class="card"><b>{products_hit}</b><span>Products affected</span></div>
{'' if meta.get('first_run') else f'<div class="card"><b>{meta["new"]}</b><span>New since last run</span></div><div class="card"><b>{meta["resolved"]}</b><span>Fixed since last run</span></div>'}
</div>
<div class="grid">
<table><thead><tr><th>Section</th>{''.join(f'<th>{dl(d)}</th>' for d in devs)}</tr></thead><tbody>{sec_rows}</tbody></table>
<div>
<div class="filters">
<select id="fsev"><option value="">All severities</option>{opts(['BROKEN', 'MISSING', 'CHECK'])}</select>
<select id="fsec"><option value="">All sections</option>{opts([s for s in SECTIONS if s in by])}</select>
<select id="fdev"><option value="">All devices</option>{''.join(f'<option value="{d}">{dl(d)}</option>' for d in devs)}</select>
<select id="fnew"><option value="">All issues</option><option value="1">New only</option></select>
<input id="q" placeholder="Search product or issue"><span id="count"></span>
</div>
<table id="t"><thead><tr><th>Severity</th><th>Section</th><th>Device</th><th>Product</th><th>Issue</th><th>Asset / link</th></tr></thead>
<tbody>{''.join(rows) or '<tr><td colspan=6>Nothing broken or missing.</td></tr>'}</tbody></table>
</div></div></div>
<script>
const f=['fsev','fsec','fdev','fnew','q'].map(id=>document.getElementById(id));
function run(){{const [s,c,d,n,q]=f.map(e=>e.value.toLowerCase());let k=0;
document.querySelectorAll('#t tbody tr[data-sev]').forEach(r=>{{const ok=(!s||r.dataset.sev.toLowerCase()==s)&&(!c||r.dataset.sec.toLowerCase()==c)&&(!d||r.dataset.dev==d)&&(!n||r.dataset.new==n)&&(!q||r.textContent.toLowerCase().includes(q));r.style.display=ok?'':'none';if(ok)k++;}});
document.getElementById('count').textContent=k+' shown';}}
f.forEach(e=>e.addEventListener('input',run));run();
</script></body></html>"""


# --------------------------------------------------------------------------- plain-English explanations
import re as _re

DEV_ORDER = {"desktop": 0, "android": 1, "ios": 2}


def explain(i):
    """(what's wrong, what to do) in plain words for one issue."""
    t, sec, d = i["issue"], i["section"], i.get("detail") or ""
    m = lambda pat: _re.search(pat, t)
    why = ""
    r = m(r"image (HTTP \d+|can't connect|not an image.*|empty file.*)$")
    if r:
        why = {"HTTP 404": "the file no longer exists", "HTTP 403": "the file is blocked"}.get(r.group(1), r.group(1))
    if sec == "Page":
        if m(r"returns HTTP (\d+)"):
            return (f"This product page doesn't open (error {m(r'HTTP (\d+)').group(1)}).",
                    "Check the product is active in Shopify, or fix links pointing to this URL.")
        if m(r"store busy"):
            return ("The store asked the checker to slow down, so this page wasn't checked on this device.",
                    "Nothing to fix on the site — it'll be checked next run.")
        if m(r"couldn't be scanned"):
            return ("The page didn't finish loading during the check.", "Usually temporary — check again next run.")
        if m(r"redirects"):
            return ("This product URL forwards to a different page.", "Check the product's URL handle / URL redirects in Shopify.")
    if sec == "Listing images":
        if m(r"No listing images"):
            return ("The product has no images in its gallery.", "Add product images in Shopify → Products → Media.")
        n = m(r"(Gallery image|Thumbnail) (\d+)")
        what = f"Listing image #{n.group(2)}" + (" (thumbnail strip)" if n.group(1) == "Thumbnail" else "") if n else "A listing image"
        if m(r"doesn't render"):
            return (f"{what} downloads but isn't a valid image, so it shows blank.", "Re-export the image (JPG/PNG/WebP) and re-upload it in Shopify → Products → Media.")
        if m(r"no source"):
            return (f"{what} has no image file attached.", "Re-upload the image in Shopify → Products → Media.")
        return (f"{what} doesn't load ({why}).", "Re-upload the image in Shopify → Products → Media.")
    if sec in ("Flavour swatches", "Weight options"):
        kind = "flavour" if sec.startswith("Flavour") else "weight"
        if m(r"^No .* options"):
            return (f"No {kind} options are shown.", f"Check the {kind} swatch settings for this product.")
        if m(r"hidden on"):
            return (f"{kind.title()} options exist but are hidden on this device.", "Check the theme's mobile/desktop visibility for the swatches.")
        if m(r"is shown as selected"):
            return (f"No {kind} is highlighted as the current one.", f"Make sure this product's own {kind} is marked as selected in the swatch settings.")
        if m(r"shown as selected"):
            return (f"More than one {kind} is highlighted as selected ({d}).", f"Only this product's own {kind} should be selected.")
        if m(r"^Selected .* links to a different product"):
            return (f"The highlighted {kind} points to a different product.", "Fix the swatch link so the selected option points to this page.")
        if m(r"link to the same page"):
            return (f"Two different {kind}s open the same page ({d.split(' → ')[0]}).", "One of them is linked to the wrong product — fix its URL.")
        o = m(r"^'(.+)' opens a page where '(.+)' is selected")
        if o:
            return (f"Clicking '{o.group(1)}' opens the '{o.group(2)}' page instead.", f"Fix the '{o.group(1)}' swatch link to point to the right product.")
        o = m(r"^'(.+)' page doesn't offer '(.+)'")
        if o:
            return (f"The '{o.group(1)}' page has no '{o.group(2)}' option, so shoppers can't switch back.",
                    f"Add '{o.group(2)}' to the {kind} options on the '{o.group(1)}' page.")
        o = m(r"^'(.+)' page doesn't link back")
        if o:
            return (f"The '{o.group(1)}' page doesn't list this {kind} in its options, so shoppers can't switch back.",
                    f"Add this product to the {kind} options on the '{o.group(1)}' page.")
        o = m(r"^'(.+)' swatch: image")
        if o:
            return (f"The '{o.group(1)}' swatch picture doesn't load ({why}).", "Re-upload the swatch image.")
        o = m(r"^'(.+)' redirects away")
        if o:
            return (f"The '{o.group(1)}' option sends shoppers to a page that isn't a product.", "Point the option at the correct product URL.")
        o = m(r"^'(.+)' link: (.+)$")
        if o:
            return (f"The '{o.group(1)}' option links to a page that doesn't open ({o.group(2)}).", "Point the option at the correct, live product URL.")
        o = m(r"^'(.+)' has no link")
        if o:
            return (f"The '{o.group(1)}' option isn't linked to anything.", "Add the product URL for this option.")
        if m(r"has no name"):
            return (f"A {kind} option has no label.", "Add the option's name in the swatch settings.")
    if sec == "Key benefits":
        if m(r"section missing"):
            return ("The Key Benefits strip isn't on this page.", "Add the Key Benefits section to this product's template, or turn the check off for this product.")
        if m(r"not shown on"):
            return ("The Key Benefits strip is hidden on this device.", "Check the section's desktop/mobile visibility.")
        o = m(r"Only (\d+) of (\d+)")
        if o:
            return (f"Only {o.group(1)} of the {o.group(2)} key benefits are showing.", "Add the missing benefit(s) to the section.")
        o = m(r"Benefit (\d+)")
        if o:
            return (f"Key benefit icon #{o.group(1)} doesn't load ({why or 'blank'}).", "Re-upload that benefit image.")
    if sec == "Lab reports":
        if m(r"section missing"):
            return ("The Lab Reports section isn't on this page.", "Add the Lab Reports block to this product.")
        o = m(r"^'(.+)' link missing")
        if o:
            return (f"'{o.group(1)}' isn't listed under Lab Reports.", f"Add the '{o.group(1)}' document link for this product.")
        o = m(r"^'(.+)' (?:link: )?(.+)$")
        if o:
            return (f"The '{o.group(1)}' document can't be opened ({o.group(2)}).", "Re-upload the PDF in Shopify → Content → Files and update the link.")
    if sec == "A+ content":
        if m(r"No A\+"):
            return ("No A+ banners are showing on this device.", "Add A+ images for this device in the A+ section.")
        o = m(r"A\+ image (\d+)")
        if o:
            return (f"A+ banner #{o.group(1)} (below the description) doesn't load ({why or 'blank'}).", "Re-upload that A+ image for this device.")
    if sec == "Other images & links":
        o = m(r"^Link '(.+)': (.+)$")
        if o:
            return (f"The link '{o.group(1)}' goes to a page that doesn't open ({o.group(2)}). It's in the menu, footer or a recommendation block.",
                    "Fix or remove the link (Shopify → Online Store → Navigation, or the section it sits in).")
        if m(r"Image failed"):
            return ("An image elsewhere on the page (header, footer, reviews or recommendations) doesn't load.", "Find the image at the link and re-upload or remove it.")
    return (t, "")


def merge(issues):
    """One row per problem, with the devices it appears on combined."""
    out = {}
    for i in issues:
        k = (i["url"], i["section"], i["issue"], i.get("detail") or "")
        if k not in out:
            what, fix = explain(i)
            out[k] = dict(i, devices=[], what=what, fix=fix, new=False)
        out[k]["devices"].append(i["device"])
        out[k]["new"] = out[k]["new"] or bool(i.get("new"))
    rows = list(out.values())
    for r in rows:
        r["devices"] = sorted(set(r["devices"]), key=lambda d: DEV_ORDER.get(d, 9))
        r["devices_label"] = "All" if len(r["devices"]) >= 3 else ", ".join(dl(d) for d in r["devices"])
    rows.sort(key=lambda r: (SEV_ORDER.get(r["severity"], 9), r.get("title") or r["product"], r["section"]))
    return rows


# Product categories, matched on the product name (first match wins). Editable in config.yaml.
DEFAULT_CATEGORIES = [
    ("Combos & bundles", r"combo|stack|\bduo\b|bundle|builder kit|gain train|beast box|crunch & cream box|\bpair\b|get 4 @|essentials pack|gymbro|\+ ?creatine"),
    ("Merchandise & accessories", r"shaker|sipper|tumbler|flask|bottle|towel|t-shirt|\btee\b|gym bag|eye mask|wrist band|strap|belt|skipping rope|resistance|knee support|digital product"),
    ("Mass gainer", r"gainer"),
    ("Peanut butter & bars", r"peanut butter|\bbar\b|bars\b"),
    ("Protein", r"whey|protein|sachet"),
    ("Creatine", r"creatine"),
    ("Pre-workout", r"pre[ -]?workout"),
    ("BCAA", r"bcaa"),
    ("L-Carnitine", r"carnitine"),
    ("Wellness (capsules & gummies)", r"capsule|gummies|vitamin|liposomal|melatonin|omega|ginseng|shilajit|glutathione|garcislim|detox|testo|zma|magnesium"),
]


def category_of(title, rules=None):
    t = (title or "").lower()
    for name, pat in rules or DEFAULT_CATEGORIES:
        if _re.search(pat, t):
            return name
    return "Other"


def sheet_name(cat):
    return _re.sub(r"[\\/*?:\[\]]", "", cat)[:31]


def group_by_category(rows, rules=None):
    """[(category, rows)] in a fixed order; problems repeated on many pages go first as 'Whole site'."""
    sw = sitewide(rows)
    out = []
    if sw:
        site_rows = []
        for (issue, detail), urls in sorted(sw.items(), key=lambda x: -len(x[1])):
            group = [r for r in rows if r["issue"] == issue and r.get("detail") == detail]
            site_rows.append(dict(group[0], title=f"On {len(urls)} product pages (fix once)",
                                  new=any(r["new"] for r in group)))
        out.append(("Whole site", site_rows))
    buckets = defaultdict(list)
    for r in rows:
        if (r["issue"], r.get("detail") or "") in sw:
            continue
        buckets[category_of(r.get("title") or r["product"], rules)].append(r)
    names = [n for n, _ in (rules or DEFAULT_CATEGORIES)] + ["Other"]
    for n in names:
        if buckets.get(n):
            out.append((n, buckets[n]))
    return out


def sitewide(rows, min_products=None):
    """Problems (e.g. a dead menu link) that repeat on many product pages."""
    if min_products is None:
        n = len({r["url"] for r in rows}) or 1
        min_products = max(2, min(5, n))
    by = defaultdict(set)
    for r in rows:
        if r["section"] == "Other images & links" and r.get("detail"):
            by[(r["issue"], r["detail"])].add(r["url"])
    return {k: v for k, v in by.items() if len(v) >= min_products}


# --------------------------------------------------------------------------- email body
def email_html(meta, issues, fixed, max_per_category=12):
    rows = merge(issues)
    sev = Counter(i["severity"] for i in issues)
    esc = html.escape
    colors = {"BROKEN": "#b42318", "MISSING": "#a15c07", "CHECK": "#2e5aac"}
    p = [f'<div style="font-family:Arial,Helvetica,sans-serif;font-size:14px;color:#1a1a1a;max-width:760px">',
         f'<p style="margin:0 0 4px;font-size:16px"><b>BeastLife product page check — {esc(meta["run_at"])}</b></p>',
         f'<p style="margin:0 0 14px;color:#6b6b6b">{meta["products"]} products · {" + ".join(dl(d) for d in meta["devices"])}</p>',
         f'<p style="margin:0 0 6px"><b style="color:#b42318">{sev.get("BROKEN", 0)} broken</b> · '
         f'<b style="color:#a15c07">{sev.get("MISSING", 0)} missing</b> · <b style="color:#2e5aac">{sev.get("CHECK", 0)} to check</b>'
         + ("" if meta.get("first_run") else f' · {meta["new"]} new · {meta["resolved"]} fixed since last run') + "</p>"]
    for n in meta.get("notes") or []:
        p.append(f'<p style="color:#b42318">Note: {esc(n)}</p>')
    if not rows:
        p.append("<p>Nothing broken or missing.</p>")
    groups = group_by_category(rows, meta.get("category_rules"))
    if groups:
        p.append('<table style="border-collapse:collapse;margin:14px 0 6px;font-size:13px">')
        for cat, rs in groups:
            sv = Counter(r["severity"] for r in rs)
            np_ = len({r["url"] for r in rs}) if cat != "Whole site" else None
            txt = ", ".join(f'<span style="color:{colors[k]}">{sv[k]} {k.lower() if k != "CHECK" else "to check"}</span>'
                            for k in ("BROKEN", "MISSING", "CHECK") if sv.get(k))
            p.append(f'<tr><td style="padding:3px 14px 3px 0"><b>{esc(cat)}</b></td><td style="padding:3px 14px 3px 0">{txt}</td>'
                     f'<td style="color:#6b6b6b">{f"{np_} product" + ("s" if np_ != 1 else "") if np_ else ""}</td></tr>')
        p.append("</table>")
    for cat, rs in groups:
        rs = sorted(rs, key=lambda r: (SEV_ORDER.get(r["severity"], 9), not r["new"], r.get("title") or r["product"], r["section"]))
        p.append(f'<p style="margin:20px 0 6px;font-size:15px;border-bottom:1px solid #e4e2dd;padding-bottom:3px"><b>{esc(cat)}</b></p>'
                 '<ul style="margin:0;padding-left:18px">')
        for r in rs[:max_per_category]:
            link = (f' <a href="{esc(r["detail"])}" style="color:#6b6b6b">[link]</a>'
                    if (r.get("detail") or "").startswith("http") and " " not in r["detail"] else "")
            p.append(f'<li style="margin-bottom:4px"><a href="{esc(r["url"])}" style="color:#2e5aac">{esc(r.get("title") or r["product"])}</a>'
                     f' · <span style="color:{colors.get(r["severity"], "#1a1a1a")};font-weight:bold">{r["severity"].title()}</span>'
                     f'{" <b>(new)</b>" if r["new"] else ""} · {esc(r["section"])} · {esc(r["devices_label"])}: {esc(r["what"])}{link}</li>')
        p.append("</ul>")
        if len(rs) > max_per_category:
            p.append(f'<p style="color:#6b6b6b;margin:4px 0">…and {len(rs) - max_per_category} more on the "{esc(cat)}" tab of the sheet.</p>')
    if fixed:
        fx = merge(fixed)
        p.append(f'<p style="margin:18px 0 6px"><b>Fixed since last run</b> ({len(fx)}):</p><ul style="margin:0;padding-left:18px">')
        for r in fx[:15]:
            p.append(f'<li><a href="{esc(r["url"])}">{esc(r.get("title") or r["product"])}</a> · {esc(r["section"])}: {esc(r["what"])}</li>')
        p.append("</ul>")
    p.append('<p style="margin-top:18px;color:#6b6b6b">Full list with every link in the attached Excel sheet.</p></div>')
    return "".join(p)


# --------------------------------------------------------------------------- Excel
def write_xlsx(meta, issues, fixed, path):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter

    F = "Arial"
    head_font = Font(name=F, bold=True, color="FFFFFF", size=10)
    head_fill = PatternFill("solid", fgColor="1A1A1A")
    body = Font(name=F, size=10)
    bold = Font(name=F, size=10, bold=True)
    link = Font(name=F, size=10, color="2E5AAC", underline="single")
    thin = Border(bottom=Side(style="thin", color="E4E2DD"))
    sev_fill = {"BROKEN": PatternFill("solid", fgColor="FDE8E6"),
                "MISSING": PatternFill("solid", fgColor="FDF1DC"),
                "CHECK": PatternFill("solid", fgColor="E6EDF8")}
    sev_font = {"BROKEN": Font(name=F, size=10, bold=True, color="B42318"),
                "MISSING": Font(name=F, size=10, bold=True, color="A15C07"),
                "CHECK": Font(name=F, size=10, bold=True, color="2E5AAC")}
    devs = meta["devices"]
    sev = Counter(i["severity"] for i in issues)
    by = _counts(meta, issues)
    rows_all = merge(issues)

    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    ws["A1"] = f"BeastLife product page check — {meta['run_at']}"
    ws["A1"].font = Font(name=F, size=14, bold=True)
    ws["A2"] = (f"{meta['products']} products scanned on {', '.join(dl(d) for d in devs)} · "
                f"{meta['assets_checked']} images and {meta['links_checked']} links checked · {meta['duration_min']} min")
    ws["A2"].font = Font(name=F, size=10, color="6B6B6B")
    note_col = len(devs) + 3
    for n in meta.get("notes") or []:
        ws.cell(3, 1, "Note: " + n).font = Font(name=F, size=10, bold=True, color="B42318")
    rows = [("Broken", sev.get("BROKEN", 0), "Shopper sees an error: image/link doesn't load"),
            ("Missing", sev.get("MISSING", 0), "Something expected isn't on the page"),
            ("To check", sev.get("CHECK", 0), "Swatch links point somewhere inconsistent"),
            ("Products affected", len({i["product"] for i in issues}), "")]
    if not meta.get("first_run"):
        rows += [("New since last run", meta["new"], "See 'New issues' tab"),
                 ("Fixed since last run", meta["resolved"], "See 'Fixed' tab")]
    r = 4
    for label, val, note in rows:
        ws.cell(r, 1, label).font = bold
        ws.cell(r, 2, val).font = Font(name=F, size=11, bold=True,
                                       color={"Broken": "B42318", "Missing": "A15C07", "To check": "2E5AAC"}.get(label, "1A1A1A"))
        ws.cell(r, note_col, note).font = Font(name=F, size=9, color="6B6B6B")
        r += 1
    r += 1
    hdr = ["Product category", "Broken", "Missing", "To check", "Products"]
    for c, h in enumerate(hdr, 1):
        cell = ws.cell(r, c, h)
        cell.font, cell.fill = head_font, head_fill
    for cat, rs in group_by_category(rows_all, meta.get("category_rules")):
        r += 1
        sv = Counter(x["severity"] for x in rs)
        vals = [cat, sv.get("BROKEN", 0), sv.get("MISSING", 0), sv.get("CHECK", 0),
                len({x["url"] for x in rs}) if cat != "Whole site" else "all"]
        for c, v in enumerate(vals, 1):
            cell = ws.cell(r, c, v)
            cell.font = body
            cell.border = thin
            if c > 1:
                cell.alignment = Alignment(horizontal="center")
        ws.cell(r, 1).hyperlink = f"#'{sheet_name(cat)}'!A1"
        ws.cell(r, 1).font = Font(name=F, size=10, color="2E5AAC", underline="single")
    r += 2
    ws.cell(r, 1, "One tab per product category (click a category above to jump to it). Each row is one problem: "
                  "click the product name to open the page. 'All issues' has everything in one list.").font = Font(name=F, size=9, italic=True, color="6B6B6B")
    ws.column_dimensions["A"].width = 32
    for c in range(2, 6):
        ws.column_dimensions[get_column_letter(c)].width = 11
    ws.column_dimensions[get_column_letter(note_col)].width = 60

    cols = [("Severity", 11), ("New", 7), ("Product", 42), ("Section", 18), ("Devices", 16),
            ("What's wrong", 62), ("What to do", 52), ("Broken image / link", 48), ("Product page link", 48)]

    def issue_sheet(title, rows_, with_new=True):
        sh = wb.create_sheet(title)
        rows_ = sorted(rows_, key=lambda r: (SEV_ORDER.get(r["severity"], 9), r.get("title") or r["product"], r["section"]))
        use = [c for c in cols if with_new or c[0] != "New"]
        for c, (h, w) in enumerate(use, 1):
            cell = sh.cell(1, c, h)
            cell.font, cell.fill = head_font, head_fill
            sh.column_dimensions[get_column_letter(c)].width = w
        for rr, i in enumerate(rows_, 2):
            det = i.get("detail") or ""
            vals = {"Severity": i["severity"].title(), "New": "new" if i.get("new") else "",
                    "Product": i.get("title") or i["product"], "Section": i["section"], "Devices": i["devices_label"],
                    "What's wrong": i["what"], "What to do": i["fix"],
                    "Broken image / link": det, "Product page link": i["url"]}
            for c, (h, _) in enumerate(use, 1):
                cell = sh.cell(rr, c, vals[h])
                cell.font = body
                cell.border = thin
                cell.alignment = Alignment(vertical="top", wrap_text=h in ("What's wrong", "What to do", "Product"))
                if h == "Product":
                    cell.hyperlink, cell.font = i["url"], Font(name=F, size=10, color="2E5AAC", underline="single", bold=True)
                if h in ("Broken image / link", "Product page link") and str(vals[h]).startswith("http") and " " not in str(vals[h]):
                    cell.hyperlink = vals[h]
                    cell.font = link
                if h == "Severity":
                    cell.font, cell.fill = sev_font.get(i["severity"], body), sev_fill.get(i["severity"], PatternFill())
        if not rows_:
            sh.cell(2, 1, "Nothing here.").font = body
        sh.freeze_panes = "D2" if with_new else "C2"
        sh.auto_filter.ref = f"A1:{get_column_letter(len(use))}{max(2, len(rows_) + 1)}"
        return sh

    for cat, rs in group_by_category(rows_all, meta.get("category_rules")):
        issue_sheet(sheet_name(cat), rs)
    issue_sheet("All issues", rows_all)
    if not meta.get("first_run"):
        issue_sheet("New issues", [x for x in rows_all if x["new"]], with_new=False)
        issue_sheet("Fixed", merge(fixed), with_new=False)
    wb.save(path)
    return path
