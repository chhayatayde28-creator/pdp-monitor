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

    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    ws["A1"] = f"BeastLife product page check — {meta['run_at']}"
    ws["A1"].font = Font(name=F, size=14, bold=True)
    ws["A2"] = (f"{meta['products']} products scanned on {', '.join(dl(d) for d in devs)} · "
                f"{meta['assets_checked']} images and {meta['links_checked']} links checked · {meta['duration_min']} min")
    ws["A2"].font = Font(name=F, size=10, color="6B6B6B")
    rows = [("Broken", sev.get("BROKEN", 0), "Shopper sees an error: image/link doesn't load"),
            ("Missing", sev.get("MISSING", 0), "Something expected isn't on the page"),
            ("To check", sev.get("CHECK", 0), "Swatch links point somewhere inconsistent"),
            ("Products affected", len({i["product"] for i in issues}), "")]
    if not meta.get("first_run"):
        rows += [("New since last run", meta["new"], "See 'New issues' tab"),
                 ("Fixed since last run", meta["resolved"], "See 'Fixed' tab")]
    note_col = len(devs) + 3
    r = 4
    for n in meta.get("notes") or []:
        ws.cell(3, 1, "Note: " + n).font = Font(name=F, size=10, bold=True, color="B42318")
    for label, val, note in rows:
        ws.cell(r, 1, label).font = bold
        ws.cell(r, 2, val).font = Font(name=F, size=11, bold=True,
                                       color={"Broken": "B42318", "Missing": "A15C07", "To check": "2E5AAC"}.get(label, "1A1A1A"))
        ws.cell(r, note_col, note).font = Font(name=F, size=9, color="6B6B6B")
        r += 1
    r += 1
    hdr = ["Section"] + [dl(d) for d in devs]
    for c, h in enumerate(hdr, 1):
        cell = ws.cell(r, c, h)
        cell.font, cell.fill = head_font, head_fill
    for s in SECTIONS:
        if s == "Page" and s not in by:
            continue
        r += 1
        ws.cell(r, 1, s).font = body
        for c, d in enumerate(devs, 2):
            ws.cell(r, c, by[s].get(d, 0)).font = body
            ws.cell(r, c).alignment = Alignment(horizontal="center")
        for c in range(1, len(hdr) + 1):
            ws.cell(r, c).border = thin
    r += 2
    ws.cell(r, 1, "Counts are a snapshot of this run. Filter the 'All issues' tab by Section, Device or Product.").font = \
        Font(name=F, size=9, italic=True, color="6B6B6B")
    ws.column_dimensions["A"].width = 26
    for c in range(2, len(devs) + 2):
        ws.column_dimensions[get_column_letter(c)].width = 12
    ws.column_dimensions[get_column_letter(len(devs) + 2)].width = 3
    ws.column_dimensions[get_column_letter(note_col)].width = 48

    cols = [("Severity", 11), ("New", 7), ("Section", 20), ("Device", 10), ("Product", 44),
            ("Issue", 56), ("Broken image / link", 60), ("Product page", 60)]

    def issue_sheet(title, items, with_new=True):
        sh = wb.create_sheet(title)
        use = [c for c in cols if with_new or c[0] != "New"]
        for c, (h, w) in enumerate(use, 1):
            cell = sh.cell(1, c, h)
            cell.font, cell.fill = head_font, head_fill
            sh.column_dimensions[get_column_letter(c)].width = w
        items = sorted(items, key=lambda i: (SEV_ORDER.get(i["severity"], 9), i["section"], i["product"], i["device"]))
        for rr, i in enumerate(items, 2):
            vals = {"Severity": i["severity"].title(), "New": "new" if i.get("new") else "",
                    "Section": i["section"], "Device": dl(i["device"]), "Product": i["product"],
                    "Issue": i["issue"], "Broken image / link": i["detail"], "Product page": i["url"]}
            for c, (h, _) in enumerate(use, 1):
                cell = sh.cell(rr, c, vals[h])
                cell.font = body
                cell.border = thin
                cell.alignment = Alignment(vertical="top", wrap_text=h == "Issue")
                if h in ("Broken image / link", "Product page") and str(vals[h]).startswith("http") and " " not in str(vals[h]):
                    cell.hyperlink = vals[h]
                    cell.font = link
                if h == "Severity":
                    cell.font, cell.fill = sev_font.get(i["severity"], body), sev_fill.get(i["severity"], PatternFill())
        if not items:
            sh.cell(2, 1, "Nothing here.").font = body
        sh.freeze_panes = "A2"
        sh.auto_filter.ref = f"A1:{get_column_letter(len(use))}{max(2, len(items) + 1)}"
        return sh

    issue_sheet("All issues", issues)
    if not meta.get("first_run"):
        issue_sheet("New issues", [i for i in issues if i.get("new")], with_new=False)
        issue_sheet("Fixed", fixed, with_new=False)
    wb.save(path)
    return path
