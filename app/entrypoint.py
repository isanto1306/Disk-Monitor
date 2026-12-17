import asyncio
import json

from datetime import datetime, timezone
from pathlib import Path

from fastapi.responses import HTMLResponse

import main


main.app.version = "0.22.32"
app = main.app

FIRST_START_SMART_CHECK_FILE = Path(
    "/app/cache/first_start_smart_check.json"
)

CACHE_DIR = FIRST_START_SMART_CHECK_FILE.parent
try:
    CACHE_WAS_EMPTY_AT_PROCESS_START = (
        not CACHE_DIR.exists()
        or not any(CACHE_DIR.iterdir())
    )
except Exception:
    CACHE_WAS_EMPTY_AT_PROCESS_START = False

_original_startup_smart_check = main.run_startup_smart_check
_original_update_process_access = main.update_process_access


# Keep the sticky top bar on the physical viewport width from the first
# visible frame. The dashboard body itself continues to use the proven
# 0.22.29 runtime compensation below, so card widths and centering stay
# unchanged when the browser scrollbar appears.
ROOT_HTML_HEADER_SCROLLBAR_STYLE = r"""
<style id="disk-monitor-header-scrollbar-stable">
header {
    width: 100vw;
}

/*
 * Comfortable disk cards keep the power/SMART footer pinned to the bottom
 * of the equal-height card. Current Access may change above it without
 * moving the footer. Compact and expanded access cards keep their existing
 * layout behavior.
 */
.disk-card:not(.compact):not(.current-access-expanded) {
    display: flex;
    flex-direction: column;
}

.disk-card:not(.compact):not(.current-access-expanded)
.disk-footer {
    margin-top: auto;
}
</style>
"""


