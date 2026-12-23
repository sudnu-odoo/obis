# Speed and memory baseline (Rust proof of concept)

Measured 2026-12-23 on the development laptop (12 cores, 30 GB RAM) with
`bench/rust-baseline`, which uses the Rust crates of `odoo-dev-specs` without
changing them. It writes its dataset to `bench/data`, so the Python app is
measured on the exact same files.

```
cd bench/rust-baseline && cargo run --release -- ../data
```

## Dataset

| Item | Size |
| --- | --- |
| Projects × sessions | 30 × 20 = 600 sessions, 120 chat entries each |
| Longest chat | 3,000 entries |
| Largest spec | 24 screens in 12 requirements, 9.8 MB drawing (300 KB per screenshot) |
| AI output stream | 10,000 lines of recorded Claude Code output |

## Results (median of 10–20 runs)

| What the user waits on | Rust | Python budget |
| --- | --- | --- |
| Listing projects and sessions (sidebar) | 7 ms | ≤ 100 ms |
| Opening the longest chat | 1 ms | ≤ 100 ms |
| Searching all 600 sessions | 75 ms | ≤ 300 ms |
| Opening the largest drawing | 5 ms | ≤ 150 ms |
| Saving the largest drawing (autosave) | 9 ms | ≤ 150 ms |
| Reading 10,000 lines of AI output | 13 ms | ≤ 300 ms |
| **Building the 24-screen spec (`spec_build` layout)** | **410–740 ms** | **≤ 2 s** |
| Peak memory of the whole benchmark | 66 MB | ≤ 250 MB |

## Python results (2026-12-23, same dataset)

Run with `bench/python_core.py`, `bench/python_assistants.py` and
`bench/python_spec_build.py`. Ranges cover a quiet machine and one busy
building the installer at the same time.

| What the user waits on | Rust | Python | Budget | Within |
| --- | --- | --- | --- | --- |
| Listing projects and sessions | 7 ms | 26–29 ms | ≤ 100 ms | yes |
| Opening the longest chat | 1 ms | 6–8 ms | ≤ 100 ms | yes |
| Searching all 600 sessions | 75 ms | 176–261 ms | ≤ 300 ms | yes, the closest to its limit |
| Opening the largest drawing | 5 ms | 23–32 ms | ≤ 150 ms | yes |
| Saving the largest drawing | 9 ms | 18–26 ms | ≤ 150 ms | yes |
| Reading 10,000 lines of AI output | 13 ms | 30–41 ms | ≤ 300 ms | yes |
| Building the 24-screen spec | 410–740 ms | 256–348 ms | ≤ 2 s | yes, faster than Rust |
| Peak memory of a benchmark | 66 MB | 64–78 MB | ≤ 250 MB | yes |

The spec layout is faster than Rust because the Python version reads the
drawing's elements directly, where the Rust version wrote them to JSON and parsed
them back. Its output is identical to the Rust output; tests compare the two.

## What this means

- Everything except the spec layout takes a few milliseconds in Rust.
  Python will be slower but stay well under what a person notices.
- **The spec layout is the one place to watch.** It already takes about
  0.4 s of pure computation in Rust for 24 screens (screenshot size barely
  matters: 0.41 s with tiny images, 0.65 s with real-sized ones). Ported line
  by line, Python could take several seconds. The Python port must use a
  better algorithm for the overlap checks, or Python's fast built-ins, and
  stay under 2 s on this dataset. This is a gate for Phase 5.
- **Window start time and app memory** couldn't be measured from the
  automated session, because there is no display there. Run
  `bench/measure_app.sh /usr/bin/odoo-dev-specs` from your desktop and add
  the numbers here. Budgets: window ≤ 2 s, backend ≤ 150 MB.
