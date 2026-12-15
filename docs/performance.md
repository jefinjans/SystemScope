# Windows desktop profile

Run the comparison workload from the SystemScope directory:

```powershell
.\.venv\Scripts\python.exe -m tools.profile_dashboard
```

The benchmark opens a native dashboard, creates an empty temporary database, warms up for two samples, then measures eight more at a configured one-second interval. A separate Python process polls the dashboard PID every 50 ms for user and kernel CPU seconds and resident working-set bytes. CPU is expressed relative to one logical processor. A 20 ms Qt timer measures event-loop lateness. The interval is a pause between scans, so a slower scan extends the elapsed run time.

| Measured on Windows build 26300 | Before | After |
|---|---:|---:|
| CPU, average (% of one logical processor) | 54.73 | 5.43 |
| Working set, median (MiB) | 107.10 | 106.56 |
| Working set, highest observed (MiB) | 107.14 | 107.49 |
| Process scan, median (ms) | 1164.89 | 3.69 |
| SQLite record and commit, median (ms) | 8.96 | 3.13 |
| UI timer lateness, 95th percentile (ms) | 2.79 | 1.04 |
| UI timer lateness, maximum (ms) | 21.80 | 17.02 |
| Observed seconds for eight refreshes | 17.45 | 8.05 |
| Processes in final sample | 330 | 324 |

A separate baseline function profile attributed 1.476 of 1.547 seconds to 438 Windows process-info calls. The x64 Windows collector now reads PID, creation time, CPU counters, executable name and working-set size together in one OS snapshot. Unsupported platforms and failed snapshot reads use the existing psutil collector. SQLite reuses a writer connection owned by the sampling thread and still commits each sample with its events and retention deletes. Qt formats just the requested process-table cell.

**PASS** for all 21 tests, including comparison against a live child's psutil readings, portable fallback, desktop responsiveness, and SQLite history. Seven warnings came from the installed psutil's Windows disk-space lookup. This single pair of short runs measures the visible dashboard on a live host. Background load varied, and the results do not establish long-run memory growth or full-database performance.

