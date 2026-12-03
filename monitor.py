#!/usr/bin/env python3
"""
BeastLife product-page monitor.

Opens every product page on desktop and mobile, checks the five PDP sections
(listing images, flavour/weight swatches, key benefits, lab reports, A+ content),
plus every other image and link on the page, then writes a report and sends it.

    python monitor.py                 # full run
    python monitor.py --limit 5       # quick test on 5 products
    python monitor.py --no-notify     # don't send anything
"""
import argparse
import asyncio
import csv
import json
import os
import re
import sys
import time
from collections import defaultdict
from datetime import datetime, timezone, timedelta
from pathlib import Path
from urllib.parse import urlparse, urljoin, unquote
import xml.etree.ElementTree as ET

import aiohttp
import yaml
from playwright.async_api import async_playwright

import notify
import report
from report import dl

ROOT = Path(__file__).parent
EXTRACT_JS = (ROOT / "extract.js").read_text()
IST = timezone(timedelta(hours=5, minutes=30))
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36 PDP-Monitor")

SECTION_NAMES = {
    "page": "Page",
    "gallery": "Listing images",
    "flavours": "Flavour swatches",
    "weights": "Weight options",
    "keyBenefits": "Key benefits",
    "labReports": "Lab reports",
    "aplus": "A+ content",
    "other": "Other images & links",
}

SKIP_LINK = re.compile(r"^(javascript:|mailto:|tel:|sms:|whatsapp:|#|data:)", re.I)


def log(*a):
    print(datetime.now(IST).strftime("%H:%M:%S"), *a, flush=True)


# --------------------------------------------------------------------------- config
def load_config(path):
    cfg = yaml.safe_load(Path(path).read_text())
    cfg["site"] = cfg["site"].rstrip("/")
    return cfg


def checks_for(cfg, url):
    """Base check settings with any matching per-product overrides applied."""
    checks = json.loads(json.dumps(cfg["checks"]))
    for ov in cfg.get("overrides") or []:
        if ov.get("match") and ov["match"] in url:
            for k, v in ov.items():
                if k != "match" and isinstance(v, dict):
                    checks.setdefault(k, {}).update(v)
    return checks


def handle_of(url):
    path = urlparse(url).path.rstrip("/").lower()
    m = re.search(r"/products/([^/?#]+)", path)
    return m.group(1) if m else path


# --------------------------------------------------------------------------- discovery
async def discover(cfg, session):
    site = cfg["site"]
    if cfg.get("only_urls"):
        return [urljoin(site + "/", u) for u in cfg["only_urls"]]
    urls = []
    if cfg.get("discovery", "sitemap") == "sitemap":
        try:
            async with session.get(f"{site}/sitemap.xml") as r:
                root = ET.fromstring(await r.text())
            ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
            subs = [l.text for l in root.findall(".//s:loc", ns) if "sitemap_products" in l.text]
            for sm in subs:
                async with session.get(sm) as r:
                    sroot = ET.fromstring(await r.text())
                for u in sroot.findall("./s:url/s:loc", ns):
                    if "/products/" in u.text:
                        urls.append(u.text.strip())
        except Exception as e:  # fall back to products.json
            log("sitemap failed, using products.json:", e)
    if not urls:
        page = 1
        while True:
            async with session.get(f"{site}/products.json?limit=250&page={page}") as r:
                data = await r.json(content_type=None)
            prods = data.get("products", [])
            if not prods:
                break
            urls += [f"{site}/products/{p['handle']}" for p in prods]
            page += 1
    excl = cfg.get("exclude_url_contains") or []
    seen, out = set(), []
    for u in urls:
        if any(x in u for x in excl) or u in seen:
            continue
        seen.add(u)
        out.append(u)
    return out


# --------------------------------------------------------------------------- browser crawl
AUTO_SCROLL = """
async () => {
  const step = Math.max(300, Math.floor(window.innerHeight * 0.8));
  for (let y = 0; y < document.documentElement.scrollHeight; y += step) {
    window.scrollTo(0, y);
    await new Promise(r => setTimeout(r, 80));
  }
  window.scrollTo(0, document.documentElement.scrollHeight);
  await new Promise(r => setTimeout(r, 400));
}
"""


