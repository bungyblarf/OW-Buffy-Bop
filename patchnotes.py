import os, re, html, json, datetime, urllib.request

HOOK = os.environ["DISCORD_WEBHOOK_URL"]
STATE = "last_patch.txt"
BASE = "https://overwatch.blizzard.com/en-us/news/patch-notes/live/{y}/{m:02d}/"

HEAD = re.compile(r"^#(\d)#(.*)$")
TITLE = re.compile(r"Patch Notes.*[-–]\s*([A-Z][a-z]+ \d{1,2}, \d{4})\s*$")
DATE_LINE = re.compile(r"^[A-Z][a-z]+\.? \d{1,2}, \d{4}$")
ROLES = {"tank", "damage", "support"}

def fetch(url, data=None, headers=None):
    h = {"User-Agent": "Mozilla/5.0 (ow-bot)"}
    h.update(headers or {})
    req = urllib.request.Request(url, data=data, headers=h)
    return urllib.request.urlopen(req, timeout=30).read()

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
    raise SystemExit("No patches found - not touching state file")

first_run = not os.path.exists(STATE) or not open(STATE).read().strip()
seen = set() if first_run else set(open(STATE).read().split("|"))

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
        payload = {"embeds": [{
            "title": f"Overwatch hero changes - {date}",
            "url": url,
            "description": heroes,
            "color": 0xF99E1A,
        }]}
        fetch(HOOK, json.dumps(payload).encode(),
              {"Content-Type": "application/json"})

open(STATE, "w").write("|".join(sorted(set(patches) | seen, key=when)))