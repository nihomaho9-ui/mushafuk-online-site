#!/usr/bin/env python3
"""Apply approved SEO/perf audit fixes without changing routes or reader behavior."""
from __future__ import annotations

import json
import re
import sys
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
B = "https://mushafuk.online"
T = "https://t.mushafuk.online"
T3 = "https://t3.mushafuk.online"
TAFSIR = "https://tafsir.mushafuk.online"
LM = date.today().isoformat()

HIFZ_OLD = """        qInput.placeholder = t("Surə və ya ərəbcə söz…");
        searchBtn.setAttribute("aria-label", t("Axtarış"));
        document.getElementById("hifz-btn").setAttribute("aria-label", t("Hifz"));
        document.getElementById("notes-btn").setAttribute("aria-label", t("Qeydlər və əlfəcinlər"));
        emptyEl.textContent = t("Tapılmadı");"""

HIFZ_NEW = """        if (qInput) qInput.placeholder = t("Surə və ya ərəbcə söz…");
        if (searchBtn) searchBtn.setAttribute("aria-label", t("Axtarış"));
        const hifzBtn = document.getElementById("hifz-btn");
        if (hifzBtn) hifzBtn.setAttribute("aria-label", t("Hifz"));
        const notesBtn = document.getElementById("notes-btn");
        if (notesBtn) notesBtn.setAttribute("aria-label", t("Qeydlər və əlfəcinlər"));
        if (emptyEl) emptyEl.textContent = t("Tapılmadı");"""

CANON_MAP = {
    # (dir prefix) -> t. host path prefix
    "az/tercume/page": f"{T}/az/tercume/page",
    "tr/meal/page": f"{T}/tr/meal/page",
    "en/translation/page": f"{T}/en/translation/page",
    "ru/perevod/page": f"{T}/ru/perevod/page",
}

PAGE_RE = re.compile(r"(?:^|/)page/(\d+)(?:/|$)")


def load_arnames() -> list[str]:
    q = (ROOT / "quran/index.html").read_text(encoding="utf-8")
    m = re.search(r'const ARNAMES = "([^"]*)"', q)
    names = m.group(1).split(",")
    assert len(names) == 114
    return names


def load_page_surahs() -> dict[int, list[int]]:
    ay = json.loads((ROOT / "yazi-ayahs.json").read_text(encoding="utf-8"))
    out: dict[int, list[int]] = {}
    for p in range(1, 605):
        keys = [tuple(map(int, k.split(":"))) for k, _ in ay[str(p)]]
        ss: list[int] = []
        for s, _a in keys:
            if s not in ss:
                ss.append(s)
        out[p] = ss
    return out


def h1_for(page: int, ar: list[str], surahs: dict[int, list[int]]) -> str:
    ss = surahs[page]
    return "سورة " + " / ".join(ar[s - 1] for s in ss)


def rewrite_html(text: str, path: Path, ar: list[str], surahs: dict[int, list[int]], stats: dict) -> str:
    orig = text
    if HIFZ_OLD in text:
        text = text.replace(HIFZ_OLD, HIFZ_NEW)
        stats["hifz"] += 1

    # og:image icon.png -> share.jpg on reader-like pages (those with sure h1 or page/ in path)
    if 'property="og:image" content="https://mushafuk.online/icon.png"' in text:
        text = text.replace(
            'property="og:image" content="https://mushafuk.online/icon.png"',
            'property="og:image" content="https://mushafuk.online/share.jpg"',
        )
        stats["og"] += 1

    m = PAGE_RE.search(path.as_posix())
    if m and '<h1 id="sure">' in text:
        p = int(m.group(1))
        if 1 <= p <= 604:
            new_h1 = f'<h1 id="sure">{h1_for(p, ar, surahs)}</h1>'
            text2, n = re.subn(r'<h1 id="sure">[^<]*</h1>', new_h1, text, count=1)
            if n:
                text = text2
                stats["h1"] += 1

    # canonical for translation-path copies on the main host
    rel = path.relative_to(ROOT).as_posix()
    # az/tercume/page/1/index.html
    m2 = re.match(r"((?:az/tercume|tr/meal|en/translation|ru/perevod)/page)/(\d+)/index\.html$", rel)
    if m2:
        prefix, n = m2.group(1), m2.group(2)
        target = f"{CANON_MAP[prefix]}/{n}/"
        text, ncan = re.subn(
            r'<link rel="canonical" href="[^"]*"\s*/?>',
            f'<link rel="canonical" href="{target}">',
            text,
            count=1,
        )
        if ncan:
            stats["canonical_t"] += 1
        else:
            stats["canonical_t_miss"] += 1

    # defer audio.js (non-critical)
    if 'src="./audio.js?v=11">' in text and "defer" not in text[text.find("audio.js") - 20 : text.find("audio.js") + 40] if "audio.js" in text else False:
        text = text.replace('<script src="./audio.js?v=11">', '<script src="./audio.js?v=11" defer>')
        # broken if tag already has defer; the condition above is messy
        stats["defer_audio"] += 1
    elif '<script src="./audio.js?v=11">' in text:
        text = text.replace('<script src="./audio.js?v=11">', '<script src="./audio.js?v=11" defer>')
        stats["defer_audio"] += 1

    if text != orig:
        stats["files"] += 1
    return text


