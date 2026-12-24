"""Refresh the bundled CC0 Wikidata identifier snapshot. No user data is sent."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import re
from urllib.parse import urlencode
from urllib.request import Request, urlopen

OUTPUT = Path(__file__).resolve().parents[1] / 'backend/app/providers/tmdb_mapping.tsv'
QUERY = """SELECT DISTINCT ?bgm ?movie ?tv WHERE {
  ?item wdt:P5732 ?bgm .
  { ?item wdt:P4947 ?movie } UNION { ?item wdt:P4983 ?tv }
}"""


def render(document):
    targets = defaultdict(set)
    for row in document['results']['bindings']:
        bgm = row['bgm']['value']
        if not re.fullmatch(r'[1-9][0-9]*', bgm):
            continue
        for kind in ('movie', 'tv'):
            if kind in row:
                targets[int(bgm)].add((kind, row[kind]['value']))
    lines = []
    for bgm, candidates in sorted(targets.items()):
        if len(candidates) == 1:
            kind, identity = next(iter(candidates))
            if re.fullmatch(r'[1-9][0-9]*', identity):
                lines.append(f'{bgm}\t{kind}/{identity}\n')
    if not lines:
        raise ValueError('Empty Wikidata mapping')
    return ''.join(lines)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, help='Use a previously downloaded query response')
    args = parser.parse_args()
    if args.input:
        data = json.loads(args.input.read_text())
    else:
        query = urlencode({'query': QUERY, 'format': 'json'})
        request = Request(f'https://query.wikidata.org/sparql?{query}', headers={
            'User-Agent': 'AniTrace mapping refresh (https://github.com/ogas1024/anitrace)'})
        with urlopen(request, timeout=90) as response:
            data = json.load(response)
    OUTPUT.write_text(render(data))
