"""Verify the TVmaze inputs and native reload before publishing a complete generation."""
from array import array
import hashlib
from math import sqrt
import json
import shutil
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from build import DATA, RESULTS, binary, staging


def publish():
    root = DATA / "tvmaze"
    folder = root / (root/"source").read_text()
    report = json.loads((RESULTS/"tvmaze-audit.json").read_bytes())
    meta = json.loads((folder/"encoding.json").read_bytes())
    dest = root / ("index-"+uuid4().hex)
    dest.mkdir()
    try:
        for name, field in [("shows.json","sha256"),("shows.f32","vectors")]:
            shutil.copyfile(folder/name,dest/name)
            if hashlib.sha256((dest/name).read_bytes()).hexdigest()!=meta[field]:
                raise ValueError("Stale TVmaze inputs. Repeat the encoding step.")
        shows = json.loads((dest/"shows.json").read_bytes())
        if len({s["id"] for s in shows}) != len(shows) or report["selected"]["count"]!=len(shows):
            raise ValueError("Invalid show list")
        if report["fetched"]!=json.loads((folder/"manifest.json").read_bytes())["fetched"]:
            raise ValueError("Re-run the audit for this release")
        # Concatenating two independently normalized blocks with square-root
        # weights makes their cosines contribute 88% and 12% respectively.
        vocab = sorted(report["selected"]["genres"])
        text = array("f",(dest/"shows.f32").read_bytes())
        assert len(text)==len(shows)*384
        vectors = array("f")
        for i,show in enumerate(shows):
            tags = set(show["genres"])
            vectors.extend(x*sqrt(.88) for x in text[i*384:(i+1)*384])
            vectors.extend(sqrt(.12/len(tags)) if tag in tags else 0 for tag in vocab)
        (dest/"shows.f32").write_bytes(vectors.tobytes())
        dimension = 384+len(vocab)
        meta.update(textVectors=meta["vectors"],vectors=hashlib.sha256(vectors).hexdigest(),
                    textDimension=384,dimension=dimension,genres=vocab,genreWeight=.12)
        count = subprocess.check_output([binary("shows"),"build",dest,str(dimension)],text=True)
        if int(count)!=len(shows):
            raise ValueError("Snapshot does not match catalogue")
        (dest/"manifest.json").write_text(json.dumps(dict(audit=report,encoding=meta),indent=2))
        with staging(root/"CURRENT") as pointer:
            pointer.write_text(dest.name)
    except Exception:
        shutil.rmtree(dest)
        raise
    print("Verified and indexed",len(shows),"TVmaze shows")


if __name__=="__main__":
    publish()
