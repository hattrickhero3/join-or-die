"""Pulls RSS feeds listed in outlets.json, groups matching headlines, writes data.json."""
import json, re, sys, html, urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime

MAX_AGE_H, PER_FEED, MIN_SOURCES, MAX_STORIES, SIM = 48, 40, 2, 40, 0.4
STOP = set("the and for with from after over into new says say will has have had not but about than more its this that are was were been what who how why".split())

def toks(t):
    return {w for w in re.findall(r"[a-z0-9']+", t.lower()) if len(w) > 2 and w not in STOP}

def when(s):
    if not s: return None
    try: d = parsedate_to_datetime(s.strip())
    except Exception:
        try: d = datetime.fromisoformat(s.strip().replace("Z", "+00:00"))
        except Exception: return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)

IMG_RE = re.compile(r"<img[^>]+src=[\"']([^\"']+)", re.I)
def find_img(it):
    for e in it.iter():
        n = e.tag.split("}")[-1]
        if n in ("content", "thumbnail", "enclosure"):
            u, ty = e.get("url"), (e.get("type") or e.get("medium") or "")
            if not u or ty.startswith("video"): continue
            if n == "thumbnail" or ty.startswith("image") or re.search(r"\.(jpe?g|png|webp)(\?|$)", u, re.I):
                return u.replace("http://", "https://", 1)
        elif n in ("description", "encoded", "summary") and e.text:
            m = IMG_RE.search(html.unescape(e.text))
            if m and m.group(1).startswith(("http://", "https://")):
                return m.group(1).replace("http://", "https://", 1)
    return None

def parse(raw):
    out = []
    for it in ET.fromstring(raw).iter():
        if it.tag.split("}")[-1] not in ("item", "entry"): continue
        kid = {c.tag.split("}")[-1]: c for c in it}
        t = kid.get("title"); l = kid.get("link")
        d = next((kid[k] for k in ("pubDate", "published", "updated") if k in kid), None)
        if t is None or not (t.text or "").strip(): continue
        link = (l.get("href") or (l.text or "").strip()) if l is not None else ""
        out.append((html.unescape(t.text.strip()), link, when(d.text if d is not None else None), find_img(it)))
    return out[:PER_FEED]

def sim(a, b):
    i = a & b
    return len(i) >= 2 and len(i) / len(a | b) >= SIM

def main():
    outlets = json.load(open("outlets.json"))
    now = datetime.now(timezone.utc); cutoff = now - timedelta(hours=MAX_AGE_H)
    items, ok, bad = [], 0, []
    for name, o in outlets.items():
        try:
            req = urllib.request.Request(o["feed"], headers={"User-Agent": "Mozilla/5.0 (personal news reader)"})
            raw = urllib.request.urlopen(req, timeout=25).read()
            got = parse(raw); ok += 1
        except Exception as e:
            bad.append(name); print("FAILED", name, e, file=sys.stderr); continue
        for t, link, d, img in got:
            if o.get("strip_suffix"): t = re.sub(r"\s+[-\u2013|]\s+[^-\u2013|]+$", "", t)
            if d and d < cutoff: continue
            items.append((name, t, link, d or now, img))
    print(f"{ok} feeds ok, failed: {bad}")
    items.sort(key=lambda x: x[3], reverse=True)
    clusters = []
    for name, t, link, d, img in items:
        tk = toks(t)
        if not tk: continue
        for c in clusters:
            if any(sim(tk, m) for m in c["mt"]):
                if name not in c["by"]: c["by"][name] = (t, link, d, img); c["mt"].append(tk)
                break
        else:
            clusters.append({"by": {name: (t, link, d, img)}, "mt": [tk]})
    def lean(n): return abs(sum(outlets[n]["ratings"]) / len(outlets[n]["ratings"]))
    keep = [c for c in clusters if len(c["by"]) >= MIN_SOURCES]
    keep.sort(key=lambda c: (len(c["by"]), max(v[2] for v in c["by"].values())), reverse=True)
    stories = []
    for c in keep[:MAX_STORIES]:
        best = min(c["by"], key=lean)
        hrs = int((now - max(v[2] for v in c["by"].values())).total_seconds() // 3600)
        st = {"t": c["by"][best][0], "age": f"{hrs // 24}d" if hrs >= 24 else f"{max(hrs, 1)}h",
              "s": list(c["by"]), "u": {n: v[1] for n, v in c["by"].items() if v[1]}}
        pic = next((n for n in sorted(c["by"], key=lean) if c["by"][n][3]), None)
        if pic: st["img"], st["imgBy"] = c["by"][pic][3], pic
        stories.append(st)
    if not stories:
        sys.exit("No stories built; leaving data.json unchanged.")
    out = {"updated": now.strftime("Updated %b %-d, %H:%M UTC"),
           "outlets": {n: o["ratings"] for n, o in outlets.items()}, "stories": stories}
    json.dump(out, open("data.json", "w"), indent=1)
    print(len(stories), "stories written")

if __name__ == "__main__":
    main()
