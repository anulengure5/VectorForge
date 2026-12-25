"""Resolve differences between the update feed and cached show-index pages."""
from concurrent.futures import ThreadPoolExecutor
import gzip
import json
import time
import urllib.request
import urllib.error
from download import ROOT


def lookup(i):
    for attempt in range(4):
        try:
            request = urllib.request.Request(f"https://api.tvmaze.com/shows/{i}",
                headers={"User-Agent":"VectorForge/1.0 (student search demo)"})
            with urllib.request.urlopen(request,timeout=30) as response:
                show = json.load(response)
            if show["id"] != i:
                raise ValueError("Unmatched ID")
            return show
        except urllib.error.HTTPError as error:
            if error.code == 404:
                return None
        except OSError:
            pass
        time.sleep(10)
    raise RuntimeError(f"Could not verify TVmaze ID {i}")


def run():
    folder = ROOT / (ROOT/"source").read_text()
    pages = json.loads((folder/"manifest.json").read_bytes())["first404"]
    feed = set(json.loads((folder/"update-ids.json").read_bytes()))
    live = {s["id"] for i in range(pages)
            for s in json.loads(gzip.decompress((folder/f"{i}.json.gz").read_bytes()))}
    diff = sorted(feed ^ live)
    verified = {}
    with ThreadPoolExecutor(4) as pool:
        for i in diff:
            verified[i] = pool.submit(lookup,i)
            time.sleep(.6)
        result = {i:future.result() for i,future in verified.items()}
    print("Verified",len(result),"differences. Removed IDs",[i for i,s in result.items() if not s])
    (folder/"checked.json").write_text(json.dumps(result))


if __name__=="__main__":
    run()
