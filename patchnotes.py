import os, re, html, json, datetime, urllib.request, urllib.error

HOOK = os.environ["DISCORD_WEBHOOK_URL"]
STATE = "last_patch.txt"
BASE = "https://overwatch.blizzard.com/en-us/news/patch-notes/live/{y}/{m:02d}/"

TITLE = re.compile(
    r"^Overwatch 2 Retail Patch Notes.*[-–]\s*([A-Z][a-z]+ \d{1,2}, \d{4})$"
)
END = re.compile(
    r"^(General|Stadium|Bug Fixes|Map|Core Map|Workshop|Story|Game Mode|"
    r"Mode|Competitive|Arcade|Hero Progression|Top of post)",
    re.I,
)

def fetch(url, data=None, headers=None):
    h = {"User-Agent": "Mozilla/5.0 (ow-bot)"}
    h.update(headers or {})
    req = urllib.request.Request(url, data=data, headers=h)
    return urllib.request.urlopen(req, timeout=30).read()

def page_lines(url):
    try:
        raw = fetch(url).decode("utf-8", "ignore")
    except urllib.error.HTTPError:
        return []
    raw = re.sub(r"(?is)<(script|style).*?</\1>", "", raw)
    raw = re.sub(r"(?i)<br\s*/?>|</(p|div|li|h[1-6]|section|ul)>", "\n", raw)
    text = html.unescape(re.sub(r"<[^>]+>", "", raw))
    return [l.strip() for l in text.splitlines() if l.strip()]

def split_patches(lines):
    out, date, body = [], None, []
    for l in lines:
        m = TITLE.match(l)
        if m:
            if date:
                out.append((date, body))
            date, body = m.group(1), []
        elif date:
            body.append(l)
    if date:
        out.append((date, body))
    return out

def hero_section(body):
    start = next((i for i, l in enumerate(body) if l.lower().startswith("hero updates")), None)
    if start is None:
        return ""
    lines = []
    for l in body[start + 1:]:
        if END.match(l):
            break
        if not lines or lines[-1] != l:
            lines.append(l)
    out = []
    for l in lines:
        short = len(l) < 25 and not l.startswith(("•", "-")) and not l.endswith(".")
        out.append(f"**{l}**" if short else l)
    return "\n".join(out)

today = datetime.date.today()
prev = today.replace(day=1) - datetime.timedelta(days=1)

patches = {}
for d in (prev, today):
    url = BASE.format(y=d.year, m=d.month)
    for date, body in split_patches(page_lines(url)):
        if date not in patches or len(body) > len(patches[date][0]):
            patches[date] = (body, url)

print(f"Found {len(patches)} patches")

first_run = not os.path.exists(STATE)
seen = set() if first_run else set(open(STATE).read().split("|"))

def when(date):
    return datetime.datetime.strptime(date, "%B %d, %Y")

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

open(STATE, "w").write("|".join(sorted(set(patches) | seen)))