async def crawl_page(context, url, timeout_ms, blocked=None):
    page = await context.new_page()
    failed_assets = {}  # url -> status / error
    blocked = blocked if blocked is not None else set()

    seen_assets = {}  # url -> HTTP status, for every image the browser actually fetched

    def on_response(resp):
        try:
            rt = resp.request.resource_type
            if rt in ("image", "media"):
                seen_assets[resp.url] = resp.status
            if rt in ("image", "media") and resp.status >= 400:
                failed_assets[resp.url] = f"HTTP {resp.status}"
        except Exception:
            pass

    def on_failed(req):
        try:
            if req.resource_type in ("image", "media") and req.url not in blocked:
                err = req.failure or "failed"
                if not re.search(r"ERR_ABORTED|cancel|NS_BINDING_ABORTED", str(err), re.I):  # cancelled ≠ broken
                    failed_assets[req.url] = str(err)
        except Exception:
            pass

    page.on("response", on_response)
    page.on("requestfailed", on_failed)
    result = {"url": url, "status": None, "error": None, "data": None, "failed_assets": failed_assets,
              "seen_assets": seen_assets}
    try:
        resp = await page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
        result["status"] = resp.status if resp else None
        result["final_url"] = page.url
        if resp and resp.status >= 400:
            return result
        try:
            await page.wait_for_load_state("load", timeout=10000)
        except Exception:
            pass
        await page.evaluate(AUTO_SCROLL)
        try:
            await page.wait_for_load_state("networkidle", timeout=2500)
        except Exception:
            pass
        result["data"] = await page.evaluate(EXTRACT_JS)
    except Exception as e:
        result["error"] = str(e).splitlines()[0][:300]
    finally:
        await page.close()
    return result


async def crawl_device(pw, browser, cfg, device_name, urls):
    dcfg = cfg["devices"][device_name]
    if browser is None:
        return {u: {"url": u, "status": None, "error": "browser unavailable", "data": None,
                    "failed_assets": {}} for u in urls}
    if dcfg.get("playwright_device"):
        opts = dict(pw.devices[dcfg["playwright_device"]])
    else:
        opts = {"viewport": dcfg["viewport"], "user_agent": UA}
    opts.pop("default_browser_type", None)
    context = await browser.new_context(**opts, locale="en-IN", timezone_id="Asia/Kolkata")
    # Only the store and Shopify's CDN are needed for the checks. Trackers, chat widgets,
    # review apps, fonts and videos are skipped — they're most of the load time.
    site_host = urlparse(cfg["site"]).netloc.replace("www.", "")
    blocked = set()

    async def route(r):
        req = r.request
        host = urlparse(req.url).netloc
        first_party = host.endswith(site_host) or host.endswith("cdn.shopify.com") or host.endswith("shopifycdn.net") \
            or host.endswith("shopifycdn.com")
        if req.resource_type in ("font", "media", "websocket") or not (first_party or req.url.startswith("data:")):
            blocked.add(req.url)
            await r.abort()
        else:
            await r.continue_()
    if cfg.get("block_third_party", True):
        await context.route("**/*", route)
    sem = asyncio.Semaphore(cfg.get("concurrency", 4))
    timeout_ms = cfg.get("page_timeout_seconds", 60) * 1000
    results = {}
    done = 0

    cool_until = [0.0]  # when the store says "slow down" (429), every page on this machine waits

    async def one(u):
        nonlocal done
        async with sem:
            t0 = time.time()
            r = None
            for attempt in range(5):
                wait = cool_until[0] - time.time()
                if wait > 0:
                    await asyncio.sleep(wait)
                r = await crawl_page(context, u, timeout_ms, blocked)
                if r["status"] == 429:
                    cool_until[0] = max(cool_until[0], time.time() + 20 * (attempt + 1))
                    continue
                if r["error"] or (r["status"] and r["status"] >= 500):
                    await asyncio.sleep(5)
                    continue
                break
            r["seconds"] = round(time.time() - t0, 1)
            results[u] = r
            done += 1
            if done % 20 == 0 or done == len(urls):
                log(f"  {device_name}: {done}/{len(urls)} pages")

    await asyncio.gather(*(one(u) for u in urls))
    n429 = sum(1 for r in results.values() if r.get("status") == 429)
    if n429:
        log(f"  {device_name}: {n429} pages still rate-limited after retries")
    await context.close()
    return results


