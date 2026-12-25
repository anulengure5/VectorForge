"""Compare reranking on identical candidate pools for 200 reproducible seed shows."""
import json
from pathlib import Path
from random import Random
from statistics import mean
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from build import RESULTS
from discover.service import discovery


def evaluate():
    service = discovery()
    seeds = Random(42).sample(service.shows,200)
    stats = []
    baseline = {}
    for dial in (0,30,70,100):
        distances, scores, languages, genres, overlap, changes = [],[],[],[],[],[]
        for seed in seeds:
            d = service.search("title",str(seed["id"]),64,dial)
            hits = d["hits"]
            ids = [h["show"]["id"] for h in hits]
            assert len(set(ids))==5 and seed["id"] not in ids
            if dial==0:
                baseline[seed["id"]] = ids
                assert [h["rank"] for h in hits]==[1,2,3,4,5]
            assert ids[0]==baseline[seed["id"]][0]
            changes.append(5-len(set(ids)&set(baseline[seed["id"]])))
            distances.append(d["spread"])
            scores.append(mean(h["score"] for h in hits))
            languages.append(len({h["show"]["language"] for h in hits}))
            genres.append(len({g for h in hits for g in h["show"]["genres"]}))
            overlap.append(d["matches"]/32)
        stats.append(dict(diversity=dial,meanPairDistance=round(mean(distances),5),
                          meanSeedCosine=round(mean(scores),5),meanLanguages=mean(languages),
                          meanGenres=mean(genres),meanReplacements=mean(changes),
                          candidateRecall32=round(mean(overlap),5)))
    result = dict(audit=service.info["date"],size=len(service.shows),seed=42,queries=len(seeds),
                  efSearch=64,k=5,pool=32,metrics=stats)
    print(json.dumps(result,indent=2))
    (RESULTS/"tvmaze-mmr.json").write_text(json.dumps(result,indent=2)+"\n")


if __name__=="__main__":
    evaluate()