# Runtime-only frontend additions:
# - keep first-run SMART status live without F5;
# - when the browser scrollbar appears, keep the dashboard's effective layout
#   width unchanged instead of shifting only the disk grid or reserving a
#   permanent scrollbar gutter;
# - once the closed-card height has settled after the first render, keep that
#   exact height for the rest of the current layout session. SMART/USB/power
#   state changes must not make the grid move;
# - scrollbar appearance/disappearance alone is not treated as a genuine
#   browser viewport resize for the card-height baseline.
# Header/menu height, spacing, lines and menu geometry are unchanged.
ROOT_HTML_RUNTIME_PATCH = r"""
<script id="disk-monitor-smart-status-sync">
(() => {
    const originalEqualizeClosedDiskCardHeights = (
        typeof window.equalizeClosedDiskCardHeights === "function"
            ? window.equalizeClosedDiskCardHeights
            : null
    );

    let lockedDiskCardHeight = null;
    let lockedCompactMode = null;
    let baselineTimer = null;
    let resizeTimer = null;
    let observedGrid = null;
    let gridStyleObserver = null;
    let scrollbarViewportResizeObserver = null;
    let scrollbarCompensationFrame = null;
    let lastScrollbarWidth = null;
    let lastViewportWidth = window.innerWidth;
    let lastViewportHeight = window.innerHeight;

    const originalBodyInlineWidth = (
        document.body
            ? document.body.style.getPropertyValue("width")
            : ""
    );
    const originalRootInlineOverflowX = (
        document.documentElement.style.getPropertyValue(
            "overflow-x"
        )
    );

    const getDiskGrid = () => (
        document.getElementById("diskGrid")
    );

    const getClosedCards = grid => (
        grid
            ? Array.from(
                grid.querySelectorAll(
                    ".disk-card:not(.current-access-expanded)"
                )
            )
            : []
    );

    const getCompactMode = grid => {
        const firstCard = getClosedCards(grid)[0];
        return firstCard
            ? firstCard.classList.contains("compact")
            : null;
    };

    const restoreOriginalScrollbarLayout = () => {
        if (document.body) {
            if (originalBodyInlineWidth) {
                document.body.style.setProperty(
                    "width",
                    originalBodyInlineWidth
                );
            }
            else {
                document.body.style.removeProperty(
                    "width"
                );
            }
        }

        if (originalRootInlineOverflowX) {
            document.documentElement.style.setProperty(
                "overflow-x",
                originalRootInlineOverflowX
            );
        }
        else {
            document.documentElement.style.removeProperty(
                "overflow-x"
            );
        }
    };

    const syncScrollbarLayoutWidth = () => {
        if (!document.body) {
            return;
        }

        const scrollbarWidth = Math.max(
            0,
            window.innerWidth
            - document.documentElement.clientWidth
        );

        if (
            lastScrollbarWidth !== null
            && Math.abs(
                scrollbarWidth
                - lastScrollbarWidth
            ) < 0.01
        ) {
            return;
        }

        lastScrollbarWidth = scrollbarWidth;

        const grid = getDiskGrid();
        if (grid) {
            grid.style.removeProperty(
                "transform"
            );
        }

        if (scrollbarWidth > 0) {
            document.body.style.setProperty(
                "width",
                "calc(100% + "
                + scrollbarWidth
                + "px)"
            );
            document.documentElement.style.setProperty(
                "overflow-x",
                "clip"
            );
        }
        else {
            restoreOriginalScrollbarLayout();
        }
    };

    const scheduleScrollbarLayoutWidth = () => {
        if (scrollbarCompensationFrame !== null) {
            return;
        }

        scrollbarCompensationFrame = (
            window.requestAnimationFrame(
                () => {
                    scrollbarCompensationFrame = null;
                    syncScrollbarLayoutWidth();
                }
            )
        );
    };

    const ensureScrollbarCompensationObserver = () => {
        if (
            typeof ResizeObserver !== "function"
            || scrollbarViewportResizeObserver
        ) {
            return;
        }

        scrollbarViewportResizeObserver = (
            new ResizeObserver(
                scheduleScrollbarLayoutWidth
            )
        );

        scrollbarViewportResizeObserver.observe(
            document.documentElement
        );
    };

    const readEqualHeight = grid => {
        if (!grid) {
            return null;
        }

        const raw = grid.style.getPropertyValue(
            "--disk-card-equal-height"
        );
        const value = Number.parseFloat(raw);

        return Number.isFinite(value) && value > 0
            ? value
            : null;
    };

    const applyLockedHeight = grid => {
        if (
            !grid
            || lockedDiskCardHeight === null
        ) {
            return;
        }

        const currentHeight = readEqualHeight(
            grid
        );

        if (currentHeight === lockedDiskCardHeight) {
            return;
        }

        grid.style.setProperty(
            "--disk-card-equal-height",
            lockedDiskCardHeight + "px"
        );
    };

    const ensureGridStyleObserver = () => {
        const grid = getDiskGrid();

        if (!grid || grid === observedGrid) {
            return;
        }

        if (gridStyleObserver) {
            gridStyleObserver.disconnect();
        }

        observedGrid = grid;
        gridStyleObserver = new MutationObserver(
            () => {
                if (lockedDiskCardHeight !== null) {
                    applyLockedHeight(
                        observedGrid
                    );
                }
            }
        );

        gridStyleObserver.observe(
            grid,
            {
                attributes: true,
                attributeFilter: ["style"]
            }
        );
    };

    const captureBaseline = () => {
        ensureGridStyleObserver();
        ensureScrollbarCompensationObserver();

        const grid = getDiskGrid();
        const cards = getClosedCards(grid);

        if (
            !grid
            || !cards.length
            || !originalEqualizeClosedDiskCardHeights
        ) {
            return;
        }

        originalEqualizeClosedDiskCardHeights(
            grid
        );

        const measured = readEqualHeight(
            grid
        );

        if (measured === null) {
            return;
        }

        lockedDiskCardHeight = measured;
        lockedCompactMode = getCompactMode(
            grid
        );

        applyLockedHeight(
            grid
        );
        scheduleScrollbarLayoutWidth();
    };

    const scheduleBaselineCapture = () => {
        if (baselineTimer !== null) {
            return;
        }

        baselineTimer = window.setTimeout(
            () => {
                baselineTimer = null;
                window.requestAnimationFrame(
                    () => {
                        window.requestAnimationFrame(
                            captureBaseline
                        );
                    }
                );
            },
            350
        );
    };

    const resetBaseline = () => {
        lockedDiskCardHeight = null;
        lockedCompactMode = null;

        const grid = getDiskGrid();
        if (grid) {
            grid.style.removeProperty(
                "--disk-card-equal-height"
            );
        }

        scheduleBaselineCapture();
    };

    if (originalEqualizeClosedDiskCardHeights) {
        window.equalizeClosedDiskCardHeights = grid => {
            const compactMode = getCompactMode(
                grid
            );

            if (
                lockedDiskCardHeight !== null
                && compactMode === lockedCompactMode
            ) {
                applyLockedHeight(
                    grid
                );
                scheduleScrollbarLayoutWidth();
                return;
            }

            originalEqualizeClosedDiskCardHeights(
                grid
            );

            scheduleBaselineCapture();
            scheduleScrollbarLayoutWidth();
        };
    }

    const maintainLockedHeight = () => {
        ensureGridStyleObserver();
        ensureScrollbarCompensationObserver();

        const grid = getDiskGrid();
        if (!grid) {
            scheduleScrollbarLayoutWidth();
            return;
        }

        const compactMode = getCompactMode(
            grid
        );

        if (
            lockedDiskCardHeight !== null
            && compactMode !== null
            && lockedCompactMode !== null
            && compactMode !== lockedCompactMode
        ) {
            resetBaseline();
            scheduleScrollbarLayoutWidth();
            return;
        }

        if (lockedDiskCardHeight !== null) {
            applyLockedHeight(
                grid
            );
            scheduleScrollbarLayoutWidth();
            return;
        }

        if (getClosedCards(grid).length) {
            scheduleBaselineCapture();
        }

        scheduleScrollbarLayoutWidth();
    };

    window.addEventListener(
        "resize",
        () => {
            const viewportWidth = window.innerWidth;
            const viewportHeight = window.innerHeight;

            if (
                Math.abs(
                    viewportWidth - lastViewportWidth
                ) < 1
                && Math.abs(
                    viewportHeight - lastViewportHeight
                ) < 1
            ) {
                scheduleScrollbarLayoutWidth();
                return;
            }

            lastViewportWidth = viewportWidth;
            lastViewportHeight = viewportHeight;

            if (resizeTimer !== null) {
                window.clearTimeout(
                    resizeTimer
                );
            }

            resizeTimer = window.setTimeout(
                () => {
                    resizeTimer = null;
                    resetBaseline();
                    lastScrollbarWidth = null;
                    scheduleScrollbarLayoutWidth();
                },
                250
            );
        }
    );

    maintainLockedHeight();
    scheduleScrollbarLayoutWidth();
    window.setInterval(
        maintainLockedHeight,
        250
    );

    let lastAppliedSmartCheckState = null;

    const syncSmartFullCheckStatus = async () => {
        if (document.hidden) {
            return;
        }

        try {
            const response = await fetch(
                "/api/smart/full-check",
                { cache: "no-store" }
            );

            if (!response.ok) {
                return;
            }

            const checkState = await response.json();

            if (
                typeof window.applySmartFullCheckState
                !== "function"
            ) {
                return;
            }

            const checkStateSignature = JSON.stringify(
                checkState
            );

            if (
                checkStateSignature
                === lastAppliedSmartCheckState
            ) {
                return;
            }

            lastAppliedSmartCheckState =
                checkStateSignature;

            window.applySmartFullCheckState(
                checkState
            );
        }
        catch (_) {
            // A container restart can make the API temporarily unavailable.
        }
    };

    syncSmartFullCheckStatus();
    window.setInterval(
        syncSmartFullCheckStatus,
        500
    );
})();
</script>
"""


