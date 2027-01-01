# Disk Monitor for ZimaOS

Disk Monitor is a self-hosted storage and SMART monitoring dashboard for ZimaOS/Linux.

> **Development status:** community project / pre-release. The project is still under active development and hardware behavior can differ between SATA/SAS, NVMe and USB bridge controllers.

## Beta 25 — Energy writes and media process surges

- The energy sampler keeps the 60-second interval, five-minute buckets and existing watt-hour formula. All available drives share one SQLite transaction per round. After a failed transaction the previous integration baseline remains in place. The existing three-minute maximum integration gap still applies.
- ZimaOS service discovery shares a ten-minute cache. Failed status requests can trigger rediscovery after 30 seconds. Drive status and timer values retain their own refresh schedules.
- System stability and the private report list up to 30 recent media surges. The first minute with 32 media workers per owner, 32 FFmpeg processes system-wide or a rise of 16 workers per owner starts an episode. Recovery is the first observed minute below those triggers with fewer than 16 blocked tasks and both I/O metrics below 20%. Missing coverage or a reboot can leave recovery unknown.
- The episode lists peak worker counts, concurrent drive and service I/O, busy drives and pressure. Simultaneous activity alone does not establish a cause. Minute and ten-second samples use the same media name classification. Sampling times still differ. No new disk probes, process termination or resource limits.

## Beta 24 — Monitor write and API breakdown

The stability panel and private report show the installed version, measured totals, valid elapsed time, hourly rates and projections for 24 hours at the same rate. Detailed tables only use intervals recorded since beta 24. Older samples remain in the original summaries. API attempts are split into drive status, timer reads, service discovery and timer updates. No URLs, paths or device IDs are added.

Linux write_bytes is sampled around SMART, activity and storage caches, SMART history, energy history and standby logging. The process total includes the subcategories. Writes crossing an interval boundary may be attributed to the next interval. Journals and transaction overhead are included. These are kernel counters, not physical media writes. Other process writes can remain unattributed.

Unchanged SMART and storage snapshots can skip replacement. Timestamps, forced checkpoints, SMART setup, standby behavior and polling intervals are preserved.

## Beta 23 — Lower polling and write overhead

- Drive status cache now lasts 15 seconds (45 under pressure), timer 120 seconds (300 under pressure). Manual verification and updates retain their bypass. Regular activity checkpoints use compact JSON every 15 seconds. Forced saves are unchanged. After abrupt power loss the last checkpoint can be older.
- Stability view and private export include API coverage, main process writes and a breakdown of regular and burst SQLite writes. Linux write_bytes measures accounting, not physical disk traffic. Database figures cover the worker thread during transactions including journals and cleanup and overlap with process totals. Values appear on the next sample. Missing counters or older samples do not count as zero. Each row gives its own interval count. CPU is per core.
- No changes to SMART setup, retention or sampling intervals.

## Beta 22 — System stability and ZimaOS polling

- Dashboard reads share a serialized cache. Drive status uses a five-second interval and the shared timer uses 60 seconds. After overload detection these increase to 20 and 180 seconds for two minutes. Manual verification and timer updates use fresh reads. The ZimaOS HTTP user agent follows the installed version.
- System stability shows media process peaks, blocked tasks, per-service and container process counts, CPU and summed RSS, selected systemd resource limits, monitor process CPU and RSS, and ZimaOS API calls. Shared memory may appear in multiple RSS values. Services without explicit limits may inherit restrictions.
- The latest ten gaps over 150 seconds or detected restarts include up to 30 minutes of available preceding samples. A changed host boot marker is required for reboot classification. Older data supports gap and media history only where recorded. Local boot markers, process IDs and raw names are excluded from the private stability report.
- Flagged minute samples trigger lightweight /proc snapshots at ten-second intervals until the next regular sample. The latest 180 extra snapshots and 60 flagged minutes in the selected range are shown separately. Extra samples are stored in the existing monitor cache. No new drive probes, SMART setup changes or automatic process termination.
- Diagnostic triggers are 32 media workers, growth by 16 per service, 16 blocked processes, 90% RAM use, 10% full memory pressure, 95% CPU or 50% I/O wait or full pressure. These are heuristics. Overload email is opt-in with configured SMTP and a 15-minute cooldown. A freeze or power loss can interrupt recording or notification.