# --------------------------------------------------------------------------- http checks
class LinkChecker:
    """Checks URLs politely. Shopify rate-limits (HTTP 429) bursts, so requests to the
    store go one or two at a time, and a URL still rate-limited after several tries is
    reported as 'not verified' rather than broken."""

    def __init__(self, session, site):
        self.session = session
        self.site_host = urlparse(site).netloc
        self.cache = {}
        self.known_ok = set()                 # product pages the browser already loaded fine
        self.known_status = {}                # images the browser already fetched -> status
        self.sem_store = asyncio.Semaphore(2)  # beastlife.in itself
        self.sem_other = asyncio.Semaphore(16)  # Shopify CDN (incl. store/cdn/…) + external sites
        self.rate_limited = set()

    def internal(self, url):
        h = urlparse(url).netloc
        return h == self.site_host or h.endswith("cdn.shopify.com") or h.endswith("shopify.com")

    async def _fetch(self, url):
        if url in self.known_ok:
            return {"status": 200, "final": url, "ctype": "text/html"}
        if url in self.known_status:
            return {"status": self.known_status[url], "final": url, "ctype": "image/*"}
        pu = urlparse(url)
        # the store's /cdn/ paths are served by Shopify's CDN, not the store app — no need to throttle
        store = pu.netloc == self.site_host and not pu.path.startswith("/cdn/")
        sem = self.sem_store if store else self.sem_other
        method = "HEAD"
        last = None
        for attempt in range(4):
            try:
                async with sem:
                    if store:
                        await asyncio.sleep(0.4)
                    async with self.session.request(method, url, allow_redirects=True,
                                                    timeout=aiohttp.ClientTimeout(total=40)) as r:
                        if r.status == 429:
                            wait = float(r.headers.get("Retry-After") or 0) or 5 * 2 ** attempt
                            last = {"status": 429, "final": str(r.url), "ctype": ""}
                        elif method == "HEAD" and r.status in (400, 403, 404, 405, 501):
                            method = "GET"  # some servers reject HEAD — confirm with GET
                            continue
                        else:
                            if method == "GET":
                                await r.content.read(2048)
                            return {"status": r.status, "final": str(r.url),
                                    "ctype": r.headers.get("Content-Type", ""),
                                    "length": r.headers.get("Content-Length")}
                await asyncio.sleep(min(wait, 30))
            except aiohttp.ClientConnectorError as e:
                last = {"status": None, "error": "can't connect", "conn": True, "final": url, "ctype": ""}
                await asyncio.sleep(3)
            except Exception as e:
                # header too large, odd responses etc. — the site answered, so not "broken"
                last = {"status": None, "error": type(e).__name__, "conn": False, "final": url, "ctype": ""}
                if method == "HEAD":
                    method = "GET"
                await asyncio.sleep(2)
        if last and last.get("status") == 429:
            self.rate_limited.add(url)
        return last

    @staticmethod
    def img_key(url):
        """Same image at different sizes = one check (drop width/height/crop params)."""
        pu = urlparse(url)
        if "/cdn/shop/" in pu.path or pu.netloc.endswith("cdn.shopify.com"):
            q = "&".join(x for x in pu.query.split("&") if x and not re.match(r"(width|height|crop|format|pad_color)=", x))
            return pu._replace(query=q).geturl()
        return url

    async def check(self, url):
        if url not in self.cache:
            self.cache[url] = asyncio.ensure_future(self._fetch(url))
        return await self.cache[url]

    def verdict(self, url, res, kind="link"):
        """Return a problem string, or None if fine (or if it couldn't be verified)."""
        if res is None:
            return None
        st = res.get("status")
        internal = self.internal(url)
        if st == 429:
            return None  # rate-limited, not broken — counted separately
        if st is None:
            return "can't connect" if res.get("conn") else None
        if internal:
            if st >= 400:
                return f"HTTP {st}"
            if kind == "image" and res.get("ctype") and not res["ctype"].startswith("image") \
                    and "octet-stream" not in res["ctype"]:
                return f"not an image (served as {res['ctype'].split(';')[0]})"
            if kind == "image" and res.get("length") == "0":
                return "empty file (0 bytes)"
            return None
        # external sites often block bots (403/429/999); only flag clear breakage
        if st in (404, 410) or st >= 500:
            return f"HTTP {st}"
        return None