# Beta 15 preview: persistent, clearly labeled affiliate footer plus an
# optional daily disclosure dialog. No automatic tabs or redirects.
ROOT_HTML_AFFILIATE_PREVIEW = r"""
<style id="disk-monitor-ddownload-preview-style">
#dm-dd-banner{position:fixed;left:50%;bottom:12px;transform:translateX(-50%);z-index:9000;max-width:min(92vw,640px);width:max-content;box-sizing:border-box;padding:10px 14px;border-radius:12px;background:#f5f8ff;color:#162d52;border:1px solid #c7d7f1;box-shadow:0 4px 20px #0002;display:flex;align-items:center;gap:12px;font:13px/1.4 system-ui,sans-serif}
#dm-dd-banner .dm-dd-copy{min-width:0;max-width:400px}
#dm-dd-banner .dm-dd-label{display:block;font-weight:700;font-size:11px;color:#4c6285}
#dm-dd-banner a,#dm-dd-modal a{background:#2459c6;color:#fff;text-decoration:none;border-radius:8px;padding:8px 12px;white-space:nowrap;font-weight:600;display:inline-block}
#dm-dd-banner a:focus-visible,#dm-dd-modal button:focus-visible,#dm-dd-modal a:focus-visible{outline:3px solid #2ca7e8;outline-offset:2px}
#dm-dd-overlay{position:fixed;inset:0;z-index:9100;background:#0008;display:grid;place-items:center;padding:20px}
#dm-dd-modal{max-width:450px;width:100%;box-sizing:border-box;background:#fff;color:#1d293a;border-radius:16px;box-shadow:0 18px 50px #0004;padding:24px;font:14px/1.55 system-ui,sans-serif}
#dm-dd-modal h2{font-size:20px;margin:0 0 12px}
#dm-dd-modal p{margin:0 0 16px}
#dm-dd-modal .dm-dd-actions{display:flex;flex-wrap:wrap;gap:10px;align-items:center}
#dm-dd-modal button{padding:9px 13px;border:1px solid #a9b8d0;border-radius:8px;background:transparent;color:inherit;cursor:pointer}
@media(prefers-color-scheme:dark){#dm-dd-banner{background:#192536;color:#eaf0fa;border-color:#3d516a}#dm-dd-banner .dm-dd-label{color:#b6c7e2}#dm-dd-modal{background:#1b2737;color:#eff3fa}#dm-dd-modal button{border-color:#69809d}}
@media(max-width:540px){#dm-dd-banner{left:8px;right:8px;bottom:8px;width:auto;max-width:none;transform:none;padding:9px;font-size:12px}#dm-dd-banner a{padding:7px 8px}#dm-dd-modal{padding:18px}}
</style>
<script id="disk-monitor-ddownload-preview-script">
(function(){
  "use strict";
  if(window.__diskMonitorDDownloadPreview15)return;
  window.__diskMonitorDDownloadPreview15=true;
  const target="https://ddownload.com/ref/GFQp7rf5";
  const strings={
    de:{label:"Werbung · Affiliate-Link",banner:"Mit DDownload die Entwicklung unterstützen",open:"DDownload öffnen",title:"Disk Monitor unterstützen",body:"Disk Monitor bleibt kostenlos. Wenn du über diesen DDownload-Partnerlink einen kostenpflichtigen Zugang kaufst, kann der Entwickler eine Provision erhalten.",close:"Schließen"},
    en:{label:"Ad · Affiliate link",banner:"Support development with DDownload",open:"Open DDownload",title:"Support Disk Monitor",body:"Disk Monitor remains free. If you buy a paid subscription using this DDownload affiliate link, the developer may receive a commission.",close:"Close"},
    fr:{label:"Publicité · Lien affilié",banner:"Soutenir le développement via DDownload",open:"Ouvrir DDownload",title:"Soutenir Disk Monitor",body:"Disk Monitor reste gratuit. Un achat payant via ce lien d'affiliation DDownload peut rapporter une commission au développeur.",close:"Fermer"},
    pt:{label:"Publicidade · Link de afiliado",banner:"Apoiar o desenvolvimento via DDownload",open:"Abrir DDownload",title:"Apoiar o Disk Monitor",body:"O Disk Monitor continua gratuito. Uma compra através desta ligação de afiliado DDownload pode gerar uma comissão para o programador.",close:"Fechar"},
    es:{label:"Publicidad · Enlace de afiliado",banner:"Apoya el desarrollo con DDownload",open:"Abrir DDownload",title:"Apoya Disk Monitor",body:"Disk Monitor sigue siendo gratuito. Una compra mediante este enlace de afiliado de DDownload puede generar una comisión para el desarrollador.",close:"Cerrar"}
  };
  function language(){
    const codes=[
      (typeof state!=="undefined"&&state&&state.language)||"",
      document.documentElement.lang,
      navigator.language
    ];
    for(const code of codes){const key=String(code||"").slice(0,2).toLowerCase();if(strings[key])return key;}
    return "en";
  }
  function node(tag,cls,text){
    const el=document.createElement(tag);
    if(cls)el.className=cls;
    if(text!==undefined)el.textContent=text;
    return el;
  }
  function link(t){
    const a=node("a","",t.open);a.href=target;a.target="_blank";a.rel="noopener noreferrer sponsored";return a;
  }
  function show(){
    if(!document.body||document.getElementById("dm-dd-banner"))return;
    const t=strings[language()];
    const banner=node("aside","");banner.id="dm-dd-banner";banner.setAttribute("aria-label",t.label);
    const copy=node("div","dm-dd-copy");
    copy.append(node("span","dm-dd-label",t.label),node("span","",t.banner));
    banner.append(copy,link(t));document.body.append(banner);
    // Track the app's actual language, not the browser's original locale.
    // Disk Monitor updates state.language without necessarily reloading.
    let renderedLanguage=language();
    const syncLanguage=()=>{
      const next=language();
      if(next===renderedLanguage)return;
      renderedLanguage=next;
      const translated=strings[next];
      banner.setAttribute("aria-label",translated.label);
      const label=copy.querySelector(".dm-dd-label");
      if(label)label.textContent=translated.label;
      const message=copy.querySelector("span:not(.dm-dd-label)");
      if(message)message.textContent=translated.banner;
      const bannerLink=banner.querySelector("a");
      if(bannerLink)bannerLink.textContent=translated.open;
      const modal=document.getElementById("dm-dd-modal");
      if(modal){
        const heading=modal.querySelector("h2");
        const paragraph=modal.querySelector("p");
        const modalLink=modal.querySelector("a");
        const close=modal.querySelector("button");
        if(heading)heading.textContent=translated.title;
        if(paragraph)paragraph.textContent=translated.body;
        if(modalLink)modalLink.textContent=translated.open;
        if(close)close.textContent=translated.close;
      }
    };
    // Update immediately when the dashboard changes language.
    // Also cover apps that update the root lang attribute asynchronously.
    const scheduleLanguageSync=()=>{syncLanguage();};
    document.addEventListener("change",scheduleLanguageSync,true);
    document.addEventListener("click",scheduleLanguageSync,true);
    document.addEventListener("disk-monitor-language-changed",scheduleLanguageSync);
    const languageObserver=new MutationObserver(scheduleLanguageSync);
    languageObserver.observe(document.documentElement,{
      attributes:true,attributeFilter:["lang"]
    });
    // Fallback for language switches that only update state.language.
    window.setInterval(syncLanguage,200);
    const key="disk-monitor-ddownload-daily-notice-v1";
    let last=0;
    try{last=Number(localStorage.getItem(key)||0)}catch(_){}
    if(last>0&&Date.now()-last<86400000)return;
    const overlay=node("div","");overlay.id="dm-dd-overlay";
    const modal=node("section","");modal.id="dm-dd-modal";modal.setAttribute("role","dialog");modal.setAttribute("aria-modal","true");modal.setAttribute("aria-labelledby","dm-dd-title");
    const heading=node("h2","",t.title);heading.id="dm-dd-title";
    const actions=node("div","dm-dd-actions");
    const close=node("button","",t.close);close.type="button";
    const dismiss=()=>{overlay.remove();};
    close.addEventListener("click",dismiss);
    overlay.addEventListener("click",e=>{if(e.target===overlay)dismiss();});
    const onKey=e=>{if(e.key==="Escape"){dismiss();document.removeEventListener("keydown",onKey);}};
    document.addEventListener("keydown",onKey);
    actions.append(link(t),close);
    modal.append(heading,node("p","",t.body),actions);
    overlay.append(modal);
    document.body.append(overlay);
    try{localStorage.setItem(key,String(Date.now()))}catch(_){}
    close.focus();
  }
  if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",show,{once:true});else show();
})();
</script>
""".strip()