## Beta 21 — Network drives

- System analysis now has a Network drives tile in all five languages. It discovers SMB/CIFS and NFS mounts from host PID 1 mountinfo and groups repeated mount paths. NFS is inventory only.
- Where Linux exposes CIFS Stats, per-share read/write bytes and failed read/write operations are calculated from consecutive counters. First samples, gaps and counter resets require a new baseline. Missing values appear as dashes.
- SMB read/write operations, average response times, slow responses and session/share reconnects are aggregate measurements. Maximum response times are kernel counter maxima at the latest sample, not period maxima. The threshold is in seconds.
- Container mounts indicate access. Sampled open descriptors and concurrent Plex activity during I/O peaks are clues only. They cannot establish which process transferred the bytes. Process and share totals must not be added together.
- The private report replaces server and share paths with Share aliases. Local history contains share identifiers and container mappings. No probes of remote files, additional Docker permissions or changes to SMART and standby settings. Measurements begin after the update.

## Beta 20 — Daily I/O and Plex activity

- System analysis compares local days (06–24) and nights (00–06) by warning samples and eligible samples. Pressure thresholds remain unchanged. Partial days reflect only observed intervals.
- Concurrent file transfers, media tools, Plex scanning, transcoding, possible streaming and analysis are distinguished from unexplained pressure. Nighttime Plex analysis suggests possible maintenance. These overlapping hints cannot confirm a scheduled task, playback or causation.
- All available pressure episodes are reconstructed from the selected sample history independently of the 200 recent non-pressure intervals. The report includes all pressure episodes. Older individual warning samples beyond the latest 250 load on demand from the existing monitor database. Missing or expired samples cannot be recovered.
- Shared reports use relative day numbers and fixed system process categories. Unknown names remain pseudonymous. No new media probes, SMART or standby changes.

## Beta 19 — Possible FFmpeg stalls

System analysis warns when FFmpeg or Plex Transcoder consumes at least 80% of one CPU core for 30 consecutive minutes without observed changes to read and storage counters or descriptor positions. Status output alone does not reset detection. A usable nonzero offset is required. Gaps, missing evidence, progress and process changes reset tracking. This heuristic may miss pipe-only jobs or flag compute-heavy workloads. Check the job before acting. No processes are stopped and media files are never opened by the detector.

Current warnings show the service or container and PID. FFmpeg history retains up to 50 affected processes for the selected period. The shared report omits PIDs and file paths. Optional stall email is off by default. Enable it under email notifications with SMTP configured. Alerts are deduplicated during continuous detection. No changes to initial SMART setup or drive polling.

## Beta 18 — Process and storage diagnostics

- Current FFmpeg, Plex Scanner and Plex Transcoder processes show service, PID, CPU (100% per core), resident memory and runtime. CPU needs two consecutive samples of the same process. Process peaks appear in new I/O episodes. Plex output flags can suggest analysis or segmented output. They cannot confirm playback. No command lines are retained.
- Expanded bounded process and mergerfs samples prioritize media and waiting processes. Missing process counters are flagged. Short-lived tasks can still be missed. Process I/O totals cover sampled top processes across all drives.
- Standby diagnostics correlate regular bursts with process observations within two seconds. This live window covers up to 128 bursts after gaps of at least 15 seconds and resets on restart. Correlation does not prove a wake-up.
- ZimaOS Photos writes are grouped per drive with largest sample, warning overlap and common interval between write samples. Do not sum RAID and member disks.
- The pseudonymized report includes these diagnostics without raw PIDs. Optional app labels use a fixed list including JDownloader, Scrypted and Update Monitor. Review before sharing. Existing initial SMART setup and disk polling are unchanged.

