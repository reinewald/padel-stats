#!/usr/bin/env python3
"""Henter den aktuelle sæson fra Rankades API og bygger index.html.

Bruger kun Pythons standardbibliotek. Nøglerne læses fra miljøvariablerne
RANKADE_KEY og RANKADE_SECRET (GitHub Secrets) og gemmes aldrig i filer.

Brug:  python update.py            (henter fra API'et)
       python update.py --offline FIL.json   (test med gemte svar)
"""
import json, os, sys, html, urllib.request, urllib.parse
from zoneinfo import ZoneInfo
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
API = "https://api.rankade.com/public/api/1"


def call(path, token=None, params=None):
    url = API + "/" + path + ("?" + urllib.parse.urlencode(params) if params else "")
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    if token:
        req.add_header("Authorization", "Bearer " + token)
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def fetch_live():
    key, secret = os.environ.get("RANKADE_KEY"), os.environ.get("RANKADE_SECRET")
    if not key or not secret:
        sys.exit("RANKADE_KEY / RANKADE_SECRET mangler")
    token = call("auth", params={"key": key, "secret": secret})["success"]["token"]
    matches, page, total = [], 1, 1
    while page <= total:
        s = call(f"matches/main/{page}", token)["success"]
        total = s["totalPages"]
        matches += s["data"]
        page += 1
    ranks, page, total = [], 1, 1
    while page <= total:
        s = call(f"rankings/main/last/{page}", token)["success"]
        total = s["totalPages"]
        ranks += s["data"]
        page += 1
    return matches, ranks


def slim(matches, ranks):
    """Samme format som testfilen: kun de felter vi bruger."""
    M = [{"n": m["number"], "d": m["date"], "draw": m["draw"],
          "f": [{"w": f["winner"], "p": [(x["id"], x["displayName"]) for x in f["players"]]} for f in m["factions"]]}
          for m in matches]
    R = [{"id": e["player"]["id"], "dn": e["player"]["displayName"], "ree": e["ree"]} for e in ranks]
    return {"M": M, "R": R}


def build(base, data):
    PL = list(base["PL"])
    acc8 = dict(base["acc8"])
    si = base["season_index"]
    notes = []

    def person(pid, dn):
        if pid in acc8:
            return PL.index(acc8[pid])
        name = dn.lstrip("*").strip() or pid
        if name in PL:  # samme navn men ny konto: undgå to ens navne
            name = f"{name} ({base['SEAS'][si].replace('Efterår ','E').replace('Forår ','F')})"
        PL.append(name)
        acc8[pid] = name
        notes.append(f"Ny spiller: {name}")
        return len(PL) - 1

    cph = ZoneInfo("Europe/Copenhagen")
    raw = list(base["RAW"])
    for m in sorted(data["M"], key=lambda x: x["n"]):
        d = datetime.strptime(m["d"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=ZoneInfo("UTC")).astimezone(cph)
        teams = [[person(i, n) for i, n in f["p"]] for f in m["f"]]
        if m["draw"]:
            res = "D"
        else:
            if m["f"][0]["w"] != 1:
                teams.reverse()
            res = "W"
        raw.append(f"{si},{m['n']},{d:%y%m%d},{res},{'.'.join(map(str, teams[0]))}/{'.'.join(map(str, teams[1]))}")
    rat = {k: dict(v) for k, v in base["RAT"].items()}
    rat[str(si)] = {str(person(e["id"], e["dn"])): e["ree"] for e in data["R"]}
    # antal kampe pr. sammenlagt spiller til noten nederst
    games = {}
    for x in raw:
        t = x.split(",")[4].replace("/", ".").split(".")
        for p in t:
            games[int(p)] = games.get(int(p), 0) + 1
    merged = []
    for name, aliases, _ in base["merged"]:
        merged.append((name, aliases, games.get(PL.index(name), 0)))
    return PL, rat, raw, merged, notes


def render(base, PL, rat, raw, merged):
    tpl = open(os.path.join(HERE, "template.html"), encoding="utf-8").read()
    li = "".join(f"<li><b>{html.escape(n)}</b> ({g} kampe) &larr; {html.escape(', '.join(al))}</li>" for n, al, g in merged)
    return (tpl.replace("__MERGED__", li)
               .replace("__PL__", json.dumps(PL, ensure_ascii=False))
               .replace("__SEAS__", json.dumps(base["SEAS"], ensure_ascii=False))
               .replace("__RAT__", json.dumps(rat))
               .replace("__DATA__", ";".join(raw)))


def main():
    base = json.load(open(os.path.join(HERE, "base.json"), encoding="utf-8"))
    if len(sys.argv) > 2 and sys.argv[1] == "--offline":
        data = json.load(open(sys.argv[2], encoding="utf-8"))
    else:
        data = slim(*fetch_live())
        # gem rådata så en fejl kan undersøges
        json.dump(data, open(os.path.join(HERE, "last_fetch.json"), "w", encoding="utf-8"), ensure_ascii=False)
    n = len(data["M"])
    if n == 0:
        sys.exit("API'et gav 0 kampe: afbryder uden at ændre siden")
    PL, rat, raw, merged, notes = build(base, data)
    out = render(base, PL, rat, raw, merged)
    path = os.path.join(HERE, "index.html")
    old = open(path, encoding="utf-8").read() if os.path.exists(path) else ""
    if out == old:
        print(f"Ingen ændringer ({n} kampe i sæsonen)")
    else:
        open(path, "w", encoding="utf-8").write(out)
        print(f"index.html opdateret: {n} kampe i sæsonen, {len(PL)} spillere i alt")
    for x in notes:
        print(x)


if __name__ == "__main__":
    main()
