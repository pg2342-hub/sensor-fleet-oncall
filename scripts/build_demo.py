"""Build docs/index.html from the eval results, the events and the dashboard.

    python3 scripts/build_demo.py
"""

from __future__ import annotations

import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from eval import run_eval  # noqa: E402
from oncall import dashboard, detect, rules, world  # noqa: E402

SYM = {"offline": "offline", "view_low": "lost usable view", "link_poor": "weak radio link",
       "battery_low": "battery under 30%"}


def short(e: dict) -> str:
    p = e["packet"]
    if e["kind"] == "message":
        return "SOC: " + p["message"]
    if e["kind"] == "follow_up":
        return f"{e['sensors'][0]} still offline 30 min after the firmware window"
    syms = p["symptoms"]
    kinds = sorted({SYM[s["symptom"]] for s in syms})
    who = ", ".join(sorted({s["sensor"] for s in syms}))
    rec = "" if any(s["still_happening_at_decision"] for s in syms) else ", recovered"
    return f"{who} {' and '.join(kinds)}{rec}"


def main() -> None:
    res = run_eval.main()
    events = detect.build_events()
    claude = res.get("claude")
    best = claude["runs"][0]["decisions"] if claude else {e["id"]: rules.rules(e["packet"]) for e in events}
    dash = dashboard.build(events, best)
    data = {
        "gate": res["gate"],
        "setups": res["setups"],
        "claude": claude,
        "sites": [{"id": s[0], "name": s[1], "risk": s[2]} for s in world.SITES],
        "bands": [{"kind": "maintenance", "sites": m[1], "from": m[2], "to": m[3]} for m in world.MAINTENANCE]
        + [{"kind": "weather", "sites": [s[0] for s in world.SITES if s[4] == w[1]],
            "from": world.t(w[0], w[3]), "to": world.t(w[0], w[4])} for w in world.WEATHER if "Overcast" not in w[2]],
        "events": [{"id": e["id"], "kind": e["kind"], "site": e["site"], "time": e["packet"]["local_time"],
                    "minute": e["time"], "week": e["time"] // (7 * 1440) + 1, "sensors": e["sensors"],
                    "short": short(e), "packet": e["packet"], "label": e["label"],
                    "rules": rules.rules(e["packet"])} for e in events],
        "dash": dash,
        "how": ("Telemetry rules find symptoms and group them per site. Claude reads each event with the "
                "on-call policy and picks one of five actions, names the cause and drafts the page, ticket "
                "or reply. Three guardrails run after it: a whole site dark always pages, never two pages "
                "for one problem, and no site or sensor ID that is not in the event."),
    }
    if claude:
        r = claude["runs"]
        desc = (f"Claude handled {', '.join(str(x['right']) for x in r)} of 40 sensor events right across 3 runs "
                f"with {sum(x['critical'] for x in r)} missed alerts; paging on every alert got {res['setups']['naive']['right']}.")
    else:
        desc = (f"An on-call agent for 36 field video sensors at 12 substations; the hand-coded policy handles "
                f"{res['setups']['rules']['right']} of 40 events, paging on every alert {res['setups']['naive']['right']}.")
    base = open(os.path.join(ROOT, "scripts", "_base.css")).read()
    tpl = open(os.path.join(ROOT, "docs", "template.html")).read()
    html = (tpl.replace("/*BASE*/", base).replace("/*DESC*/", desc)
            .replace("/*DATA*/null", json.dumps(data, separators=(",", ":")).replace("</", "<\\/")))
    out = os.path.join(ROOT, "docs", "index.html")
    open(out, "w").write(html)
    subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "demo_chrome.py"), out,
                    "--repo", "sensor-fleet-oncall"], check=True)
    print("wrote docs/index.html", os.path.getsize(out), "bytes")


if __name__ == "__main__":
    main()
