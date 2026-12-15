# Disk Monitor for ZimaOS

Disk Monitor is a self-hosted storage and SMART monitoring dashboard for ZimaOS/Linux.

## Stable release 0.32.107 · 2026-12-15

**What's new in 0.32.107**

- Open System Analysis to review CPU, RAM, swap, I/O waits, memory and I/O pressure, FFmpeg activity, selected services and drive throughput. Samples are stored locally every minute for up to 90 days. All five time ranges refresh while the window is visible.
- Inspect CPU, GPU and memory modules. The motherboard info button shows BIOS, PCIe, SATA, M.2, USB, Ethernet speeds, fans and temperatures where supported. Firmware port counts can include internal connections.
- Review CPU package and RAM energy and estimated costs using your saved tariff. RAM power is identified as measured, estimated or manual. You can also disable it. Sensor coverage varies and values can overlap.
- Choose Performance test beside SMART history to measure sequential read speed. Confirmation is required because a sleeping drive will wake. The optional write test uses a temporary file on a supported single-drive volume and requires 1,152 MiB free.
- Includes metric explanations, fixed controls, improved scrolling, aligned SMART buttons and clearer error messages in German, English, French, Portuguese and Spanish. Invalid process names and faulty sensor readings no longer interrupt the entire sample.

The analysis window opens at the top and keeps your position during refreshes. The fixed header shows the selected interval, timestamp and sample count. Use the info buttons for explanations. The first CPU average needs two samples, about one minute apart. The analysis uses host counters from `/host/proc` and `/host/sys` and stores its history in `/app/cache/system_analysis.sqlite3`. Preserve the existing cache when upgrading.

### Interpreting power readings

The RAM profile prioritizes RAPL DRAM and supported HWMON readings, then falls back to a model estimate or a rough DDR3/DDR4/DDR5 estimate when possible. Generic estimates are uncalibrated. Manual values cover all modules together. Unattributed legacy RAM readings are excluded from energy calculations. Component readings do not represent total NAS consumption.

### Drive performance test

The read test transfers 128 MiB using direct I/O. The optional write test writes and flushes 128 MiB to an unnamed temporary file, removed automatically on close. It skips RAID members and volumes without a verified direct mount. Direct I/O and temporary file support depend on the host. Results reflect a short sequential workload and can vary with caching and other activity.

### Änderungen auf Deutsch

**Neu in Version 0.32.107**

- Die Systemanalyse zeigt CPU, RAM, Swap, I/O-Wartezeit, Speicher- und I/O-Druck, FFmpeg, ausgewählte Dienste und Laufwerksaktivität. Disk Monitor speichert jede Minute eine Messung lokal für bis zu 90 Tage. Alle fünf Zeiträume aktualisieren sich bei geöffnetem Fenster automatisch.
- Neue Details zu CPU, GPU und RAM-Modulen. Über das ⓘ am Mainboard siehst du je nach Hardware BIOS, PCIe, SATA, M.2, USB, LAN-Geschwindigkeiten, Lüfter und Temperaturen. Vom BIOS gemeldete Anschlüsse können intern sein.
- Energie und geschätzte Kosten für CPU-Paket und RAM mit dem gespeicherten Stromtarif. Die RAM-Anzeige unterscheidet Messwerte, Schätzungen und manuelle Angaben und lässt sich deaktivieren. Sensorbereiche können sich überschneiden.
- Der Leistungstest bei den SMART-Attributen misst die sequenzielle Lesegeschwindigkeit. Er startet erst nach Bestätigung und weckt schlafende Laufwerke auf. Der optionale Schreibtest verwendet eine temporäre Datei auf einem unterstützten Einzelvolume und benötigt 1.152 MiB freien Platz.
- Erklärungen zu den Messwerten, feste Bedienelemente, verbessertes Scrollen, bündige SMART-Buttons und klarere Fehlermeldungen in fünf Sprachen. Ungültige Prozessnamen und fehlerhafte Sensorwerte unterbrechen nicht mehr die gesamte Messung.

### Existing SMART and tariff features

The SMART check dialog updates its labels, progress and results immediately when the interface language changes.

The energy history displays estimated consumption and electricity costs in two compact, full-width rows below the unchanged period controls. Labels and values remain aligned across supported languages and currencies. The energy history shows estimated electricity costs for the selected period after a price per kWh and currency have been saved in Settings. The tariff is shared across browsers and persisted in `/app/cache/energy_tariff.json`. The current tariff applies retrospectively to the displayed energy; no historical tariff tracking or currency conversion is performed.

## Docker image

The current stable image is published automatically to GitHub Container Registry:

```text
ghcr.io/isanto1306/disk-monitor:latest
ghcr.io/isanto1306/disk-monitor:0.32.107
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

## Updating an existing installation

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