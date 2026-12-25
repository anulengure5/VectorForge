"""Local discovery API and long-lived native and encoder workers."""
import atexit
from functools import lru_cache
import json
import os
import shutil
import subprocess
import sys
from threading import Lock

from build import ROOT, DATA, binary


class Process:
    def __init__(self, args, error):
        self.args = args
        self.error = error
        self.child = None
        self.lock = Lock()
        atexit.register(self.close)

    def close(self):
        if self.child:
            self.child.stdin.close()
            self.child.wait()
            self.child.stdout.close()
            self.child = None

    def request(self, line):
        with self.lock:
            if not self.child or self.child.poll() is not None:
                self.close()
                self.child = subprocess.Popen(self.args, stdin=subprocess.PIPE,
                                              stdout=subprocess.PIPE, text=True, encoding="ascii")
            self.child.stdin.write(line + "\n")
            self.child.stdin.flush()
            reply = self.child.stdout.readline()
            if not reply:
                self.close()
                raise RuntimeError(self.error)
            return json.loads(reply)


def interpreter():
    if os.getenv("VECTORFORGE_PYTHON"):
        return [os.environ["VECTORFORGE_PYTHON"]]
    if os.name == "nt" and sys.version_info[:2] != (3, 10) and shutil.which("py"):
        return ["py", "-3.10"]
    return [sys.executable]


def title(s):
    return dict(id=s["id"],name=s["name"],year=s["premiered"][:4],language=s["language"])


class Discovery:
    def __init__(self):
        root = DATA/"tvmaze"
        if not (root/"CURRENT").exists():
            raise RuntimeError("Build the TVmaze catalogue using the README first.")
        folder = root/(root/"CURRENT").read_text()
        report = json.loads((folder/"manifest.json").read_bytes())["audit"]
        self.shows = json.loads((folder/"shows.json").read_bytes())
        self.ids = {s["id"]:i for i,s in enumerate(self.shows)}
        self.names = [s["name"].casefold() for s in self.shows]
        selected = report["selected"]
        self.options = dict(language=sorted(selected["languages"]),genre=sorted(selected["genres"]),
                            decade=sorted(selected["decades"],reverse=True))
        examples = [17861,169,44933,919,2993]
        demos = [title(self.shows[self.ids[i]]) for i in examples if i in self.ids]
        self.info = dict(count=len(self.shows), date=report["auditDate"],
                         full=report["full"]["count"], quality=report["quality"]["count"],
                         english=selected["languages"].get("English",0),
                         examples=demos or [title(self.shows[0])], **self.options)
        self.native = Process([binary("shows"),"serve",folder],
                              "Could not load the show index. Rebuild and restart VectorForge.")
        self.encoder = Process([*interpreter(),"-u",ROOT/"discover"/"encode.py","--serve"],
                               "Description encoder unavailable. Check Python and the local BGE cache.")

    def suggest(self, text):
        needle = text.strip().casefold()
        if not needle:
            return self.info["examples"]
        if len(needle)>160:
            raise ValueError("Please use a shorter title.")
        found = [i for i,name in enumerate(self.names) if needle in name]
        found.sort(key=lambda i:(self.names[i]!=needle,not self.names[i].startswith(needle),
                                 -self.shows[i]["weight"],len(self.names[i])))
        return [title(self.shows[i]) for i in found[:10]]

    @lru_cache(maxsize=32)
    def topic(self, text):
        vector = self.encoder.request(json.dumps(text))
        return " ".join(map(str,vector))

    def search(self, mode, q, budget=64, diversity=30, language="", genre="", decade=""):
        if budget not in (40,64,128,256) or not 0<=diversity<=100:
            raise ValueError("Check the search budget and diversity setting.")
        for field,value in dict(language=language,genre=genre,decade=decade).items():
            if value and value not in self.options[field]:
                raise ValueError("Unknown "+field)
        q = q.strip()
        if not q or len(q)>300:
            raise ValueError("Select a series or describe what you want to watch in up to 300 characters.")
        seeds = []
        if mode=="title":
            try:
                seeds = [self.ids[int(key)] for key in q.split(",")]
            except (KeyError,ValueError):
                raise ValueError("Choose a title from the suggestions.") from None
            if not 1<=len(seeds)<=3 or len(set(seeds))!=len(seeds):
                raise ValueError("Choose up to three different series.")
            query = " ".join(map(str,seeds))
        elif mode=="topic":
            query = self.topic(q)
        else:
            raise ValueError("Choose title or description search.")
        allowed = -1
        if language or genre or decade:
            rows = [i for i,s in enumerate(self.shows)
                    if (not language or language==s["language"])
                    and (not genre or genre in s["genres"])
                    and (not decade or s["premiered"][:3]==decade[:3])]
            allowed = len(rows)
            query += " "+" ".join(map(str,rows))
        result = self.native.request(f"{budget} {diversity} {len(seeds)} {allowed} {query}")
        result.update(filtered=allowed>=0, budget=budget, diversity=diversity,
                      query=" + ".join(self.shows[i]["name"] for i in seeds) if seeds else q,
                      labels={e[1]:self.shows[e[1]]["name"] for e in result["events"]})
        for hit in result["hits"]:
            hit["show"] = self.shows[hit["id"]]
        return result


_instance = None
_lock = Lock()


def discovery():
    global _instance
    with _lock:
        if _instance is None:
            _instance = Discovery()
        return _instance