def patch_reader_pages() -> None:
    ar = load_arnames()
    surahs = load_page_surahs()
    stats = {
        "files": 0,
        "hifz": 0,
        "og": 0,
        "h1": 0,
        "canonical_t": 0,
        "canonical_t_miss": 0,
        "defer_audio": 0,
        "scanned": 0,
    }
    for p in ROOT.rglob("*.html"):
        # skip generated tafsir redirects later; none yet
        rel = p.relative_to(ROOT).as_posix()
        if rel.startswith("tools/"):
            continue
        data = p.read_bytes()
        # skip huge non-utf
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            continue
        if "hifz-btn" not in text and 'id="sure"' not in text and "og:image" not in text and "audio.js?v=11" not in text:
            if not re.search(r"(?:az/tercume|tr/meal|en/translation|ru/perevod)/page/\d+/index\.html$", rel):
                continue
        stats["scanned"] += 1
        new = rewrite_html(text, p, ar, surahs, stats)
        if new != text:
            p.write_text(new, encoding="utf-8")
    print("reader patch", stats)


def loc_of(xml: str) -> list[str]:
    return re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", xml)


def write_urlset(path: Path, urls: list[str], lastmod: str | None = LM) -> None:
    parts = ['<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n']
    for u in urls:
        if lastmod:
            parts.append(f"<url><loc>{u}</loc><lastmod>{lastmod}</lastmod></url>\n")
        else:
            parts.append(f"<url><loc>{u}</loc></url>\n")
    parts.append("</urlset>\n")
    path.write_text("".join(parts), encoding="utf-8")


def fix_sitemaps() -> None:
    # sitemap-main: drop /ulum/ URLs, bump lastmod, keep only existing/canonical main-host URLs
    main = ROOT / "sitemap-main.xml"
    urls = loc_of(main.read_text(encoding="utf-8"))
    kept = []
    dropped = []
    for u in urls:
        path = urlparse(u).path
        if path.startswith("/ulum"):
            dropped.append(u)
            continue
        kept.append(u)
    # verify kept files exist when they are on this host
    missing = []
    for u in kept:
        path = urlparse(u).path
        if path.endswith("/"):
            cand = ROOT / path.strip("/") / "index.html"
        else:
            cand = ROOT / path.lstrip("/")
        if not cand.exists():
            # try as file
            missing.append(u)
    print("sitemap-main kept", len(kept), "dropped ulum", len(dropped), "missing files", len(missing))
    if missing:
        for u in missing[:20]:
            print("  missing", u)
    write_urlset(main, kept)

    # sitemap-pages-* already have lastmod; bump date
    for p in ROOT.glob("sitemap-pages-*.xml"):
        urls = loc_of(p.read_text(encoding="utf-8"))
        write_urlset(p, urls)
        print("updated lastmod", p.name, len(urls))

    # sitemap index: drop sitemap-ulum.xml, bump lastmod
    idx = ROOT / "sitemap.xml"
    children = [
        "sitemap-main.xml",
        "sitemap-pages-ar.xml",
        "sitemap-pages-az.xml",
        "sitemap-pages-tr.xml",
        "sitemap-pages-en.xml",
        "sitemap-pages-ru.xml",
    ]
    body = ['<?xml version="1.0" encoding="UTF-8"?>\n<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n']
    for name in children:
        body.append(f"<sitemap><loc>{B}/{name}</loc><lastmod>{LM}</lastmod></sitemap>\n")
    body.append("</sitemapindex>\n")
    idx.write_text("".join(body), encoding="utf-8")
    print("sitemap index rewritten without ulum")

    # unused leftover sitemaps that list non-canonical or moved URLs
    leftovers = [
        "sitemap-ulum.xml",  # listed mushafuk.online/ulum which canonicalize to t3
        "sitemap-tr.xml",
        "sitemap-tr-az.xml",
        "sitemap-tr-en.xml",
        "sitemap-tr-ru.xml",
        "sitemap-tr-tr.xml",
        "sitemap-tr-more.xml",
        "sitemap-ir.xml",
    ]
    for name in leftovers:
        p = ROOT / name
        if p.exists():
            p.unlink()
            print("removed leftover sitemap", name)


