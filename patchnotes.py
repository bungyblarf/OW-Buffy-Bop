import os, re, html, json, datetime, urllib.request
import xml.etree.ElementTree as ET

HOOK = os.environ["DISCORD_WEBHOOK_URL"]

# ---------- settings ----------
PATCH_STATE = "last_patch.txt"
BASE = "https://overwatch.blizzard.com/en-us/news/patch-notes/live/{y}/{m:02d}/"
YT_HANDLE = "playoverwatch"
YT_CHANNEL_ID = ""  # optional: paste the UC... channel ID here to skip the lookup
YT_STATE = "last_youtube.json"

HEAD = re.compile(r"^#(\d)#(.*)$")
TITLE = re.compile(r"Patch Notes.*[-–]\s*([A-Z][a-z]+ \d{1,2}, \d{4})\s*$")
DATE_LINE = re.compile(r"^[A-Z][a-z]+\.? \d{1,2}, \d{4}$")
ROLES = {"tank", "damage", "support"}
ATOM = {
    "a": "http://www.w3.org/2005/Atom",
    "yt": "http://www.youtube.com/xml/schemas/2015",
}

def fetch(url, data=None, headers=None):
    h = {"User-Agent": "Mozilla/5.0 (ow-bot)"}
    h.update(headers or {})
    req = urllib.request.Request(url, data=data, headers=h)
    return urllib.request.urlopen(req, timeout=30).read()

def send(payload):
    fetch(HOOK, json.dumps(payload).encode(), {"Content-Type": "application/json"})

# ---------- patch notes: hero changes ----------
def page_lines(url):
    try:
        raw = fetch(url).decode("utf-8", "ignore")
    except Exception as e:
        print("fetch failed:", url, e)
        return []
    raw = re.sub(r"(?is)<(script|style).*?</\1>", "", raw)

    def head(m):
        t = html.unescape(re.sub(r"<[^>]+>", "", m.group(2)))
        t = re.sub(r"\s+", " ", t).strip()
        return f"\n#{m.group(1)}#{t}\n" if t else "\n"

    raw = re.sub(r"(?is)<h([1-6])[^>]*>(.*?)</h\1>", head, raw)
    raw = re.sub(r"(?i)<br\s*/?>|</(p|div|li|section|ul)>", "\n", raw)
    text = html.unescape(re.sub(r"<[^>]+>", "", raw))
    lines = [re.sub(r"\s+", " ", l).strip() for l in text.splitlines()]
    print(url, "->", len(lines), "lines")
    return [l for l in lines if l]

def split_patches(lines):
    out, date, body = [], None, []
    for l in lines:
        m = HEAD.match(l)
        t = TITLE.search(m.group(2)) if m else None
        if t:
            if date:
                out.append((date, body))
            date, body = t.group(1), []
        elif date:
            body.append(l)
    if date:
        out.append((date, body))
    return out

def hero_section(body):
    mode, out, prev, seen = None, [], "", set()
    for l in body:
        m = HEAD.match(l)
        if m:
            lvl, name = int(m.group(1)), m.group(2).strip()
            low = name.lower()
            if lvl >= 5 and mode == "hero":
                out.append(f"**{name}**")
            elif low.startswith("stadium"):
                mode = "skip"
            elif low.startswith("hero updates") or "hero changes" in low:
                mode = "hero"
                out.append(f"__**{name}**__")
            elif low in ROLES:
                if mode != "skip":
                    mode = "hero"
                    out.append(f"__**{name}**__")
            else:
                mode = None
            prev = ""
            continue
        if mode != "hero" or l == "Top of post" or DATE_LINE.match(l):
            continue
        if (prev, l) in seen:
            continue
        seen.add((prev, l))
        prev = l
        out.append(l)
    return "\n".join(out)

def when(d):
    try:
        return datetime.datetime.strptime(d, "%B %d, %Y")
    except ValueError:
        return datetime.datetime.min

def run_patches():
    today = datetime.date.today()
    prev_month = today.replace(day=1) - datetime.timedelta(days=1)

    patches = {}
    for d in (prev_month, today):
        url = BASE.format(y=d.year, m=d.month)
        for date, body in split_patches(page_lines(url)):
            if date not in patches or len(body) > len(patches[date][0]):
                patches[date] = (body, url)

    print("Patches found:", sorted(patches, key=when))
    if not patches:
        raise RuntimeError("No patches found - not touching state file")

    first_run = (
        not os.path.exists(PATCH_STATE) or not open(PATCH_STATE).read().strip()
    )
    seen = set() if first_run else set(open(PATCH_STATE).read().split("|"))

    if not first_run:
        for date in sorted(patches, key=when):
            if date in seen:
                continue
            body, url = patches[date]
            heroes = hero_section(body)
            print(date, "hero text length:", len(heroes))
            if not heroes:
                continue
            if len(heroes) > 3800:
                heroes = heroes[:3800] + "\n… (see full notes)"
            send({"embeds": [{
                "title": f"Overwatch hero changes - {date}",
                "url": url,
                "description": heroes,
                "color": 0xF99E1A,
            }]})

    with open(PATCH_STATE, "w") as f:
        f.write("|".join(sorted(set(patches) | seen, key=when)))

# ---------- YouTube: new videos from @playoverwatch ----------
def resolve_channel_id():
    if YT_CHANNEL_ID:
        return YT_CHANNEL_ID
    page = fetch(
        f"https://www.youtube.com/@{YT_HANDLE}",
        headers={"Cookie": "CONSENT=YES+1; SOCS=CAI"},
    ).decode("utf-8", "ignore")
    for pat in (
        r'rel="canonical" href="https://www\.youtube\.com/channel/(UC[\w-]{22})"',
        r'"externalId":"(UC[\w-]{22})"',
        r'"channelId":"(UC[\w-]{22})"',
    ):
        m = re.search(pat, page)
        if m:
            return m.group(1)
    return None

def run_youtube():
    state = json.load(open(YT_STATE)) if os.path.exists(YT_STATE) else {}
    channel_id = state.get("channel_id") or resolve_channel_id()
    if not channel_id:
        raise RuntimeError("Could not find the YouTube channel ID")

    root = ET.fromstring(
        fetch(f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}")
    )
    videos = []
    for e in root.findall("a:entry", ATOM):
        link = e.find("a:link", ATOM)
        videos.append({
            "id": e.findtext("yt:videoId", namespaces=ATOM),
            "title": e.findtext("a:title", namespaces=ATOM),
            "url": link.get("href") if link is not None else "",
        })
    print("YouTube videos in feed:", len(videos))
    if not videos:
        return

    first_run = "seen" not in state
    seen = set(state.get("seen", []))
    if not first_run:
        new = [v for v in videos if v["id"] not in seen]
        for v in reversed(new[:5]):
            send({"content": f"🎬 **New Overwatch video:** {v['title']}\n{v['url']}"})

    with open(YT_STATE, "w") as f:
        json.dump({"channel_id": channel_id, "seen": [v["id"] for v in videos]}, f)

# ---------- run both ----------
ok = True
try:
    run_patches()
except Exception as e:
    print("Patch notes failed:", e)
    ok = False
try:
    run_youtube()
except Exception as e:
    print("YouTube failed:", e)
if not ok:
    raise SystemExit(1)