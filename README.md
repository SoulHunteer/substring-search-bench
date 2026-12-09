# Substring search: when does an index pay for itself?

This small Python benchmark compares three ways to find a literal substring in any single searchable column. It uses synthetic data only and needs no third-party packages.

| Strategy | Build | Lookup |
| --- | --- | --- |
| Row scan | None | Scan rows and stop at the first matching cell in each row |
| Column projection | Transpose the four searchable columns | Scan each column, deduplicate and sort row IDs |
| Trigram index | Build row-level postings for each distinct three-character gram | Intersect postings, verify the literal match within one cell, and sort row IDs |

The index falls back to the row scan for strings shorter than three characters. Verification matters: the same trigrams can occur in different cells or in the wrong order. The empty string follows Python's substring semantics and matches any row with a cell. Searches are case-sensitive and never span columns.

## Run

With Python 3.10+ from the repository root:

```bash
python benchmark.py --rows 10000 --rounds 15 --seed 20261030 --json report.json
python -m unittest discover -s tests -v
```

The benchmark uses ten distinct queries covering common and rare matches, an absent term, and short strings. Before timing, it checks that each method returns exactly the same ordered row IDs. The reported search total sums the per-query medians from 15 measured rounds. Setup includes the one-time build for each strategy; all three reuse the same in-memory source rows. The timed search returns matching row IDs, not copied source records. Data generation, the equivalence checks and JSON writing are outside the timed sections. Build times are single measurements, so repeat the entire command for more precise build comparisons. This is a local Python microbenchmark, not a database performance claim.

```python
def total_ms(build_ms, query_medians_ms):
    return build_ms + sum(query_medians_ms)
```

## Example result

The [raw example report](results/example.json) records the inputs, match counts and per-query timings. Times below are milliseconds from one run. The index can make the lookup cheaper, but if the structure is rebuilt for only ten searches, include build time when choosing a strategy. Test your own query mix and refresh frequency before extrapolating.

CPython 3.12.16 on Linux x86_64; 10,000 rows × 4 columns.

| Method | Build | Sum of query medians | Build + queries |
| --- | ---: | ---: | ---: |
| Row scan | 0.00 | 28.61 | 28.61 |
| Column projection | 1.94 | 19.30 | 21.24 |
| Trigram index | 350.01 | 17.65 | 367.66 |


## Which one should you choose?

| Strategy | Prefer it when |
| --- | --- |
| **Row scan** | You need one or two lookups per snapshot, there is no opportunity to precompute, or extra memory would be a problem. There is no build cost. |
| **Column projection** | You reuse a snapshot for several lookups, but rebuild it often or search for many short or common terms. The projection is cheap to build; you still scan the selected columns. |
| **Trigram index** | You can reuse the index across many lookups on a largely unchanged snapshot, and typical queries are at least three characters and selective. Budget for index memory, rebuilds or maintenance. Queries shorter than three characters fall back to a scan in this implementation. |

Estimate the cost per refresh cycle with `build_ms + lookups_per_refresh * mean_lookup_ms`, where the mean uses a representative query mix. If the faster method at lookup costs more to build, divide the extra build cost by the time saved per lookup to estimate where it breaks even.

Using the example's ten-query mix and assuming those latencies stay constant, the projection overtakes the row scan at about **3 lookups per snapshot**. The trigram index catches the projection at about **2,100 lookups per build**. These are extrapolations from one run, not measured crossover points. Changing the mix can move them substantially: `rare-marker` took 1.61 ms on the projection and 0.02 ms with the index, while the common term `apple` took 2.40 ms and 2.69 ms respectively. If the index is no faster at lookup for your mix, there is no latency break-even. Measure memory and update costs separately; this benchmark does not include them.
