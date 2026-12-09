"""Reproducible, standard-library substring-search benchmark."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import platform
import random
from statistics import median
from time import perf_counter_ns

COLUMNS = 4
SEED = 20261030
WORDS = (
    "apple", "archive", "backup", "catalog", "coffee", "engine",
    "green", "invoice", "laptop", "market", "orange", "portable",
    "receipt", "report", "search", "sensor", "system", "weekly",
)
QUERIES = (
    "apple", "report", "port", "invoice weekly", "sku-0017", "rare-marker",
    "backup", "zz-never-present", "in", "",
)


def make_rows(n, seed):
    rng = random.Random(seed)
    rows = []
    for i in range(n):
        cells = [" ".join(rng.choices(WORDS, k=5)) for _ in range(COLUMNS)]
        cells[0] += f" sku-{i:06}"
        if i % 997 == 0:
            cells[-1] += " rare-marker"
        rows.append(tuple(cells))
    return rows


def row_scan(rows, query):
    """Match literal substrings within a single cell, returning ordered row IDs."""
    return [i for i, row in enumerate(rows) if any(query in cell for cell in row)]


def project_columns(rows):
    return tuple(zip(*rows))


def projected_search(columns, query):
    found = {i for column in columns for i, cell in enumerate(column) if query in cell}
    return sorted(found)


def trigrams(text):
    return {text[i:i + 3] for i in range(len(text) - 2)}


def build_trigram_index(rows):
    postings = defaultdict(set)
    for i, row in enumerate(rows):
        for cell in row:
            for gram in trigrams(cell):
                postings[gram].add(i)
    return postings


def indexed_search(rows, postings, query):
    if len(query) < 3:
        return row_scan(rows, query)
    lists = [postings.get(gram, ()) for gram in trigrams(query)]
    lists.sort(key=len)
    candidates = set(lists[0])
    for hits in lists[1:]:
        candidates.intersection_update(hits)
        if not candidates:
            break
    # Row-level postings can match across columns or in the wrong order.
    return sorted(i for i in candidates if any(query in cell for cell in rows[i]))


def timed(call, *args):
    start = perf_counter_ns()
    result = call(*args)
    return (perf_counter_ns() - start) / 1e6, result


def benchmark(n, rounds, seed):
    rows = make_rows(n, seed)
    projection_build, columns = timed(project_columns, rows)
    trigram_build, postings = timed(build_trigram_index, rows)
    methods = {
        "row_scan": (0.0, lambda q: row_scan(rows, q)),
        "column_projection": (projection_build, lambda q: projected_search(columns, q)),
        "trigram_index": (trigram_build, lambda q: indexed_search(rows, postings, q)),
    }
    names = tuple(methods)
    hits = {}
    timings = {name: {q: [] for q in QUERIES} for name in names}
    for q in QUERIES:
        expected = methods[names[0]][1](q)
        hits[q] = len(expected)
        for name in names[1:]:
            if methods[name][1](q) != expected:
                raise RuntimeError(f"Result mismatch: {name}, query={q!r}")

    for round_id in range(rounds):
        for query_id in range(len(QUERIES)):
            q = QUERIES[(query_id + round_id) % len(QUERIES)]
            for offset in range(len(names)):
                name = names[(query_id + 2 * round_id + offset) % len(names)]
                elapsed, _ = timed(methods[name][1], q)
                timings[name][q].append(elapsed)

    report = {}
    for name in names:
        medians = {q: median(values) for q, values in timings[name].items()}
        build = methods[name][0]
        report[name] = {
            "build_ms": build,
            "per_query_median_ms": medians,
            "median_lookup_sum_ms": sum(medians.values()),
            "one_build_plus_queries_ms": build + sum(medians.values()),
        }
    return {
        "environment": {
            "python": platform.python_version(),
            "interpreter": platform.python_implementation(),
            "platform": platform.system(),
            "architecture": platform.machine(),
        },
        "rows": n,
        "columns": COLUMNS,
        "rounds_per_query": rounds,
        "seed": seed,
        "queries": list(QUERIES),
        "matched_rows": hits,
        "methods": report,
    }


def positive(value):
    parsed = int(value)
    if parsed < 1:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return parsed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rows", type=positive, default=10_000)
    parser.add_argument("--rounds", type=positive, default=15)
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument("--json", type=Path, help="optionally save the JSON report")
    args = parser.parse_args()
    report = benchmark(args.rows, args.rounds, args.seed)
    output = json.dumps(report, indent=2)
    if args.json:
        args.json.write_text(output + "\n", encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
