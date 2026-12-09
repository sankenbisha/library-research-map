"""Extract review candidates from lawfully obtained J-STAGE JATS XML files.
No network requests; output is private working data, not public rankings.
Usage: python collect_jstage_affiliation_candidates.py INPUT_DIR OUTPUT.json
"""
import argparse
import json
import re
from pathlib import Path
import xml.etree.ElementTree as ET

def txt(node):
    return " ".join("".join(node.itertext()).split()) if node is not None else ""

def extract(path):
    root = ET.parse(path).getroot()
    for node in root.iter():
        node.tag = node.tag.split("}")[-1]
    for article in ([root] if root.tag == "article" else root.findall(".//article")):
        meta = article.find(".//article-meta")
        if meta is None:
            continue
        doi = next((txt(x).lower() for x in meta.findall("article-id") if x.get("pub-id-type") == "doi"), "")
        if not doi:
            continue
        affiliations = {x.get("id"): txt(x) for x in meta.findall(".//aff") if x.get("id")}
        authors = []
        for author in meta.findall(".//contrib"):
            if author.get("contrib-type") != "author":
                continue
            refs = [rid for x in author.findall("xref") if x.get("ref-type") == "aff" for rid in x.get("rid", "").split()]
            evidence = [affiliations[r] for r in refs if r in affiliations] + [txt(x) for x in author.findall("aff")]
            matches = [a for a in evidence if re.search(r"大学.*図書館|university.*librar|librar.*university", a, re.I)]
            if matches:
                authors.append({"name": txt(author.find("name")) or txt(author.find("string-name")), "affiliation_evidence": matches})
        if authors:
            yield {"doi": doi, "title": txt(meta.find(".//article-title")), "authors": authors, "source": "https://doi.org/" + doi, "status": "needs_review", "citations": None}

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("input", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    if "docs" in args.output.resolve().parts:
        p.error("Do not write unreviewed candidates into public docs")
    records = {}
    errors = []
    for path in sorted(args.input.rglob("*.xml")):
        try:
            for record in extract(path):
                records.setdefault(record["doi"], record)
        except (ET.ParseError, OSError):
            errors.append(path.name)
    args.output.write_text(json.dumps({"records": list(records.values()), "parse_errors": errors}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{len(records)} candidates; {len(errors)} parse errors")

if __name__ == "__main__":
    main()