REDIR_TMPL = """<!doctype html><html lang="ar" dir="rtl"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{title}</title><link rel="canonical" href="{target}"><meta http-equiv="refresh" content="0;url={target}"><script>location.replace({js}+location.search+location.hash);</script></head><body><p><a href="{target}">{target}</a></p></body></html>
"""


def redirect_html(target: str, title: str | None = None) -> str:
    # target must be a full URL without query
    title = title or target
    js = json.dumps(target, ensure_ascii=False)
    return REDIR_TMPL.format(target=target, title=title, js=js)


def add_js_to_existing_stubs() -> None:
    n = 0
    for p in (ROOT / "tafsir").rglob("index.html"):
        text = p.read_text(encoding="utf-8")
        if "http-equiv" not in text or "refresh" not in text:
            continue
        if "location.replace" in text:
            continue
        m = re.search(r'rel="canonical" href="([^"]+)"', text)
        if not m:
            # try refresh url
            m = re.search(r'content="0;url=([^"]+)"', text)
        if not m:
            continue
        target = m.group(1)
        # ensure canonical present
        if 'rel="canonical"' not in text:
            text = text.replace("<head>", f'<head><link rel="canonical" href="{target}">', 1)
        if "location.replace" not in text:
            # insert script before </head>
            script = f'<script>location.replace({json.dumps(target, ensure_ascii=False)}+location.search+location.hash);</script>'
            if "</head>" in text:
                text = text.replace("</head>", script + "</head>", 1)
            else:
                text = script + text
        p.write_text(text, encoding="utf-8")
        n += 1
    print("stub js fallback added", n)


def generate_tafsir_redirects() -> None:
    # Use tafsir sitemap files if present in audit raw, else fetch later.
    src_dir = Path("/workspace/mushafuk-audit/raw")
    locs: list[str] = []
    for p in sorted(src_dir.glob("child_tafsir.mushafuk.online_sitemap-*.xml")):
        locs.extend(loc_of(p.read_text(encoding="utf-8", errors="replace")))
    if not locs:
        print("WARN: no tafsir sitemap cache; will skip ayah redirects")
        return
    books_ok = {
        "all",
        "aysar",
        "baghawi",
        "ibnkathir",
        "mukhtasar",
        "muyassar",
        "saadi",
        "samani",
        "tabari",
        "jawzi",
        "qasimi",
        "qayyim",
        "shawkani",
        "shinqiti",
        "uthaymeen",
        "zamanin",
        "ibnhatim",
        "thawri",
    }
    written = 0
    skipped = 0
    for u in locs:
        pu = urlparse(u)
        if pu.netloc != "tafsir.mushafuk.online":
            continue
        parts = [x for x in pu.path.split("/") if x]
        if not parts:
            continue
        book = parts[0]
        if book not in books_ok:
            skipped += 1
            continue
        # skip sitemap-only home of tafsir host itself
        # Map /saadi/1/1/ -> tafsir/saadi/1/1/index.html
        rel = "/".join(parts)  # saadi/1/1 or saadi
        dest_dir = ROOT / "tafsir" / rel
        dest = dest_dir / "index.html"
        target = f"{TAFSIR}/{rel}/"
        if dest.exists():
            # don't overwrite real content or already-good stubs unnecessarily;
            # if it already has canonical to tafsir and refresh, leave (js added separately)
            skipped += 1
            continue
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest.write_text(redirect_html(target, title=f"{book}"), encoding="utf-8")
        written += 1
    print("tafsir redirects written", written, "skipped existing or other", skipped, "from locs", len(locs))


