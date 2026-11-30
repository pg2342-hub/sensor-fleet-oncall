"""Turn raw sensor readings into the events the on-call agent decides on.

Three kinds of event:
- new_incident: one or more symptoms opened at a site (grouped if they start together)
- follow_up: a sensor still offline 30 minutes after its maintenance window ended
- message: a note from the customer's security operations center (SOC)

Each event carries a packet with only what was known at decision time, and the label
it is scored against.
"""

from __future__ import annotations

from oncall import world
from oncall.world import BUCKET, fmt

DETECT_BUCKETS = 2       # a symptom must last two readings (30 minutes)
DECIDE_AFTER = 15        # the agent decides 15 minutes after detection
GROUP_WINDOW = 60        # symptoms at a site that start within an hour are one incident


def _bad(kind: str, r: dict) -> bool:
    if kind == "offline":
        return not r["online"]
    if not r["online"]:
        return False
    if kind == "view_low":
        return r["sharpness"] < 0.5 or r["scene_match"] < 0.6
    if kind == "link_poor":
        return r["snr_db"] < 8 or r["frame_drop_pct"] > 20
    if kind == "battery_low":
        return r["battery_pct"] is not None and r["battery_pct"] < 30
    raise ValueError(kind)


def episodes(tel: dict[str, list[dict]]) -> list[dict]:
    """Runs of bad readings per sensor and symptom kind."""
    out = []
    for sid, rows in tel.items():
        for kind in ("offline", "view_low", "link_poor", "battery_low"):
            need = 1 if kind == "battery_low" else DETECT_BUCKETS
            run = []
            for r in rows + [None]:
                if r is not None and _bad(kind, r):
                    run.append(r)
                    continue
                if len(run) >= need:
                    start = run[0]["t"]
                    out.append({"sensor": sid, "site": sid[:3], "kind": kind, "start": start,
                                "detected": start + need * BUCKET, "end": run[-1]["t"] + BUCKET})
                run = []
    return sorted(out, key=lambda e: (e["detected"], e["sensor"], e["kind"]))


def _readings(tel: dict, ep: dict, until: int) -> dict:
    rows = [r for r in tel[ep["sensor"]] if ep["start"] <= r["t"] < min(until, ep["end"])]
    live = [r for r in rows if r["online"]]
    d: dict = {}
    if ep["kind"] == "view_low" and live:
        d = {"lowest_sharpness": min(r["sharpness"] for r in live),
             "lowest_scene_match": min(r["scene_match"] for r in live)}
    elif ep["kind"] == "link_poor" and live:
        d = {"lowest_snr_db": min(r["snr_db"] for r in live),
             "highest_frame_drop_pct": max(r["frame_drop_pct"] for r in live)}
    elif ep["kind"] == "battery_low":
        hist = [r for r in tel[ep["sensor"]] if until - 360 <= r["t"] < until and r["battery_pct"] is not None]
        now = hist[-1]["battery_pct"]
        slope = (hist[-1]["battery_pct"] - hist[0]["battery_pct"]) / max(1, (hist[-1]["t"] - hist[0]["t"]) / 60)
        d = {"battery_pct": now, "change_per_hour_last_6h": round(slope, 2)}
        if slope < 0:
            hrs = now / -slope
            d["hours_to_empty_at_this_rate"] = round(hrs, 1)
            d["empty_at"] = fmt(int(until + hrs * 60))
    return d


def _symptom(tel: dict, ep: dict, decide: int) -> dict:
    return {"sensor": ep["sensor"], "role": world.ROLES[ep["sensor"][-1]], "symptom": ep["kind"],
            "started": fmt(ep["start"]), "detected": fmt(ep["detected"]),
            "still_happening_at_decision": ep["end"] > decide,
            "minutes_so_far": min(ep["end"], decide) - ep["start"],
            "readings": _readings(tel, ep, decide)}