## Beta 17 — Standby consistency and report options

Statistics cover all retained records in the selected period. Details show the latest 100, with up to 20 in the shared report. Since beta 16, recorded standby observations can be reassessed against the preceding I/O gap. Repeats within 60 seconds on the same drive take precedence over gaps below 60 seconds. Both are uncertain and excluded from the transition count. The threshold is a diagnostic heuristic. No physical spin-up is inferred. Older entries stay separate. Cadence uses recent samples.

Media clues correlate observed Plex scanner activity, known Plex and Immich containers and ZimaOS media services with reads or open mergerfs handles during peaks. This does not establish a scheduled scan or its cause. Report options reset each time. Recognized Plex and Immich container labels and local HH:mm timestamps are opt-in. Existing system service and scanner categories remain visible. Review before sharing. No new drive probes or changes to the first-install SMART check.

## Beta 16 — Standby observations and recurring access

One reported standby period can trigger one standby entry. Another needs a new active observation first. The summary distinguishes observed active-to-standby changes, initial standby reports, estimates, I/O gaps and legacy rows in the latest 100 entries. These are not physical spin-up counts. The most frequent sources are hints.

The pattern column looks for three similar consecutive gaps between I/O bursts at least 15 seconds apart, using up to 128 recent bursts per device in memory or the displayed history. Live samples reset on restart or sampling gaps. A possible mergerfs client had logical activity and an open mergerfs descriptor, which cannot identify the exact backing drive. No additional disk probes or media reads. Initial SMART setup is unchanged. The pseudonymized report includes per-drive counts and pattern intervals.

## Beta 15 — Smaller diagnostic tiles

The seven tiles fit on one row with at least 888 CSS pixels of available space. Icons stay at 20 pixels. Narrower screens wrap the tiles automatically.

## Beta 14 — Compact diagnostics

Only the seven diagnostics from Standby protection through I/O peaks open as tiles. System services, FFmpeg, disk activity, sensors, hardware and the RAM power profile appear inline again, directly below the tiles.

## Beta 13 — System analysis layout

The overview keeps the metrics, charts, energy summary and system services visible. Open individual tiles below System services for standby protection, interfaces, TCP, Docker networks, I/O diagnostics, hardware and RAM power settings. Close a detail with Escape or × to return to the same position. Automatic refresh pauses while a detail is open. No monitoring or disk access changes.

## Beta 12 — First access after standby or inactivity

System Analysis → Standby protection shows the most recent 100 first-access events in the selected period, filterable by drive. The monitor reuses block counters and previously observed standby states. If no standby indication is available, a rotational disk with five minutes of observed inactivity gets an idle label only. Device sequence numbers are required. No extra SMART or media reads are scheduled. This cannot detect a spin-up without a block transfer.

Possible sources include contemporaneous service or Docker I/O on that device, a process with a matching open descriptor and changing I/O counters, or both. Service deltas use a pre-event cgroup snapshot. Multiple sources can overlap. A nearby Disk Monitor command is identified separately. Short-lived processes, buffering, mergerFS, hardware bridges and missing counters can prevent attribution. These signals do not prove which command woke the physical drive.

The local audit stores device and process identifiers and available container names, without target paths. Old entries are pruned on new events after 90 days. The report includes up to 20 recent observations using its existing pseudonyms.

## Standby protection and wake audit

**Initial setup still intentionally wakes drives.** Starting with a fresh empty cache triggers a complete SMART check and initial capacity scan. Keep the existing cache mounted during upgrades. Manual SMART checks and confirmed benchmarks may also wake drives.

After setup, protected drives (including USB) require fresh block activity from the same disk sequence for capacity updates and automatic SMART. Missing evidence leaves cached values in place. A single guarded ATA/SAT check replaces automatic probing across multiple modes. Incompatible USB bridges may require manual checks. Open descriptors alone no longer qualify. Process tracking uses procfs mount IDs, link text and sysfs device numbers without following descriptor targets.

