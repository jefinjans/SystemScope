# SystemScope

SystemScope is a read-only Windows performance monitor. Follow live CPU and memory charts, find resource-intensive processes, and review disk and network activity in a local SQLite history. The desktop and terminal views share the same collectors.

![Windows dashboard with live readings and the process table](docs/dashboard.png)

## Run the Windows x64 package

Extract the whole `SystemScope-windows-x64.zip` archive. Open the extracted `SystemScope` folder and double-click **SystemScope.exe**. Keep the adjacent `_internal` directory with both executables. Python and an administrator account are unnecessary for normal use.

To launch from PowerShell in that folder:

```powershell
.\SystemScope.exe --interval 2
.\SystemScope-CLI.exe --interval 1 --count 5
.\SystemScope-CLI.exe processes --search python --sort memory --limit 10 --count 2
```

Omit `--count` to monitor continuously in the terminal. Press Ctrl+C to exit. To verify the download, compare `(Get-FileHash .\SystemScope-windows-x64.zip -Algorithm SHA256).Hash` with the accompanying SHA-256 file.

## Read the dashboard

- **Resource cards and charts** show CPU, RAM and GPU utilization alongside disk and network rates. The curves keep the latest 120 samples. The GPU card shows the busiest engine across adapters and sums dedicated graphics memory in use. Windows GPU counters depend on driver support. Missing counters display as unavailable.
- **Processes** supports case-insensitive name search, exact PID lookup and sorting by CPU, working set, name or PID. **Freeze list** keeps process rows in place while monitoring and history continue. A busy logical CPU counts as 100% in a process row. Working sets may include shared pages. A new process needs two samples for a CPU rate.
- **Terminal system view** adds per-logical-processor utilization, free and total space on mounted volumes, disk writes, upload speed and network byte totals. Rates use the change in cumulative counters divided by elapsed time.
- **History and alerts** charts the last hour, day or week. Choose a metric and refresh to include newer readings. Metrics cover CPU, RAM, GPU, disk reads and writes, uploads, downloads and free space on the system volume. Existing databases gain a GPU column when opened. Earlier samples have no GPU reading. Chart timestamps use local time.

![History window with a chart from the packaged app](docs/history.png)

SQLite keeps up to seven days and 100,000 samples. Expired samples and their events are removed together. The default database is `SystemScope/history.sqlite3` under Qt's per-user generic data directory. Use `--database PATH` to choose a different file.

The default rules detect CPU at or above 90% for 30 seconds, RAM at or above 90%, and free space at or below 10%. **Apply alert thresholds** saves edits. A continuous condition produces one event. **Export HTML report** writes the sample count, mean and maximum for each metric and the selected range's alert events. Report timestamps use UTC.

## Architecture

```mermaid
flowchart LR
    OS[Windows counters] --> C[System and process collectors]
    C --> CLI[Terminal views]
    C --> W[Qt sampling worker]
    W --> D[Dashboard and process table]
    W --> A[Alert rules]
    A --> DB[(SQLite)]
    DB --> H[Historical charts and HTML reports]
```

The sampling worker keeps OS reads and SQLite commits off the GUI thread. History queries and exports run in a separate executor. On x64 Windows the process collector reads a single native snapshot, with a psutil fallback. See the [measured Windows performance comparison](docs/performance.md).

## Develop and test

From the source repository root on Windows with x64 Python 3.10:

```powershell
py -3.10 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-release.txt -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m app.desktop
```

Build, archive and smoke-test the package:

```powershell
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm SystemScope.spec
.\.venv\Scripts\python.exe tools/archive_release.py
.\.venv\Scripts\python.exe tools/smoke_release.py dist/SystemScope-windows-x64.zip
```

The smoke test runs both CLI views and the dashboard with a temporary database. It checks native windows, live CPU and memory samples, shutdown and SQLite integrity. GitHub Actions runs the source suite and package checks on Windows x64 and uploads the ZIP and checksum after successful checks. The workflow assumes this directory is the repository root.

## Compatibility and verification

The local release target is Windows x64, tested on Windows build 26300 with Python 3.10.16, PySide6 Essentials 6.8.3, PyQtGraph 0.13.7 and psutil 7.2.2. The release environment passed all 21 source tests. Resource availability depends on the OS, filesystem and permissions. Linux and other Windows builds await verification. The portable executables are unsigned.

## License

SystemScope source is available under the [MIT License](LICENSE). The runtime and library notices are described in [Third-party components](THIRD-PARTY.md).