# --------------------------------------------------------------------------- analysis
def analyse(cfg, urls, crawls, checker_results, checker):
    """Turn raw crawl data into a flat issue list."""
    issues = []

    titles = {}
    for res in crawls.values():
        for u, r in res.items():
            if r.get("data") and r["data"].get("title") and handle_of(r.get("final_url") or u) == handle_of(u):
                titles.setdefault(u, re.sub(r"[\s|–-]*BeastLife\s*$", "", r["data"]["title"]).strip(" |–-"))

    def add(url, device, section, severity, issue, detail=""):
        issues.append({
            "product": handle_of(url), "title": titles.get(url) or unquote(handle_of(url)).replace("-", " ").strip(), "url": url, "device": device,
            "section": SECTION_NAMES[section], "severity": severity,
            "issue": issue, "detail": detail,
        })

    def img_issue(url, device, section, im, label):
        if not im["src"] or im["src"].startswith("data:"):
            if not im.get("placeholder"):  # a lazy-load placeholder isn't broken
                add(url, device, section, "BROKEN", f"{label}: image has no source", "")
            return
        res = checker_results.get(im["src"])
        v = checker.verdict(im["src"], res, "image")
        if v:
            add(url, device, section, "BROKEN", f"{label}: image {v}", im["src"])
        elif im["complete"] and im["naturalWidth"] == 0 and not im.get("placeholder") \
                and ".svg" not in im["src"].lower():
            add(url, device, section, "BROKEN", f"{label}: image doesn't render in the browser", im["src"])

    def link_issue(url, device, section, href, label, expect_product=False):
        if not href:
            add(url, device, section, "BROKEN", f"'{label}' has no link", "")
            return
        res = checker_results.get(href)
        v = checker.verdict(href, res)
        if v:
            add(url, device, section, "BROKEN", f"'{label}' link: {v}", href)
        elif expect_product and res and "/products/" not in urlparse(res["final"]).path:
            add(url, device, section, "BROKEN", f"'{label}' redirects away from a product page", f"{href} → {res['final']}")

    by_device_handle = defaultdict(dict)  # device -> handle -> data
    for device, res in crawls.items():
        for u, r in res.items():
            if r.get("data"):
                by_device_handle[device][handle_of(u)] = r["data"]

    for device, res in crawls.items():
        for url in urls:
            r = res.get(url)
            ck = checks_for(cfg, url)
            if r is None:
                continue
            if r["status"] == 429:
                add(url, device, "page", "CHECK", "Page couldn't be scanned (store busy)", "")
                continue
            if r["status"] and r["status"] >= 400:
                add(url, device, "page", "BROKEN", f"Product page returns HTTP {r['status']}", url)
                continue
            if not r.get("data") and r.get("error") == "browser unavailable":
                continue
            if not r.get("data"):
                add(url, device, "page", "CHECK", "Page couldn't be scanned (timed out or errored)", r.get("error") or "")
                continue
            if r.get("final_url") and handle_of(r["final_url"]) != handle_of(url):
                add(url, device, "page", "CHECK", "Product URL redirects to a different page", r["final_url"])
            s = r["data"]["sections"]

            # 1. Listing images
            g = s["gallery"]
            if not g["present"] or len(g["main"]) < ck["gallery"].get("min_images", 1):
                add(url, device, "gallery", "MISSING", "No listing images in the product gallery")
            for i, im in enumerate(g["main"], 1):
                img_issue(url, device, "gallery", im, f"Gallery image {i}")
            for i, im in enumerate([t for t in g["thumbs"] if t["visible"]], 1):
                img_issue(url, device, "gallery", im, f"Thumbnail {i}")

            # 2. Swatches
            for key, label in (("flavours", "flavour"), ("weights", "weight")):
                sec = s[key]
                items = sec["items"]
                if not items:
                    if ck[key].get("expected", True):
                        add(url, device, key, "MISSING", f"No {label} options on this page")
                    continue
                if sec.get("visible") is False:
                    add(url, device, key, "MISSING", f"{label.title()} options exist but are hidden on {dl(device)}")
                actives = [it for it in items if it["active"]]
                if len(actives) == 0:
                    add(url, device, key, "CHECK", f"No {label} is shown as selected")
                elif len(actives) > 1:
                    add(url, device, key, "CHECK", f"{len(actives)} {label}s shown as selected",
                        ", ".join(a["label"] for a in actives))
                elif actives[0]["absHref"] and handle_of(actives[0]["absHref"]) != handle_of(url):
                    add(url, device, key, "CHECK", f"Selected {label} '{actives[0]['label']}' links to a different product",
                        actives[0]["absHref"])
                labels = defaultdict(list)
                for it in items:
                    labels[handle_of(it["absHref"])].append(it["label"])
                    if not it["label"]:
                        add(url, device, key, "CHECK", f"A {label} option has no name", it["absHref"])
                    link_issue(url, device, key, it["absHref"], it["label"] or label, expect_product=True)
                    if it.get("img"):
                        img_issue(url, device, key, it["img"], f"'{it['label']}' swatch")
                for h, labs in labels.items():
                    if len(labs) > 1 and h:
                        add(url, device, key, "CHECK", f"Different {label}s link to the same page", f"{', '.join(labs)} → {h}")

            # 3. Key benefits
            kb = s["keyBenefits"]
            if not kb["present"] or not kb["visibleCopy"]:
                if ck["key_benefits"].get("expected", True):
                    add(url, device, "keyBenefits", "MISSING",
                        "Key benefits section missing" if not kb["present"] else f"Key benefits not shown on {dl(device)}")
            else:
                exp = ck["key_benefits"].get("expected_count")
                if exp and len(kb["slides"]) < exp:
                    add(url, device, "keyBenefits", "MISSING", f"Only {len(kb['slides'])} of {exp} key benefits")
                for i, sl in enumerate(kb["slides"], 1):
                    if sl["img"]:
                        img_issue(url, device, "keyBenefits", sl["img"], f"Benefit {i}")
                    elif not sl["text"]:
                        add(url, device, "keyBenefits", "MISSING", f"Benefit {i} is empty")

            # 4. Lab reports
            lab = s["labReports"]
            lr = ck["lab_reports"]
            if not lab["present"]:
                if lr.get("expected", True):
                    add(url, device, "labReports", "MISSING", "Lab reports section missing")
            else:
                have = {l["label"].strip().lower(): l for l in lab["links"]}
                for req in lr.get("required_links") or []:
                    if req.lower() not in have:
                        add(url, device, "labReports", "MISSING", f"'{req}' link missing")
                for l in lab["links"]:
                    link_issue(url, device, "labReports", l["absHref"], l["label"] or "lab report")

            # 5. A+ content
            ap = s["aplus"]
            shown_ap = [im for im in ap["images"] if im["visible"]]
            if not ap["present"] or len(shown_ap) < ck["aplus"].get("min_images", 1):
                if ck["aplus"].get("expected", True):
                    add(url, device, "aplus", "MISSING", f"No A+ content images shown on {dl(device)}")
            for i, im in enumerate(shown_ap, 1):
                img_issue(url, device, "aplus", im, f"A+ image {i}")

            # Other images that failed while the page loaded, outside the sections above
            section_srcs = set()
            for im in g["main"] + g["thumbs"] + ap["images"]:
                section_srcs.add(im["src"])
            for sl in kb["slides"]:
                if sl["img"]:
                    section_srcs.add(sl["img"]["src"])
            for k in ("flavours", "weights"):
                for it in s[k]["items"]:
                    if it.get("img"):
                        section_srcs.add(it["img"]["src"])
            for a_url, why in r["failed_assets"].items():
                if a_url not in section_srcs and checker.internal(a_url):
                    add(url, device, "other", "BROKEN", f"Image failed to load ({why})", a_url)

            # Other links on the page (desktop only — same links on mobile)
            if device == "desktop":
                section_links = {it["absHref"] for k in ("flavours", "weights") for it in s[k]["items"]}
                section_links |= {l["absHref"] for l in lab["links"]}
                seen = set()
                for l in r["data"]["links"]:
                    h = l["absHref"].split("#")[0]
                    if not h or SKIP_LINK.match(l["href"] or "") or h in section_links or h in seen:
                        continue
                    seen.add(h)
                    v = checker.verdict(h, checker_results.get(h))
                    if v:
                        add(url, device, "other", "BROKEN", f"Link '{l['label'] or h}': {v}", h)

    import difflib

    def norm(lbl):
        return re.sub(r"[^a-z0-9]", "", (lbl or "").lower().replace("&", "and"))

    def same_label(a, b):
        a, b = norm(a), norm(b)
        return a == b or (a and b and difflib.SequenceMatcher(None, a, b).ratio() >= 0.8)

    # Interlinking — do the swatches point at each other consistently?
    for device, pages in by_device_handle.items():
        for h, data in pages.items():
            url = data["url"]
            for key, label in (("flavours", "flavour"), ("weights", "weight")):
                for it in data["sections"][key]["items"]:
                    th = handle_of(it["absHref"])
                    if it["active"] or th == h or th not in pages:
                        continue
                    target = pages[th]["sections"][key]["items"]
                    t_active = [t for t in target if t["active"]]
                    if t_active and it["label"] and not same_label(t_active[0]["label"], it["label"]):
                        add(url, device, key, "CHECK",
                            f"'{it['label']}' opens a page where '{t_active[0]['label']}' is selected", it["absHref"])
                    # can the shopper get back to this page's option from there? (by name — the
                    # other page may correctly link to a different size of the same flavour)
                    mine = [x for x in data["sections"][key]["items"] if x["active"]]
                    if target and mine and mine[0]["label"] and \
                            not any(same_label(t["label"], mine[0]["label"]) for t in target):
                        add(url, device, key, "CHECK",
                            f"'{it['label']}' page doesn't offer '{mine[0]['label']}'",
                            it["absHref"])

    # drop anything the user asked to ignore (config: ignore_links_containing)
    ignore = [x for x in (cfg.get("ignore_links_containing") or []) if x]
    if ignore:
        issues = [i for i in issues if not any(x in (i.get("detail") or "") for x in ignore)]

    # de-duplicate
    uniq, keys = [], set()
    for i in issues:
        k = (i["url"], i["device"], i["section"], i["issue"], i["detail"])
        if k not in keys:
            keys.add(k)
            i["key"] = "|".join(k)
            uniq.append(i)
    return uniq