System Analysis shows the last 100 logged operations in the selected period, with separate totals for explicit dd wake commands and all audit entries. The local cache retains audit data for up to 90 days of activity. Diagnostic downloads include counts only. Attempts do not establish that a drive physically spun up. Other applications and host activity are outside this audit.

## Diagnostic overview and night analysis

Reports start with an assessment, time coverage by metric and a night summary for midnight to 06:00 in the browser time zone. Multiple nights are aggregated. Percentages describe observed intervals within the selected period, not attribution accuracy. Daylight saving changes count toward actual elapsed time. No calendar dates or zone names are included in the exported text.

Possible copy intervals require concurrent ZimaOS Files reads on a different drive or SMB reception, plus writes of comparable volume (at least 16 MiB per side, ratio 0.25 to 4). This can include background jobs. Transfers may be missed. Do not infer human activity from this signal alone.

After downloading, open the aliases button next to Report. Match the random eight-character ID with the filename. The last five alias tables stay only in the current page memory and can be cleared there. Reloading or closing the tab removes them. Do not share screenshots of these tables.

## Private diagnostic download

Choose a period in System Analysis and use the download button beside Refresh. The browser requests that full period from the local monitor, ignoring device and hour filters, and constructs a Markdown report locally. It never submits a report to an AI service. A suggested analysis prompt, measured coverage, resource statistics, leading I/O intervals, media process and network summaries are included. Rankings cover available records only.

The export uses fixed diagnostic terms and numeric measurements. Relative minutes replace dates and clock times. Devices, interfaces, peers and custom services receive report-local aliases. IP addresses, user labels, container IDs, raw paths and hardware identifiers are excluded. Recognizable standard software names and workload patterns may still be sensitive. Review the report before sharing. Run node tests/test_private_report.js to test the exporter.

## I/O diagnosis and media activity

System Analysis groups adjacent minute samples into episodes for I/O pressure or wait at 20% or above, observed Plex scanner processes, mergerFS transfers and ZimaOS Files, Movies and Photos. Service episodes use a 1 MiB per device per interval threshold or a detected media tool for the three ZimaOS services. Duration is sampled coverage. The most recent 200 completed episodes and active episodes are retained in each response. Full-period service totals and peak process counts are separate.

An episode shows the leading I/O transfers, processes sampled in D state, TCP uploads, and possible drive bottlenecks. A candidate is the service with the most measured bytes on a drive at least 90% busy, ranked by the number of such intervals. This is evidence of overlap only. Plex scanner presence cannot establish the precise job or whether playback took place.

During mergerFS activity the sampler checks host proc metadata for open file descriptors matching mergerFS mount IDs. It checks up to 32 candidate processes and 1536 descriptors per minute, with at most 192 per process. No filenames or command lines are retained. An open handle indicates a possible client. Short jobs, cached reads and inaccessible processes can be missed. Exact per-client attribution of backend bytes is unavailable. Older records cannot supply missing handle data.

## Passive network analysis

System Analysis samples network counters every minute. Interface link speed, most recent rates, maximum interval rates, totals and hourly I/O pressure are shown separately from TCP and container statistics. No external speed test or network scan runs. Existing host networking and proc/sys mounts are required.

Choose an hour and a peer IP to name a device. Names follow the IP address, so reserve stable addresses for devices like Apple TVs. The local cache stores sampled peer IPs, port hints and traffic metadata for up to 90 days. Labels remain until cleared. Treat exported databases as private. No packet contents are recorded.

TCP lists established host connections seen at sample times. Only sockets present in consecutive samples with usable counters contribute byte differences. Short sessions, UDP, forwarded traffic and connections inside separate Docker networks can be missed. First and last times are observations. Direction and service are port heuristics. The LAN category uses directly connected subnets, VPN uses recognizable interface names, and a public peer does not prove inbound internet access. Proxies and address translation can conceal clients. The display caps peer groups at 256 per sample and 4096 per query. I/O overlap does not prove causation.

