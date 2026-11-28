import os, json, urllib.request
import xml.etree.ElementTree as ET

FEED = "https://store.steampowered.com/feeds/news/app/2357570/"STATE = "last_seen.txt"
STATE = "last_seen.txt"
HOOK = os.environ["DISCORD_WEBHOOK_URL"]

def get(url, data=None, headers=None):
    h = {"User-Agent": "ow-bot"}
    h.update(headers or {})
    return urllib.request.urlopen(
        urllib.request.Request(url, data=data, headers=h)
    ).read()

root = ET.fromstring(get(FEED))
items = [
    {
        "title": i.findtext("title"),
        "link": i.findtext("link"),
        "id": i.findtext("guid") or i.findtext("link"),
    }
    for i in root.iter("item")
]

first_run = not os.path.exists(STATE)
seen = set() if first_run else set(open(STATE).read().split())
new = [] if first_run else [i for i in items if i["id"] not in seen]

for i in reversed(new):
    body = json.dumps({"content": f"**{i['title']}**\n{i['link']}"}).encode()
    get(HOOK, body, {"Content-Type": "application/json"})

open(STATE, "w").write("\n".join(i["id"] for i in items))