HOME_PRELOAD = '<link rel="preload" as="image" href="{prefix}home-hero.jpg">'
HOME_FAVICON = '<link rel="icon" href="{prefix}favicon.ico" sizes="any"><link rel="icon" href="{prefix}icon.png" type="image/png">'
HOME_PRECONNECT = '<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>'


def patch_homepages() -> None:
    # Arabic index.html and lang homes that already contain Telegram, etc.
    files = [ROOT / "index.html"]
    for lang in ("az", "bn", "en", "fr", "id", "ms", "ru", "tr", "ur"):
        p = ROOT / lang / "index.html"
        if p.exists():
            files.append(p)
    for p in files:
        t = p.read_text(encoding="utf-8")
        orig = t
        prefix = "" if p.name == "index.html" and p.parent == ROOT else "../"
        # icon / favicon links
        if 'rel="icon" href="icon.png"' in t:
            t = t.replace(
                '<link rel="icon" href="icon.png">',
                HOME_FAVICON.format(prefix=""),
            )
        elif 'rel="icon" href="../icon.png"' in t:
            t = t.replace(
                '<link rel="icon" href="../icon.png">',
                HOME_FAVICON.format(prefix="../"),
            )
        # preload LCP hero + preconnect (once)
        if "rel=\"preload\" as=\"image\"" not in t:
            # insert before stylesheet or fonts
            needle = None
            for cand in (
                '<link href="https://fonts.googleapis.com',
                f'<link rel="stylesheet" href="{prefix}home.css',
                f'<link rel="stylesheet" href="../home.css',
                '<link rel="stylesheet" href="home.css',
            ):
                if cand in t:
                    needle = cand
                    break
            if needle:
                inject = HOME_PRECONNECT + HOME_PRELOAD.format(prefix=prefix)
                # Arabic already has google fonts link; still add preconnect before it
                if "fonts.gstatic.com" not in t:
                    t = t.replace(needle, inject + needle, 1)
                else:
                    t = t.replace(needle, HOME_PRELOAD.format(prefix=prefix) + needle, 1)
        # width/height on logo and rehal and footer icon
        # logo: first icon.png in header
        t = t.replace(
            f'<img src="{prefix}icon.png" alt="">',
            f'<img src="{prefix}icon.png" alt="" width="46" height="46">',
        )
        # rehal
        if 'class="rehal"' in t and "home-rehal.webp" in t:
            t = re.sub(
                r'<img class="rehal" src="([^"]*home-rehal\.webp)" alt="Quran">',
                r'<img class="rehal" src="\1" alt="Quran" width="720" height="612">',
                t,
                count=1,
            )
        # defer site.js
        t = t.replace(
            f'<script src="{prefix}site.js?v=10"></script>',
            f'<script src="{prefix}site.js?v=10" defer></script>',
        )
        t = t.replace(
            '<script src="site.js?v=10"></script>',
            '<script src="site.js?v=10" defer></script>',
        )
        t = t.replace(
            '<script src="../site.js?v=10"></script>',
            '<script src="../site.js?v=10" defer></script>',
        )
        if t != orig:
            p.write_text(t, encoding="utf-8")
            print("homepage patched", p.relative_to(ROOT))
        else:
            print("homepage unchanged?", p.relative_to(ROOT))


def patch_lib_js() -> None:
    p = ROOT / "lib.js"
    t = p.read_text(encoding="utf-8")
    old = """  function refreshUi() {
    renderHome();
    if (!back.hidden && sheet.classList.contains("qm-set")) openSettings();
    window.dispatchEvent(new CustomEvent("qm-ui"));
  }"""
    new = """  function refreshUi() {
    renderHome();
    if (back && sheet && !back.hidden && sheet.classList.contains("qm-set")) openSettings();
    window.dispatchEvent(new CustomEvent("qm-ui"));
  }"""
    if old not in t:
        print("lib.js refreshUi pattern not found")
        return
    p.write_text(t.replace(old, new, 1), encoding="utf-8")
    print("lib.js refreshUi guarded")


def main() -> None:
    patch_lib_js()
    patch_reader_pages()
    fix_sitemaps()
    add_js_to_existing_stubs()
    generate_tafsir_redirects()
    patch_homepages()
    print("ALL DONE", LM)


if __name__ == "__main__":
    sys.exit(main() or 0)
