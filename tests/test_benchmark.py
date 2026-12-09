import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest

from benchmark import (
    build_trigram_index, indexed_search, make_rows, project_columns,
    projected_search, row_scan,
)


class SearchTest(unittest.TestCase):
    def assert_methods_match(self, rows, queries):
        columns = project_columns(rows)
        postings = build_trigram_index(rows)
        for query in queries:
            with self.subTest(query=query):
                want = row_scan(rows, query)
                self.assertEqual(projected_search(columns, query), want)
                self.assertEqual(indexed_search(rows, postings, query), want)

    def test_literal_and_within_cell_only(self):
        rows = [("abc", "bcd"), ("abcd", ""), ("ABCD", ""), ("a.b", "é🧪")]
        self.assertEqual(row_scan(rows, "abcd"), [1])
        self.assertEqual(indexed_search(rows, build_trigram_index(rows), "abcd"), [1])
        self.assertEqual(row_scan(rows, "a.b"), [3])
        self.assert_methods_match(rows, ["", "a", "ab", "abcd", "a.b", ".", "ABCD",
                                         "é🧪", "🧪", "missing"])

    def test_overlap_can_produce_false_candidates(self):
        rows = [("aaaa",), ("aaa",), ("a aaa",)]
        self.assertEqual(indexed_search(rows, build_trigram_index(rows), "aaaa"), [0])
        self.assert_methods_match(rows, ["aaaa", "aaa", "aa", "a", ""])

    def test_empty_data(self):
        self.assert_methods_match([], ["", "a", "abc", "never"])

    def test_seed_and_randomized_equivalence(self):
        self.assertEqual(make_rows(10, 123), make_rows(10, 123))
        self.assertNotEqual(make_rows(10, 123), make_rows(10, 124))
        rng = random.Random(42)
        rows = [tuple("".join(rng.choices("ab cdé", k=rng.randrange(16)))
                      for _ in range(4)) for _ in range(100)]
        queries = {"".join(rng.choices("ab cdéz", k=n))
                   for n in range(9) for _ in range(15)}
        self.assert_methods_match(rows, sorted(queries))

    def test_cli_writes_consistent_report(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "report.json"
            result = subprocess.run(
                [sys.executable, "benchmark.py", "--rows", "100", "--rounds", "2",
                 "--json", str(output)],
                cwd=root, check=True, capture_output=True, text=True,
            )
            report = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(report, json.loads(result.stdout))
        self.assertEqual((report["rows"], report["columns"], report["rounds_per_query"]),
                         (100, 4, 2))
        self.assertEqual(len(report["queries"]), 10)
        self.assertEqual(set(report["methods"]), {"row_scan", "column_projection",
                                                  "trigram_index"})
        for metrics in report["methods"].values():
            self.assertAlmostEqual(metrics["one_build_plus_queries_ms"],
                                   metrics["build_ms"] + metrics["median_lookup_sum_ms"])
            self.assertEqual(set(metrics["per_query_median_ms"]), set(report["queries"]))
            self.assertTrue(all(v >= 0 for v in metrics["per_query_median_ms"].values()))
