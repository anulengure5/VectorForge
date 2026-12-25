"""Measure the full TVmaze index, then export distinct records with usable English text."""
from collections import Counter, defaultdict
from datetime import date
import gzip
import heapq
import hashlib
import html
import json
import re
from statistics import median
from download import ROOT, URL

RESULTS = ROOT.parents[1] / "results"
WORDS = re.compile(r"[a-z]+(?:'[a-z]+)?")
COMMON = set("""the and or who to in a an after with before from of on into all this that he she they his
her their its have has is are was were about for up as by but at can will be it how when what which
each two new one only follows series story lives must show through out world between""".split())


def clean(raw):
    text = html.unescape(re.sub(r"<[^>]+>", " ", raw.get("summary") or ""))
    summary = re.sub(r"\s+([.,!?;:])",r"\1"," ".join(text.split()))
    channel = raw.get("network") or raw.get("webChannel") or {}
    return dict(id=raw["id"], name=(raw.get("name") or "").strip(),
                url=raw["url"], language=raw.get("language"), genres=raw.get("genres") or [],
                type=raw.get("type"), premiered=raw.get("premiered"),
                country=(channel.get("country") or {}).get("name"),
                poster=(raw.get("image") or {}).get("medium"), summary=summary,
                rating=(raw.get("rating") or {}).get("average"), weight=raw.get("weight") or 0)


def reason(s):
    if not s["name"] or not s["url"].startswith("https://www.tvmaze.com/shows/"):
        return "missing_title_or_link"
    if len(s["summary"])<120:
        return "under_120_chars"
    if not s["genres"]:
        return "missing_genres"
    if not s["language"]:
        return "missing_language"
    if not (s["poster"] or "").startswith("https://static.tvmaze.com/"):
        return "missing_poster"
    words = WORDS.findall(s["summary"].lower())
    if len(set(words)) < 12 or len(set(words)&COMMON) < 3:
        return "sparse_or_uncertain_english"
    if not s["premiered"]:
        return "undated"
    if s["premiered"] > date.today().isoformat():
        return "future_premiere"
    return None


def describe(shows):
    def freq(values):
        return dict(Counter(v for v in values if v).most_common())
    return dict(count=len(shows),
        languages=freq(s["language"] for s in shows),
        genres=freq(g for s in shows for g in s["genres"]),
        types=freq(s["type"] for s in shows),
        decades=freq(s["premiered"][:3]+"0s" for s in shows if s["premiered"]),
        broadcasterCountries=freq(s["country"] for s in shows),
        unknownCountry=sum(not s["country"] for s in shows),
        premieresSince2024=sum((s["premiered"] or "")>="2024" for s in shows),
        medianCharacters=median(len(s["summary"]) for s in shows))


def allocation(groups, limit, power):
    """Distribute slots proportionally to size**power, capped by available items."""
    slots = Counter()
    heap = []
    for key, rows in groups.items():
        if len(groups)<=limit:
            slots[key] = 1
        if slots[key]<len(rows):
            heapq.heappush(heap, (-len(rows)**power/(slots[key]+1), key))
    for _ in range(limit-sum(slots.values())):
        _, key = heapq.heappop(heap)
        slots[key] += 1
        n = len(groups[key])
        if slots[key]<n:
            heapq.heappush(heap, (-n**power/(slots[key]+1), key))
    return slots


def sample(rows, size):
    languages = defaultdict(list)
    for s in rows:
        languages[s["language"]].append(s)
    chosen = []
    for language, count in allocation(languages, min(size,len(rows)), .76).items():
        strata = defaultdict(list)
        for s in languages[language]:
            strata[s["genres"][0], s["premiered"][:3]].append(s)
        for key, n in allocation(strata,count,.86).items():
            # Within each genre and decade prefer established titles. Break ties
            # independently of API order so older IDs get no automatic advantage.
            ranked = sorted(strata[key],key=lambda s:(-s["weight"],
                            hashlib.sha256(str(s["id"]).encode()).digest()))
            chosen.extend(ranked[:n])
    return sorted(chosen,key=lambda s:s["id"])


def audit():
    folder = ROOT / (ROOT/"source").read_text()
    meta = json.loads((folder/"manifest.json").read_bytes())
    assert meta["first404"] == len(meta["sha256"]) > 0
    ids = set()
    shows = []
    for page, checksum in enumerate(meta["sha256"]):
        raw = gzip.decompress((folder/f"{page}.json.gz").read_bytes())
        if hashlib.sha256(raw).hexdigest()!=checksum:
            raise ValueError(f"Page {page} checksum mismatch")
        for record in json.loads(raw):
            s = clean(record)
            if s["id"]//250!=page or s["id"] in ids:
                raise ValueError(f"Unexpected show ID on page {page}")
            ids.add(s["id"])
            shows.append(s)
    update_ids = set(json.loads((folder/"update-ids.json").read_bytes()))
    checked = {int(i):raw for i,raw in json.loads((folder/"checked.json").read_bytes()).items()}
    if set(checked) != update_ids ^ ids:
        raise ValueError("Run discover/reconcile.py for the current release")
    shows = [s for s in shows if s["id"] not in checked]
    shows.extend(clean(raw) for raw in checked.values() if raw)
    excluded = Counter()
    eligible = {}
    for s in shows:
        issue = reason(s)
        if issue:
            excluded[issue] += 1
            continue
        key = " ".join(WORDS.findall(s["summary"].lower()))
        if key in eligible:
            excluded["duplicate_synopsis"] += 1
            if eligible[key]["weight"]>=s["weight"]:
                continue
        eligible[key] = s
    rows = sorted(eligible.values(),key=lambda s:s["id"])
    assert len(rows)+sum(excluded.values())==len(shows)
    selected = sample(rows, 10000)
    audit = dict(source=URL, fetched=meta["fetched"], auditDate=date.today().isoformat(),
                 pages=len(meta["sha256"]), first404=meta["first404"],
                 full=describe(shows), excluded=excluded, quality=describe(rows),
                 pageIds=len(ids), updateFeedIds=len(update_ids), onlyInFeed=sorted(update_ids-ids),
                 verifiedMissing=sorted(i for i,row in checked.items() if not row),
                 onlyInIndex=sorted(ids-update_ids),
                 selected=describe(selected))
    print("Only in updates",len(update_ids-ids),"only in index",len(ids-update_ids))
    for name in ("full","quality","selected"):
        stats = audit[name]
        print(name,stats["count"],"shows",len(stats["languages"]),"languages",
              len(stats["genres"]),"genres",len(stats["broadcasterCountries"]),"network countries")
        print(list(stats["languages"].items())[:10],list(stats["genres"].items())[:8])
        print(stats["decades"],stats["premieresSince2024"],"since 2024")
    print(excluded)
    RESULTS.mkdir(exist_ok=True)
    (RESULTS/"tvmaze-audit.json").write_text(json.dumps(audit,indent=2)+"\n")
    (folder/"eligible.json").write_bytes(json.dumps(rows,ensure_ascii=False).encode())
    (folder/"shows.json").write_bytes(json.dumps(selected,ensure_ascii=False).encode())


if __name__ == "__main__":
    audit()
