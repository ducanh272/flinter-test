# Ad Performance Aggregator

A command-line tool that reads a large ad performance CSV (about 1GB, 26.8 million rows), totals the figures for each `campaign_id`, and writes two CSV files:

- `top10_ctr.csv`: the 10 campaigns with the highest CTR;
- `top10_cpa.csv`: the 10 campaigns with the lowest CPA.

It is written in Python using only the standard library. By default it reads the file in parallel across all CPU cores.

**On the 1GB file:**
- **About 5.5s** with the default settings on an 8-core laptop (about 32.5s with a single process).
- **About 23MB peak memory per process.**
- The results match an independent check exactly.

---

## How it works

### Approach

- **Stream, don't load.** The file is read line by line. Only a running total per campaign is kept in memory, and there are just 50 campaigns, so memory stays small however big the file is.
- **Split the work across CPU cores.** The file is cut into pieces and each piece is processed by a separate worker process at the same time. Their partial totals are then added together.
- **Keep numbers exact.** Spend is stored as whole micro-dollars (integers), and CTR/CPA are compared as exact fractions. Values are rounded only when written to the output.
- **Skip bad rows, don't crash.** Invalid rows are skipped and counted by reason, and the counts are shown in the run summary.

### Flow

```
ad_data.csv
    │
    ▼
1. Read header ─────────► column positions + where the data starts
    │
    ▼
2. Split into chunks ───► byte ranges, each starting at the beginning of a line
    │
    ├──► worker 1: parse rows, sum per campaign ──┐
    ├──► worker 2: parse rows, sum per campaign ──┤
    └──► worker N: parse rows, sum per campaign ──┤
                                                  ▼
3. Merge ───────────────► add the partial totals together
    │
    ▼
4. Rank ────────────────► top 10 by CTR, top 10 by CPA
    │
    ▼
5. Write ───────────────► top10_ctr.csv, top10_cpa.csv (+ summary on stderr)
```

1. **Read header.** Find each required column by name, so column order doesn't matter. Remember the byte position where the data starts.
2. **Split and aggregate.** Divide the data into chunks: by default, 4 per worker. Each chunk ends exactly at a line break, so no row is cut in half or counted twice. Each worker reads its chunk, checks each row and adds it to its own per-campaign totals.
3. **Merge.** The main process adds the workers' totals together.
4. **Rank.**
   - CTR = clicks ÷ impressions. Campaigns with zero impressions are left out.
   - CPA = spend ÷ conversions. Campaigns with zero conversions are left out.
   - Ties go to the lower `campaign_id`.
5. **Write.** Round the values (2 decimal places for money, 4 for CTR, half-up). Write each file to a temporary file first, then rename it, so a failed run never leaves a half-written result.

---

## Setup

Requires Python 3.10 or newer. No packages are needed to run it.

```bash
git clone <repo-url> && cd flinter-test
unzip ad_data.csv.zip            # gives ad_data.csv (about 1GB)
```

pytest is needed only for the tests:

```bash
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]'
```

## How to run

```bash
python aggregator.py --input ad_data.csv --output results/
```

| Option | Default | Meaning |
|---|---|---|
| `--input` | required | Input CSV file. |
| `--output` | required | Folder for `top10_ctr.csv` and `top10_cpa.csv`. It is created if missing. |
| `--top` | `10` | Number of campaigns in each list. The file names stay `top10_*.csv`. |
| `--workers` | CPU count | Number of worker processes. `1` uses a single process with full CSV quoting support. |

The results go to the CSV files. A run summary is printed to stderr:

```
rows: 26843544 valid, 0 skipped
campaigns: 50
mode: parallel (8 workers)
elapsed: 5.76s
peak RSS: main 22.7MB, largest worker 22.6MB
outputs: results/top10_ctr.csv, results/top10_cpa.csv
```

If any rows are skipped, the summary also shows how many were skipped for each reason and up to 5 sample rows.

**Exit codes**
- `0`: success.
- `1`: input or output error, such as a missing file, a bad header, an unwritable output folder, or a worker crash. A one-line message is printed with no traceback.
- `2`: invalid arguments.
- `130`: interrupted with Ctrl-C.

### Docker

The image contains only the app; nothing is installed, because it uses the standard library only. You provide the data by mounting a folder when you run the container.

```bash
docker build -t ad-aggregator .

docker run --rm -v "$PWD:/data" ad-aggregator \
  --input /data/ad_data.csv --output /data/results/
```

- The container behaves like the command itself: arguments after the image name go straight to `aggregator.py`. With no arguments it prints the help.
- On Linux, add `--user "$(id -u):$(id -g)"` so the output files are owned by you rather than root.

## Output

Both files have this header:

```
campaign_id,total_impressions,total_clicks,total_spend,total_conversions,CTR,CPA
```

- `total_spend` and `CPA` are rounded to 2 decimal places, and `CTR` to 4. Rounding is half-up.
- `CPA` is empty for a campaign with zero conversions.
- The results for `ad_data.csv` are committed in [`results/`](results/).

## Libraries used

- **Runtime:** Python standard library only.
  - `csv`, `argparse`;
  - `concurrent.futures` (process pool);
  - `fractions` (exact metrics), `heapq` (top-k);
  - `dataclasses`, `collections`, `resource`.
- **Tests:** `pytest`.

## Performance

Measured with [`benchmarks/run.sh`](benchmarks/run.sh), 3 runs per mode. The full output is in [`benchmarks/2026-12-02-darwin-arm64.log`](benchmarks/2026-12-02-darwin-arm64.log).

The test machine has 8 cores (6 performance and 2 efficiency), using Python 3.11.5. The input was `ad_data.csv` (1,043,304,870 bytes, 26,843,544 rows).

| Mode | Time (3 runs) | Peak memory |
|---|---|---|
| Default: parallel, 8 workers | **5.33s / 5.67s / 5.78s** | about 23MB per process, about 200MB in total (main process plus 8 workers) |
| `--workers 1`: single process | 32.31s / 32.40s / 33.13s | about 22MB |

- **Memory doesn't grow with file size.** The file is streamed, so each process holds only the totals for each campaign (50 entries) plus a read buffer.
- **Measuring memory:** `/usr/bin/time` reports the peak of a single process. The run summary reports the main process and the largest worker separately.
- **Running the benchmark:** `benchmarks/run.sh ad_data.csv`. Set `RUNS=N` to change the number of runs. It works on macOS and Linux.
