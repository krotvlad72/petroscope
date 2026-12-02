"""Refresh the public weekly Baker Hughes snapshot from PetroPlanet."""
import json
import re
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.request import Request, urlopen

SOURCE = "https://petroplanet.com/rig-count"
OUTPUT = Path("data/weekly-rigs.json")
BASINS = ["Eagle Ford","Permian","Williston","Haynesville","Granite Wash","Marcellus","Cana Woodford","Utica","DJ-Niobrara","Barnett","Ardmore Woodford"]


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.text = []
        self.rows = []
        self.row = None
        self.cell = None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.row = []
        if tag in ("td", "th") and self.row is not None:
            self.cell = []

    def handle_data(self, data):
        self.text.append(data)
        if self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.cell is not None:
            self.row.append("".join(self.cell).strip())
            self.cell = None
        if tag == "tr" and self.row is not None:
            self.rows.append(self.row)
            self.row = None


def parse_delta(value):
    value = value.strip().lower().replace("−", "-")
    return 0 if value in ("unch", "unchanged", "flat") else int(value)


def snapshot(html):
    page = Page()
    page.feed(html)
    text = " ".join(" ".join(page.text).split())
    match = re.search(r"week ending ([A-Za-z]+ \d{1,2}, \d{4})", text, re.I)
    if not match:
        raise ValueError("Weekly release date missing")
    date = datetime.strptime(match[1], "%B %d, %Y").date().isoformat()
    basins = {}
    for row in page.rows:
        if len(row) >= 4 and row[0] in BASINS:
            rigs = int(row[1].replace(",", ""))
            if rigs < 0:
                raise ValueError("Invalid rig count")
            basins[row[0]] = {"rigs": rigs, "change": parse_delta(row[2]), "yoy": parse_delta(row[3])}
    if set(basins) != set(BASINS):
        raise ValueError("Incomplete basin table")
    return {"date": date, "source": SOURCE, "basins": basins}


def main():
    request = Request(SOURCE, headers={"User-Agent": "Petroscope data refresh"})
    with urlopen(request, timeout=25) as response:
        new = snapshot(response.read().decode("utf-8"))
    old = json.loads(OUTPUT.read_text()) if OUTPUT.exists() else {}
    if new["date"] < old.get("date", ""):
        raise ValueError("Upstream data moved backward")
    history = {entry["date"]: entry for entry in old.get("history", [])}
    if old and new["date"] > old["date"]:
        history[old["date"]] = {key: old[key] for key in ("date", "source", "basins")}
    new["history"] = [history[date] for date in sorted(history, reverse=True)[:11]]
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(new, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
