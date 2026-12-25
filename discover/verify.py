"""Independent scalar cosine and MMR checks on the published catalogue."""
from array import array
import hashlib
import json
import math
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from build import DATA
from discover.service import discovery


def cosine(x,y):
    return sum(a*b for a,b in zip(x,y))/(math.sqrt(sum(v*v for v in x))*math.sqrt(sum(v*v for v in y)))


def verify():
    root = DATA/"tvmaze"
    folder = root/(root/"CURRENT").read_text()
    meta = json.loads((folder/"manifest.json").read_bytes())
    data = (folder/"shows.f32").read_bytes()
    assert hashlib.sha256(data).hexdigest()==meta["encoding"]["vectors"]
    assert hashlib.sha256((folder/"shows.json").read_bytes()).hexdigest()==meta["encoding"]["sha256"]
    service = discovery()
    shows = service.shows
    raw = array("f",data)
    dim = meta["encoding"]["dimension"]
    rows = [raw[i:i+dim] for i in range(0,len(raw),dim)]
    assert len(rows)==len(shows)==len(service.ids)==meta["audit"]["selected"]["count"]
    assert all(len(v)==dim and abs(sum(x*x for x in v)-1)<1e-4 for v in rows)
    assert all(s["url"].startswith(f"https://www.tvmaze.com/shows/{s['id']}/") for s in shows)
    seed = service.info["examples"][0]
    seedrow = service.ids[seed["id"]]
    q = rows[seedrow]
    scores = {i:cosine(q,v) for i,v in enumerate(rows) if i!=seedrow}
    pool = sorted(scores,key=lambda i:-scores[i])[:32]
    def rerank(d):
        chosen=[]
        while len(chosen)<5:
            def objective(i):
                if not chosen:
                    return scores[i]
                return (1-d)*scores[i]-d*max(cosine(rows[i],rows[j]) for j in chosen)
            chosen.append(max((i for i in pool if i not in chosen),key=objective))
        return chosen
    for dial in (0,30,70,100):
        answer = service.search("title",str(seed["id"]),256,dial)
        ids = [hit["id"] for hit in answer["hits"]]
        assert len(set(ids))==5 and seedrow not in ids and answer["events"]
        assert answer["exact"]==rerank(dial/100)
        if answer["matches"]==32:
            assert ids==answer["exact"]
        assert all(abs(h["score"]-scores[h["id"]])<1e-5 for h in answer["hits"])
        assert abs(answer["spread"]-sum(1-cosine(rows[a],rows[b]) for k,a in enumerate(ids)
                                         for b in ids[:k])/10)<1e-5
        print(dial,"%",answer["matches"],"/32",round(answer["spread"],4),[h["rank"] for h in answer["hits"]])
    seeds=[str(s["id"]) for s in service.info["examples"][:3]]
    combo=service.search("title",",".join(seeds))
    assert not any(str(h["show"]["id"]) in seeds for h in combo["hits"])
    narrow=service.search("title",seeds[0],language="Japanese",genre="Anime",decade="2010s")
    assert narrow["filtered"] and narrow["hits"] and not narrow["events"]
    for h in narrow["hits"]:
        show=h["show"]
        assert show["language"]=="Japanese" and "Anime" in show["genres"] and show["premiered"].startswith("201")
    for wrong in ("-1",seeds[0]+","+seeds[0],"unknown"):
        try:
            service.search("title",wrong)
        except ValueError:
            continue
        raise AssertionError(wrong)
    print("PASS",len(shows),"rows, hashes, links, independent MMR, filters, blends, scores and validation")


if __name__=="__main__":
    verify()
