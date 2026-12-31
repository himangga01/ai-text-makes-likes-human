# -*- coding: utf-8 -*-
"""Check that every statute quote in terms.json still stands in the current text. Run it again after a law changes.

    git clone --depth 1 https://github.com/legalize-kr/legalize-kr.git
    git clone --depth 1 https://github.com/legalize-kr/admrule-kr.git
    python -X utf8 check_terms.py <legalize-kr folder> <admrule-kr folder>

Prints the quotes that are gone and exits 1 when there are any. Court decisions, forms and standards cited by URL are only counted.
"""
import json
import re
import sys
from functools import lru_cache
from pathlib import Path


def squeeze(text):
    return re.sub(r"[\s*#>]+", "", text)


def main():
    if len(sys.argv) != 3:
        print(__doc__)
        return 2
    roots = {"legalize-kr": Path(sys.argv[1]), "admrule-kr": Path(sys.argv[2])}

    @lru_cache(maxsize=None)
    def text(path):
        repo, _, name = path.partition(":")
        file = roots[repo] / name
        return squeeze(file.read_text(encoding="utf-8", errors="replace")) if file.is_file() else None

    data = json.loads(Path(__file__).with_name("terms.json").read_text(encoding="utf-8"))
    checked = by_url = 0
    gone = []
    for term in data["terms"]:
        for sense in term["senses"]:
            for source in sense["sources"]:
                if "path" not in source:
                    by_url += 1
                    continue
                checked += 1
                body = text(source["path"])
                if body is None or squeeze(source["quote"]) not in body:
                    gone.append((term["term"], source["law"], source.get("article", ""), "file missing" if body is None else "quote changed"))
    print(f"terms {len(data['terms'])}, statute quotes {checked}, gone {len(gone)}, cited by URL only {by_url}")
    for row in gone:
        print("  ", *row, sep=" | ")
    return 1 if gone else 0


if __name__ == "__main__":
    sys.exit(main())