def collect_urls(crawls):
    imgs, links = set(), set()
    for res in crawls.values():
        for r in res.values():
            d = r.get("data")
            if not d:
                continue
            s = d["sections"]
            g = s["gallery"]
            for im in g["main"] + g["thumbs"] + s["aplus"]["images"]:
                if im["src"] and not im["src"].startswith("data:"):
                    imgs.add(im["src"])
            for sl in s["keyBenefits"]["slides"]:
                if sl["img"] and sl["img"]["src"]:
                    imgs.add(sl["img"]["src"])
            for k in ("flavours", "weights"):
                for it in s[k]["items"]:
                    if it["absHref"]:
                        links.add(it["absHref"])
                    if it.get("img") and it["img"]["src"]:
                        imgs.add(it["img"]["src"])
            for l in s["labReports"]["links"]:
                if l["absHref"]:
                    links.add(l["absHref"])
            for l in d["links"]:
                h = (l["absHref"] or "").split("#")[0]
                if h and not SKIP_LINK.match(l["href"] or "") and h.startswith("http"):
                    links.add(h)
    return imgs, links


# --------------------------------------------------------------------------- main
async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=str(ROOT / "config.yaml"))
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--out", default=str(ROOT / "output"))
    ap.add_argument("--state", default=str(ROOT / "state" / "last_run.json"))
    ap.add_argument("--no-notify", action="store_true")
    ap.add_argument("--devices", default="", help="comma list, e.g. ios — default: all in config")
    ap.add_argument("--shard", default="", help="e.g. 2/3 — scan only this slice of the products")
    ap.add_argument("--raw-out", default="", help="scan only: save raw results to this folder and stop")
    ap.add_argument("--from-raw", default="", help="skip scanning: build the report from raw files in this folder")
    args = ap.parse_args()

    cfg = load_config(args.config)
    if args.devices:
        cfg["devices"] = {d: cfg["devices"][d] for d in args.devices.split(",") if d in cfg["devices"]}
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    started = time.time()
    run_at = datetime.now(IST)

    headers = {"User-Agent": UA}
    async with aiohttp.ClientSession(headers=headers, max_line_size=65536, max_field_size=65536) as session:
        crawls, notes = {}, []
        if args.from_raw:
            # report job: combine what the parallel scan jobs saved
            urls_set, scan_secs = set(), []
            for f in sorted(Path(args.from_raw).rglob("raw-*.json")):
                part = json.loads(f.read_text())
                urls_set.update(part["urls"])
                notes += part.get("notes", [])
                scan_secs.append(part.get("seconds", 0))
                for dev, res in part["crawls"].items():
                    crawls.setdefault(dev, {}).update(res)
            urls = sorted(urls_set)
            expected = list(cfg["devices"])
            for dev in expected:
                if dev not in crawls:
                    notes.append(f"{dl(dev)} scan didn't finish — {dl(dev)} pages are missing from this report")
            cfg["devices"] = {d: cfg["devices"][d] for d in expected if d in crawls} or cfg["devices"]
            log(f"Loaded {len(urls)} products from {len(scan_secs)} scan parts")
        else:
            urls = sorted(await discover(cfg, session))
            if args.limit:
                urls = urls[: args.limit]
            if args.shard:
                k, n = (int(x) for x in args.shard.split("/"))
                urls = urls[k - 1::n]
            log(f"{len(urls)} product pages to scan on {', '.join(cfg['devices'])}")
            async with async_playwright() as pw:
                browsers = {}
                for device, dcfg in cfg["devices"].items():
                    engine = dcfg.get("browser", "chromium")
                    if engine not in browsers:
                        try:
                            launcher = getattr(pw, engine)
                            browsers[engine] = await launcher.launch(
                                args=["--disable-dev-shm-usage"] if engine == "chromium" else [])
                        except Exception as e:
                            log(f"Couldn't start {engine}: {str(e).splitlines()[0]}")
                            browsers[engine] = None
                            notes.append(f"{engine} browser couldn't start — {dl(device)} pages weren't scanned this run")
                    log(f"Scanning {device} ({engine})…")
                    t0 = time.time()
                    crawls[device] = await crawl_device(pw, browsers[engine], cfg, device, urls)
                    secs = [r.get("seconds", 0) for r in crawls[device].values()]
                    if secs:
                        log(f"  {device}: {len(secs)} pages in {round((time.time() - t0) / 60, 1)} min "
                            f"(avg {round(sum(secs) / len(secs), 1)}s per page)")
                for b in browsers.values():
                    if b:
                        await b.close()
            if args.raw_out:
                rd = Path(args.raw_out)
                rd.mkdir(parents=True, exist_ok=True)
                tag = "-".join(cfg["devices"]) + (f"-{args.shard.replace('/', 'of')}" if args.shard else "")
                (rd / f"raw-{tag}.json").write_text(json.dumps(
                    {"urls": urls, "crawls": crawls, "notes": notes, "seconds": round(time.time() - started)}))
                log(f"Saved raw results for {tag}")
                return

        imgs, links = collect_urls(crawls)
        _ign = [x for x in (cfg.get("ignore_links_containing") or []) if x]
        links = {u for u in links if not any(x in u for x in _ign)}
        log(f"Checking {len(imgs)} images and {len(links)} links…")
        checker = LinkChecker(session, cfg["site"])
        # product pages the browser already opened fine don't need checking again
        for res in crawls.values():
            for u, r in res.items():
                if r.get("status") and r["status"] < 400 and r.get("final_url") \
                        and handle_of(r["final_url"]) == handle_of(u):
                    checker.known_ok.add(u)
        okh = {handle_of(u) for u in checker.known_ok}
        for u in links:
            if "/products/" in u and handle_of(u) in okh:
                checker.known_ok.add(u)
        for res in crawls.values():
            for r in res.values():
                for a, st in (r.get("seen_assets") or {}).items():
                    if st and (a not in checker.known_status or st < checker.known_status[a]):
                        checker.known_status[a] = st
        # an image the browser fetched fine at one size is fine at every size
        for a, st in list(checker.known_status.items()):
            k = checker.img_key(a)
            if st < 400 and k not in checker.known_status:
                checker.known_status[k] = st
        img_map = {u: (u if u in checker.known_status else checker.img_key(u)) for u in imgs}
        to_check = set(img_map.values()) | links
        need = [u for u in to_check if u not in checker.known_status and u not in checker.known_ok]
        log(f"{len(imgs)} images ({len(set(img_map.values()))} unique files) and {len(links)} links; "
            f"{len(need)} need a fresh check, the rest were already loaded by the browser")
        t0 = time.time()
        targets = list(to_check)
        results = await asyncio.gather(*(checker.check(u) for u in targets))
        by_target = dict(zip(targets, results))
        checker_results = {u: by_target[img_map[u]] for u in imgs}
        checker_results.update({u: by_target[u] for u in links})
        log(f"Link/image checks took {round((time.time() - t0) / 60, 1)} min")

    issues = analyse(cfg, urls, crawls, checker_results, checker)

    # compare with the previous run
    state_path = Path(args.state)
    prev_keys, prev_issues = set(), []
    if state_path.exists():
        try:
            st = json.loads(state_path.read_text())
            prev_issues = st.get("issues", [])
            prev_keys = set(st.get("issue_keys", [])) or {i["key"] for i in prev_issues}
        except Exception:
            pass
    cur_keys = {i["key"] for i in issues}
    for i in issues:
        i["new"] = bool(prev_keys) and i["key"] not in prev_keys
    fixed = [i for i in prev_issues if i["key"] not in cur_keys]
    resolved = len(prev_keys - cur_keys) if prev_keys else 0

    pages_ok = {d: sum(1 for r in res.values() if r.get("data")) for d, res in crawls.items()}
    meta = {
        "site": cfg["site"],
        "run_at": run_at.strftime("%d %b %Y, %I:%M %p IST"),
        "duration_min": round((time.time() - started) / 60, 1),
        "products": len(urls),
        "pages_scanned": pages_ok,
        "devices": list(cfg["devices"]),
        "assets_checked": len(imgs),
        "links_checked": len(links),
        "not_verified": len(checker.rate_limited),
        "notes": notes,
        "category_rules": [tuple(x) for x in cfg["categories"]] if cfg.get("categories") else None,
        "first_run": not prev_keys and not state_path.exists(),
        "new": sum(1 for i in issues if i["new"]),
        "resolved": resolved,
        "run_url": (f"{os.environ['GITHUB_SERVER_URL']}/{os.environ['GITHUB_REPOSITORY']}/actions/runs/{os.environ['GITHUB_RUN_ID']}"
                    if os.environ.get("GITHUB_RUN_ID") else ""),
    }

    # New / Fixed counted the way the report shows them (one row per problem, not per image/device)
    meta["new"] = sum(1 for r in report.shown_rows(issues, meta.get("category_rules")) if r.get("new"))
    meta["resolved"] = len(report.shown_rows(fixed, meta.get("category_rules"))) if fixed else 0

    # outputs
    (out / "issues.json").write_text(json.dumps({"meta": meta, "issues": issues}, indent=1))
    with open(out / "issues.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["severity", "section", "device", "product", "issue", "detail", "url", "new"])
        w.writeheader()
        for i in issues:
            w.writerow({k: i[k] for k in w.fieldnames})
    xlsx_path = out / f"BeastLife-PDP-check-{run_at.strftime('%Y-%m-%d-%H%M')}.xlsx"
    report.write_xlsx(meta, issues, fixed, xlsx_path)
    html_path = out / "report.html"
    html_path.write_text(report.render(meta, issues), encoding="utf-8")
    summary = report.summary_text(meta, issues)
    (out / "summary.txt").write_text(summary)
    print("\n" + summary + "\n")

    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(json.dumps({"run_at": meta["run_at"], "issue_keys": sorted(cur_keys),
                                       "issues": [{k: i.get(k, "") for k in ("key", "severity", "section", "device", "product", "title", "issue", "detail", "url")} for i in issues]}, indent=0))

    if not args.no_notify:
        notify.send_all(meta, issues, summary, xlsx_path, html_path, fixed)
    log(f"Done in {meta['duration_min']} min — {len(issues)} issues. Report: {html_path}")


if __name__ == "__main__":
    asyncio.run(main())
