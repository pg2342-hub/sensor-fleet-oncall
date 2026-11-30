"""Pilot ops dashboard: one row per site per week, scored against the pilot scorecard.

Two metrics come from the simulated telemetry and the on-call log (usable view, missed
alerts). Intrusion-alert numbers (alerts, false alarms, time to acknowledge, operator
agreement) are a separate seeded simulation of how a SOC works the alerts; they are
labelled synthetic on the page.
"""

from __future__ import annotations

import random
import statistics

from oncall import world
from oncall.detect import _bad

TARGETS = {
    "usable_view_pct": (98.0, ">=", "Usable view, share of sensor-hours (planned work excluded)"),
    "false_alarms_per_sensor": (2.0, "<=", "False alarms per sensor per week"),
    "median_ack_min": (3.0, "<=", "Median minutes for the SOC to acknowledge an alert"),
    "agreement_pct": (90.0, ">=", "Operator agreed with the agent's event label"),
}

# Where the SOC sim is noisy before tuning: wildlife at Red Oak and Fox Bend in week 1,
# zone masks added in week 2. Pine Hollow's night desk is slow in week 1.
_FALSE_BASE = {"S05": 11, "S10": 9}
_SLOW_ACK = {("S03", 1): 4.6}


def _planned(sid: str, minute: int) -> bool:
    return any(sid[:3] in m[1] and m[2] <= minute < m[3] for m in world.MAINTENANCE)


def usable_view(tel: dict, site_id: str, week: int) -> float:
    lo, hi = (week - 1) * 7 * 1440, week * 7 * 1440
    good = total = 0
    for k in "ABC":
        sid = f"{site_id}-{k}"
        for r in tel[sid]:
            if not (lo <= r["t"] < hi) or _planned(sid, r["t"]):
                continue
            total += 1
            good += r["online"] and not _bad("view_low", r)
    return round(100 * good / total, 1)


def soc_sim(site_id: str, week: int, seed: int = 11) -> dict:
    rng = random.Random(f"{seed}-{site_id}-{week}")
    false = _FALSE_BASE.get(site_id, rng.randint(1, 6)) if week == 1 else rng.randint(0, 4)
    if week == 2 and site_id in _FALSE_BASE:
        false = 5
    real = rng.choice([0, 0, 0, 1])
    alerts = false + real + rng.randint(0, 2)       # the rest are authorized activity (crews, deliveries)
    acks = [rng.uniform(0.8, 3.4) for _ in range(max(alerts, 1))]
    med = _SLOW_ACK.get((site_id, week), round(statistics.median(acks), 1))
    agree = round(100 * (1 - rng.uniform(0.0, 0.08) - (0.06 if week == 1 and site_id in _FALSE_BASE else 0)), 1)
    return {"alerts": alerts, "false_alarms": false, "real_intrusions": real,
            "false_alarms_per_sensor": round(false / 3, 1), "median_ack_min": med, "agreement_pct": agree}


def _miss(metric: str, value: float) -> bool:
    target, op, _ = TARGETS[metric]
    return value < target if op == ">=" else value > target


def build(events: list[dict], decisions: dict[str, dict], tel: dict | None = None) -> dict:
    tel = tel or world.telemetry()
    weeks = {}
    for w in range(1, 5):
        lo, hi = (w - 1) * 7 * 1440, w * 7 * 1440
        sites = []
        for s in world.SITES:
            sid = s[0]
            m = {"usable_view_pct": usable_view(tel, sid, w), **soc_sim(sid, w)}
            evs = [e for e in events if e["site"] == sid and lo <= e["time"] < hi]
            acts = [decisions[e["id"]]["action"] for e in evs]
            m["pages"] = acts.count("page_now")
            m["tickets"] = acts.count("ticket")
            m["events"] = len(evs)
            m["missed_alerts"] = sum(1 for e in evs if e["label"]["alert"]
                                     and decisions[e["id"]]["action"] not in ("page_now", "attach"))
            misses = [k for k in TARGETS if _miss(k, m[k])]
            if m["missed_alerts"]:
                misses.append("missed_alerts")
            m["misses"] = misses
            m["status"] = "on track" if not misses else ("watch" if len(misses) == 1 else "off track")
            sites.append({"id": sid, "name": s[1], "risk": s[2], **m})
        weeks[w] = {"sites": sites,
                    "on_track": sum(x["status"] == "on track" for x in sites),
                    "watch": sum(x["status"] == "watch" for x in sites),
                    "off_track": sum(x["status"] == "off track" for x in sites),
                    "pages": sum(x["pages"] for x in sites), "tickets": sum(x["tickets"] for x in sites),
                    "false_alarms": sum(x["false_alarms"] for x in sites),
                    "usable_view_pct": round(statistics.mean(x["usable_view_pct"] for x in sites), 1)}
    return {"targets": {k: {"target": v[0], "op": v[1], "label": v[2]} for k, v in TARGETS.items()},
            "weeks": weeks}