Container network counters are separate estimates for individually identifiable network namespaces, excluding host networking and detected shared namespaces. Do not sum them with interface totals. Interface data covers the selected period. The hour selector narrows TCP and Docker rows only.

## Docker names in System Analysis

Both [ZimaOS](docker-compose.zimaos.yml) and [Compose](docker-compose.yml) templates include the Docker socket. Existing ZimaOS users can edit the installed app under Volumes → Mount → + and add a single bind mount from /var/run/docker.sock to /var/run/docker.sock. Keep existing settings and cache. Save to recreate the container. A new image alone cannot change mounts. Socket access grants host control even when mounted read-only.

Existing installations without the Docker socket automatically use host process mount metadata for AppData hints. Only an unambiguous AppData directory name is displayed. A small set of recognizable process names can also provide hints. These are not verified container names. Multiple containers can share a directory. Generic scripts like run.sh are excluded. The lookup does not read files inside AppData. Confirmed Docker names take priority.

To import all current names at once without mounting the socket, run this optional command on the host. Repeat after recreating containers to refresh their IDs.

```sh
docker ps -a --no-trunc --format '{{.ID}} {{.Names}}' | docker exec -i disk-monitor sh -c 'cat > /app/cache/docker-names.tmp && test -s /app/cache/docker-names.tmp && mv /app/cache/docker-names.tmp /app/cache/docker-names.txt'
```

The beta Compose template includes the ZimaOS x-casaos settings and mounts /var/run/docker.sock at the same path inside Disk Monitor. Existing installations must add this mapping once in the app settings and recreate the container. Keep the existing cache mapping. An image update alone cannot add mounts.

**Security warning.** The socket can grant control over the host even when mounted read-only. Only use this option with trusted images. Remove the socket mapping to disable live lookup. Disk Monitor requests the container list including stopped containers and uses IDs and names for attribution. It also supports an optional /app/cache/docker-names.txt file with one ID and name per line.

Names are refreshed during sampling and when viewing history. Removed containers may remain unnamed if their names were never recorded. Process names are shown separately in peak details.

## Current development versions

- Backend: `0.22.45-beta.1`
- Frontend: `0.32.108-beta.25`

The SMART check dialog updates its labels, progress and results immediately when the interface language changes.

The energy history displays estimated consumption and electricity costs in two compact, full-width rows below the unchanged period controls. Labels and values remain aligned across supported languages and currencies. The energy history shows estimated electricity costs for the selected period after a price per kWh and currency have been saved in Settings. The tariff is shared across browsers and persisted in `/app/cache/energy_tariff.json`. The current tariff applies retrospectively to the displayed energy; no historical tariff tracking or currency conversion is performed.

## System analysis (beta.1)

The pulse icon next to Settings opens a separate system analysis dashboard. It records host CPU, memory, swap, pressure, FFmpeg counts, disk I/O, available hardware power/temperature sensors and systemd service cgroup CPU/RAM every minute. History is local in `/app/cache/system_analysis.sqlite3`, retained for up to 90 days. No SMART commands or disk wakeup probes are used by the new collector. Existing disk monitoring remains unchanged. Statistics cover new samples only; no import of external cron logs.

CPU package energy is derived from available RAPL counters and should be validated against other sensors. CPU core, SoC and GPU domains may overlap; never add them as total system power. RAM power is explicitly estimated using a manually adjustable constant profile, not occupied memory. Two detected CT16G4SFRA32A.8FF1 modules default to a provisional 2.4 W estimate; other modules require a manual profile. Hardware discovery and service data depend on host permissions and exposed sysfs/cgroup interfaces. Missing sensors are shown as unavailable. The dashboard reuses the saved electricity tariff and supports German and English (English fallback).

## Docker image

The current image is published automatically to GitHub Container Registry:

```text
ghcr.io/isanto1306/disk-monitor:beta
```

## Features