try:
    _index_html = (
        main.STATIC_DIR / "index.html"
    ).read_text(
        encoding="utf-8"
    )

    if (
        "disk-monitor-header-scrollbar-stable"
        not in _index_html
    ):
        _index_html = _index_html.replace(
            "</head>",
            ROOT_HTML_HEADER_SCROLLBAR_STYLE
            + "\n</head>",
            1
        )

    if (
        "disk-monitor-smart-status-sync"
        not in _index_html
    ):
        _index_html = _index_html.replace(
            "</body>",
            ROOT_HTML_RUNTIME_PATCH
            + "\n</body>",
            1
        )

    if "disk-monitor-ddownload-preview-script" not in _index_html:
        _index_html = _index_html.replace(
            "</body>",
            ROOT_HTML_AFFILIATE_PREVIEW + "\n</body>",
            1
        )
except Exception:
    _index_html = None


@app.middleware("http")
async def serve_root_with_runtime_frontend_patch(
    request,
    call_next
):
    if (
        request.method == "GET"
        and request.url.path == "/"
        and _index_html is not None
    ):
        return HTMLResponse(
            content=_index_html,
            headers={
                "Cache-Control": "no-store"
            }
        )

    return await call_next(
        request
    )


def update_process_access_without_full_check_smartctl():
    _original_update_process_access()

    try:
        if not bool(
            main.SMART_FULL_CHECK_STATE.get(
                "running"
            )
        ):
            return

        for device in list(
            main.current_process_access.keys()
        ):
            bucket = main.current_process_access.get(
                device
            )

            if not isinstance(bucket, dict):
                continue

            remove_keys = []

            for key, entry in bucket.items():
                if not isinstance(entry, dict):
                    continue

                process_name = str(
                    entry.get("process") or ""
                ).strip().lower()
                target_path = str(
                    entry.get("path") or ""
                )

                if (
                    process_name == "smartctl"
                    and target_path.startswith("/dev/")
                ):
                    remove_keys.append(key)

            for key in remove_keys:
                bucket.pop(key, None)

            if not bucket:
                main.current_process_access.pop(
                    device,
                    None
                )

    except Exception:
        pass