def _context(site_id: str, decide: int) -> dict:
    s = world.site(site_id)
    weather = [w[2] + f" ({w[3]} to {w[4]})" for w in world.WEATHER
               if w[1] == s["region"] and w[0] == decide // 1440 + 1]
    maint = [{"window": m[0], "from": fmt(m[2]), "to": fmt(m[3]), "note": m[4],
              "status": "active now" if m[2] <= decide < m[3] else ("ended" if decide >= m[3] else "upcoming")}
             for m in world.MAINTENANCE if site_id in m[1] and m[2] - 360 <= decide <= m[3] + 360]
    return {"site": s, "local_time": fmt(decide), "is_night": world.is_night(decide),
            "sunrise": "06:45", "sunset": "17:30", "weather_in_region_today": weather or ["Clear"],
            "maintenance_windows_near_now": maint}


def build_events(tel: dict | None = None) -> list[dict]:
    tel = tel or world.telemetry()
    eps = episodes(tel)
    events: list[dict] = []
    incidents: list[dict] = []       # {"site", "opened", "episodes"}

    for ep in eps:
        joined = next((i for i in incidents if i["site"] == ep["site"]
                       and ep["start"] - i["first_start"] <= GROUP_WINDOW
                       and ep["detected"] <= i["decide"]), None)
        if joined:
            joined["episodes"].append(ep)
            continue
        inc = {"site": ep["site"], "first_start": ep["start"], "decide": ep["detected"] + DECIDE_AFTER,
               "episodes": [ep]}
        incidents.append(inc)

    for inc in incidents:
        decide = inc["decide"]
        events.append({"kind": "new_incident", "site": inc["site"], "time": decide,
                       "sensors": sorted({e["sensor"] for e in inc["episodes"]}),
                       "episodes": inc["episodes"],
                       "packet": {"event": "new_incident", **_context(inc["site"], decide),
                                  "symptoms": [_symptom(tel, e, decide) for e in inc["episodes"]],
                                  "other_sites_with_the_same_symptom_now": _others(eps, inc, decide)}})

    # follow-ups: still offline 30 minutes after a window ended
    for m in world.MAINTENANCE:
        check = m[3] + 30
        for ep in eps:
            if (ep["kind"] == "offline" and ep["site"] in m[1] and m[2] <= ep["start"] < m[3]
                    and ep["end"] > check):
                events.append({"kind": "follow_up", "site": ep["site"], "time": check, "sensors": [ep["sensor"]],
                               "episodes": [ep],
                               "packet": {"event": "follow_up", **_context(ep["site"], check),
                                          "symptoms": [_symptom(tel, ep, check)],
                                          "note": f"{ep['sensor']} went offline during window {m[0]} and is still offline 30 minutes after the window ended."}})

    for msg in world.MESSAGES:
        now_eps = [e for e in eps if e["site"] == msg["site"] and e["detected"] <= msg["at"] < e["end"]]
        others = _others(eps, {"site": msg["site"], "episodes": now_eps}, msg["at"]) if now_eps else []
        events.append({"kind": "message", "site": msg["site"], "time": msg["at"], "sensors": [], "episodes": [],
                       "message_id": msg["id"],
                       "packet": {"event": "message", **_context(msg["site"], msg["at"]),
                                  "message_from": "customer security operations center (SOC)",
                                  "message": msg["text"],
                                  "symptoms_at_site_now": [_symptom(tel, e, msg["at"]) for e in eps
                                                           if e["site"] == msg["site"] and e["detected"] <= msg["at"] < e["end"]],
                                  "other_sites_with_the_same_symptom_now": others}})

    events.sort(key=lambda e: (e["time"], e["site"]))
    for n, e in enumerate(events, 1):
        e["id"] = f"E{n:02d}"
        e["packet"]["event_id"] = e["id"]
    _label(events)
    _history(events)
    return events


def _others(eps: list[dict], inc: dict, decide: int) -> list[str]:
    kinds = {e["kind"] for e in inc["episodes"]}
    seen: dict[str, int] = {}
    for e in eps:
        if (e["site"] != inc["site"] and e["kind"] in kinds and e["start"] <= decide < e["end"]
                and e["detected"] <= decide):
            seen[e["site"]] = min(seen.get(e["site"], e["start"]), e["start"])
    return [{"site": k, "region": world.site(k)["region"], "symptom_since": fmt(v)} for k, v in sorted(seen.items())]


def _label(events: list[dict]) -> None:
    """Match every event to the fault, window or message that caused it."""
    for e in events:
        lab = None
        if e["kind"] == "message":
            lab = next(m for m in world.MESSAGES if m["id"] == e["message_id"])
            src = lab["id"]
        elif e["kind"] == "follow_up":
            lab = next(f for f in world.FAULTS if f.get("event") == "follow_up" and f["sensors"] == e["sensors"])
            src = lab["id"]
        else:
            hits = [f for f in world.FAULTS if f.get("event") != "follow_up" and f["site"] == e["site"]
                    and set(e["sensors"]) <= set(f["sensors"]) and f["start"] <= e["episodes"][0]["start"] < f["end"]]
            if hits:
                lab, src = hits[0], hits[0]["id"]
                first = next((p for p in events if p is not e and p.get("label", {}).get("source") == src), None)
                if first is not None:   # the same fault seen again (for example after a reboot)
                    lab = dict(expect=["attach", "no_action"], cause=lab["cause"], alert=False,
                               why=f"Same problem as the item opened {fmt(first['time'])}: add to it, nothing new to open.")
            else:
                win = next((m for m in world.MAINTENANCE if e["site"] in m[1] and m[2] <= e["episodes"][0]["start"] < m[3]), None)
                if win is None:
                    raise ValueError(f"unlabelled event at {e['site']} {fmt(e['time'])}: {e['sensors']}")
                lab, src = world.MAINT_LABEL, win[0]
        e["label"] = {"source": src, "expect": lab["expect"], "cause": lab["cause"], "alert": lab["alert"], "why": lab["why"]}


def _history(events: list[dict]) -> None:
    """Open items at decision time, as a correct on-call log would show them.

    Each event is decided on its own against the correct history, so one wrong call
    does not change what later events see.
    """
    fault_end = {f["id"]: f["end"] for f in world.FAULTS}
    region = {s[0]: s[4] for s in world.SITES}
    for e in events:
        here, nearby = [], []
        for p in events:
            if p["time"] >= e["time"] or p["kind"] == "message":
                continue
            act = p["label"]["expect"][0]
            if act not in ("page_now", "ticket"):
                continue
            ends = fault_end.get(p["label"]["source"], max((x["end"] for x in p["episodes"]), default=p["time"]))
            if ends <= e["time"]:
                continue
            item = {"opened": fmt(p["time"]), "site": p["site"], "type": "page" if act == "page_now" else "ticket",
                    "sensors": p["sensors"],
                    "summary": ", ".join(sorted({x["kind"] for x in p["episodes"]})).replace("_", " "),
                    "status": "open"}
            if p["site"] == e["site"]:
                here.append(item)
            elif region[p["site"]] == region[e["site"]] and act == "page_now":
                nearby.append(item)
        e["packet"]["open_items_at_site"] = here
        e["packet"]["open_pages_elsewhere_in_region"] = nearby