- Physical disk discovery for HDD, SSD, NVMe and supported USB storage
- Capacity with used/free overview, mount points and current disk activity
- Power-state / standby monitoring
- Beta live power estimate on drive cards: manufacturer-profile estimates for supported SATA HDD/SSD models and controller-reported NVMe power-state limits; values are explicitly estimates/limits, not electrical measurements
- Online power-profile catalog: Disk Monitor checks a centrally maintained GitHub catalog at startup and every 24 hours, stores a local cache, and continues offline with cached/bundled profiles
- USB detail view shows negotiated link speed and the USB descriptor Maximum Power value; Maximum Power is explicitly not treated as a live electrical measurement
- SATA detail view shows negotiated link speed, device capability from cached SMART identification, kernel speed limit and ATA port; NVMe detail view shows negotiated and controller-supported PCIe speed and lane width. Link diagnostics are read-only, cached for 30 seconds, and not throughput measurements. A lower negotiated rate may reflect normal host limitations. The kernel SATA speed limit is displayed only when a numeric value is available.
- Persistent standby/active-since timestamps after an observed power-state transition
- SMART health, temperature and detailed SMART attributes
- SMART history with date, time and value hover details for available metrics
- Manual SMART refresh and full SMART check
- One-time first-install full SMART check across all detected drives
- Automatic SMART refresh: Off, 1×, 2× or 3× daily
- Normal automatic SMART checks avoid waking sleeping HDDs
- Configurable SMTP email alerts for SMART, drive disappearance, RAID and temperature events with an independent notification language
- Scheduled email status reports: weekly, monthly, every 3, 6 or 9 months, or yearly
- Temperature warning thresholds from 30 °C to 80 °C in 5 °C steps, displayed in Celsius or Fahrenheit to match the dashboard setting
- Email alert monitoring follows the existing no-wake policy and does not wake sleeping HDDs just to send notifications
- RAID detection, RAID member overview and SMART integration
- RAID standby controls with safety checks
- ZimaOS standby-timer integration where available
- Current process/path attribution where the host exposes enough information
- German, English, French, Portuguese (Portugal) and Spanish UI
- Desktop, tablet and mobile responsive work in progress

## Screenshots

### Dashboard