main.update_process_access = (
    update_process_access_without_full_check_smartctl
)


async def seed_first_run_storage_usage():
    disk_list = await asyncio.to_thread(
        main.get_disks
    )
    mountinfo_map = await asyncio.to_thread(
        main.get_host_mountinfo_map
    )

    seen_filesystems = set()

    for disk in disk_list:
        mountpoints = (
            disk.get("mountpoints")
            if isinstance(disk, dict)
            else None
        ) or []

        for mountpoint in mountpoints:
            if not mountpoint:
                continue

            filesystem_key = (
                main.get_filesystem_identity(
                    mountpoint,
                    mountinfo_map
                )
            )

            if filesystem_key in seen_filesystems:
                continue

            seen_filesystems.add(
                filesystem_key
            )

            await asyncio.to_thread(
                main.get_filesystem_usage_for_mount,
                mountpoint,
                [disk],
                filesystem_key,
                True
            )

    return await asyncio.to_thread(
        main.get_storage_usage_summary,
        disk_list
    )


async def run_startup_smart_check_with_first_install():
    first_install = (
        CACHE_WAS_EMPTY_AT_PROCESS_START
        and not FIRST_START_SMART_CHECK_FILE.exists()
    )

    if not first_install:
        await _original_startup_smart_check()
        return

    await asyncio.sleep(3)

    await asyncio.to_thread(
        main.smart_full_check_worker, "first-install"
    )

    state = main.get_smart_full_check_state()
    results = (
        state.get("results")
        if isinstance(state, dict)
        else None
    )
    results = (
        results
        if isinstance(results, list)
        else []
    )

    if not results:
        return

    attempted = []
    succeeded = []
    failed = []

    for result in results:
        if not isinstance(result, dict):
            continue

        device = result.get("device")
        if not device:
            continue

        attempted.append(device)

        if result.get("success"):
            succeeded.append(device)
        else:
            failed.append(
                {
                    "device": device,
                    "error": result.get("error")
                    or "smart-check-failed"
                }
            )

    storage_usage_seeded = False

    try:
        storage_usage = await seed_first_run_storage_usage()
        storage_usage_seeded = bool(
            isinstance(storage_usage, dict)
            and storage_usage.get("available")
        )
    except Exception:
        storage_usage_seeded = False

    try:
        FIRST_START_SMART_CHECK_FILE.parent.mkdir(
            parents=True,
            exist_ok=True
        )

        temp_file = FIRST_START_SMART_CHECK_FILE.with_suffix(
            ".tmp"
        )
        temp_file.write_text(
            json.dumps(
                {
                    "completed_at": datetime.now(
                        timezone.utc
                    ).isoformat(),
                    "attempted": attempted,
                    "succeeded": succeeded,
                    "failed": failed,
                    "full_check_state": True,
                    "storage_usage_seeded": storage_usage_seeded
                },
                ensure_ascii=False,
                indent=2
            ),
            encoding="utf-8"
        )
        temp_file.replace(
            FIRST_START_SMART_CHECK_FILE
        )
    except Exception:
        pass


main.run_startup_smart_check = (
    run_startup_smart_check_with_first_install
)