![Disk Monitor dashboard](https://raw.githubusercontent.com/isanto1306/zima-appstore/main/Apps/DiskMonitor/screenshot-1-dashboard.webp)

### Drive details

![Disk Monitor drive details](https://raw.githubusercontent.com/isanto1306/zima-appstore/main/Apps/DiskMonitor/screenshot-2-drive-details.webp)

### USB standby drive details

![Disk Monitor USB standby drive details](https://raw.githubusercontent.com/isanto1306/zima-appstore/main/Apps/DiskMonitor/screenshot-3-usb-standby.webp)

### SMART Check

![Disk Monitor SMART Check](https://raw.githubusercontent.com/isanto1306/zima-appstore/main/Apps/DiskMonitor/screenshot-4-smart-check.webp)

### Advanced SMART data

![Disk Monitor advanced SMART data](https://raw.githubusercontent.com/isanto1306/zima-appstore/main/Apps/DiskMonitor/screenshot-5-smart-details.webp)

### SMART history

![Disk Monitor SMART history](https://raw.githubusercontent.com/isanto1306/zima-appstore/main/Apps/DiskMonitor/screenshot-6-smart-history.webp)

## SMART automation

For `3× daily`, the day is split into these windows:

- `00:00–08:00`
- `08:00–16:00`
- `16:00–24:00`

After the initial installation check has been completed, the normal automatic SMART refresh follows the no-wake rule: a mechanical HDD is not woken just to run a scheduled SMART refresh. When a drive is confirmed awake in an open time window, Disk Monitor waits about 45 seconds and refreshes SMART if the drive is still awake.

Manual SMART actions are separate and may intentionally wake a sleeping disk.

## Security

Disk Monitor needs deep hardware access. The current Docker design uses:

- `network_mode: host`
- `privileged: true`
- read-only host `/sys` and `/proc` mounts
- writable `/dev` access for SMART and explicit standby commands

Treat a compromise of this container as a potential host compromise.

**Do not expose port `8999` directly to the public Internet.** Use Disk Monitor on a trusted LAN or behind a properly configured HTTPS reverse proxy and firewall.

The application has no default public login. It requires private credentials and a session secret through `.env`.

Never commit or share:

- `.env`
- runtime cache files
- SMART history/cache containing drive identities or serial numbers
- host logs containing private paths or machine-specific information
- SMTP credentials stored in the persistent cache when email notifications are configured

## Installation

```bash
git clone https://github.com/isanto1306/Disk-Monitor.git disk-monitor
cd disk-monitor
cp .env.example .env
```

Edit `.env` and set your own values. Generate a session secret, for example:

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(48))"
```

Then pull and start the published image:

```bash
docker compose pull
docker compose up -d
```

Open:

```text
http://<ZIMAOS-HOST>:8999
```

## First start / important setup

### Initial SMART check on a fresh installation

On the first start of a **genuinely fresh installation with an empty persistent Disk Monitor cache**, Disk Monitor performs one full SMART check across all detected physical drives.

This first check is intentionally different from normal monitoring:

- Sleeping mechanical HDDs may be woken so the initial SMART data can be collected.
- SATA/SAS HDDs, supported USB HDDs, SSDs and NVMe drives are included when detected and supported by the controller/bridge.
- The check is attempted once for every detected physical drive.
- The same persistent result state used by the manual **SMART CHECK** is written automatically, so the header status and per-drive results reflect the first-run check.
- While the drives are already deliberately awake for this initialization, Disk Monitor performs a first-run-only filesystem-usage read so the **used capacity** is available in the summary and individual drive cards.
- The open dashboard periodically synchronizes the SMART full-check state, so the header/result status updates after the first-run check without requiring a manual page refresh.
- A persistent marker is stored in the Disk Monitor cache after the initial pass. Any later container restart or normal application update with an existing cache uses the regular no-wake startup behavior and does **not** run another wake-all initialization check.
- The first-run capacity seeding is local to this initialization path; it does not replace the normal no-wake capacity policy.
- If a controller or USB bridge does not support SMART correctly, the check for that device can fail even though the drive itself is otherwise usable.

After this one-time installation check, Disk Monitor returns to its normal no-wake behavior for automatic monitoring and scheduled SMART refreshes.

### USB HDD standby time

USB enclosures and USB-to-SATA bridges often do not expose their real standby timer or power state reliably. If you use a mechanical USB HDD, first determine approximately how long that drive/enclosure takes to enter standby after the last disk activity.

Then enter the same value in Disk Monitor under the USB auto-standby setting for that drive.

Important:

- This value is used only for passive standby estimation inside Disk Monitor.
- Disk Monitor does **not** change the USB enclosure's real standby timer with this setting.
- Disk Monitor does not intentionally wake a sleeping USB HDD just to verify the estimate during normal monitoring.
- If the configured time does not match the enclosure's actual behavior, the displayed estimated standby state may be inaccurate.

## Update during development

```bash
git pull
docker compose pull
docker compose up -d
```

The local `./cache` directory remains persistent and is excluded from Git.

## Build from source

The repository still contains the `Dockerfile` and source files used by GitHub Actions. To build locally instead of using GHCR:

```bash
docker build -t disk-monitor-local .
```

## Important standby rule

Normal monitoring must not wake a sleeping mechanical HDD merely to collect monitoring or SMART data. The deliberate exceptions are explicit manual actions and the one-time initial SMART refresh on a genuinely fresh installation.

USB bridge behavior varies significantly by enclosure/controller. A state reported as estimated standby is not always equivalent to a directly queryable SATA/SAS standby state.

For mechanical USB HDDs, configure Disk Monitor's expected USB auto-standby time to match the enclosure's observed idle-to-standby delay. This setting is only used for passive estimation and does not program the enclosure itself.

## License

Disk Monitor is licensed under the **GNU General Public License v3.0 (GPL-3.0)**. See [LICENSE](LICENSE) for the full license text.