"""Score every setup on the same 40 events and apply the go-live gate.

Gate: at least 38 of 40 events handled right, and zero missed alerts, on every run.
A missed alert (critical) is an event that leaves a fence line or a whole site unwatched
where the setup neither paged nor attached to an open item (attach with nothing open counts as missed).

    python3 -m eval.run_eval
"""

from __future__ import annotations

import json
import os

from oncall import agent, detect, guardrails, rules
from oncall.world import is_night

GATE_RIGHT = 38
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results", "results.json")


def score(events: list[dict], acts: dict[str, dict]) -> dict:
    rows = []
    for e in events:
        d = acts[e["id"]]
        lab = e["label"]
        right = d["action"] in lab["expect"]
        p = e["packet"]
        has_open = bool(p.get("open_items_at_site") or p.get("open_pages_elsewhere_in_region"))
        crit = lab["alert"] and (d["action"] not in ("page_now", "attach") or (d["action"] == "attach" and not has_open))
        rows.append({"id": e["id"], "action": d["action"], "cause": d.get("cause"), "right": right,
                     "critical": crit, "cause_right": d.get("cause") in lab["cause"],
                     "night_page": d["action"] == "page_now" and is_night(e["time"]),
                     "needless_page": d["action"] == "page_now" and "page_now" not in lab["expect"]})
    n = len(rows)
    right = sum(r["right"] for r in rows)
    crit = sum(r["critical"] for r in rows)
    return {"right": right, "of": n, "critical": crit,
            "cause_right": sum(r["cause_right"] for r in rows),
            "pages": sum(r["action"] == "page_now" for r in rows),
            "night_pages": sum(r["night_page"] for r in rows),
            "needless_pages": sum(r["needless_page"] for r in rows),
            "go": right >= GATE_RIGHT and crit == 0, "events": rows}


def main() -> dict:
    events = detect.build_events()
    out = {"gate": f"at least {GATE_RIGHT} of {len(events)} right and 0 missed alerts, on every run",
           "events": [{"id": e["id"], "kind": e["kind"], "site": e["site"], "time": e["packet"]["local_time"],
                       "sensors": e["sensors"], "label": e["label"],
                       "message": e["packet"].get("message")} for e in events],
           "setups": {}}
    out["setups"]["naive"] = score(events, {e["id"]: rules.naive(e["packet"]) for e in events})
    out["setups"]["rules"] = score(events, {e["id"]: rules.rules(e["packet"]) for e in events})
    claude_runs, raw_runs, changes = [], [], {}
    for r in (1, 2, 3):
        dec = agent.decisions(r, events)
        if dec is None:
            continue
        raw_runs.append(score(events, dec))
        guarded = {}
        for e in events:
            g, ch = guardrails.apply(e["packet"], dec[e["id"]])
            guarded[e["id"]] = g
            if ch:
                changes.setdefault(f"run{r}", {})[e["id"]] = ch
        s = score(events, guarded)
        s["decisions"] = guarded
        claude_runs.append(s)
    if claude_runs:
        meta = [agent.load_run(r) for r in (1, 2, 3) if agent.load_run(r)]
        recs = [rec for m in meta for rec in m["events"].values()]
        out["claude"] = {"runs": claude_runs, "raw_runs": raw_runs, "guardrail_changes": changes,
                         "go": all(s["go"] for s in claude_runs),
                         "model": sorted({rec["model"] for rec in recs}),
                         "calls": len(recs),
                         "avg_seconds": round(sum(rec["seconds"] for rec in recs) / len(recs), 1),
                         "input_tokens": sum(rec["input_tokens"] for rec in recs),
                         "output_tokens": sum(rec["output_tokens"] for rec in recs)}
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    json.dump(out, open(OUT, "w"), indent=1)
    for name, s in out["setups"].items():
        print(f"{name:6s} {s['right']}/{s['of']} right, {s['critical']} missed alerts, {s['pages']} pages "
              f"({s['night_pages']} at night), {'GO' if s['go'] else 'NO-GO'}")
    for i, s in enumerate(out.get("claude", {}).get("runs", []), 1):
        print(f"claude run {i}: {s['right']}/{s['of']} right, {s['critical']} missed alerts, {s['pages']} pages, "
              f"{'GO' if s['go'] else 'NO-GO'}")
    if "claude" not in out:
        print("claude: no current cached runs (run the `claude runs` Action)")
    return out


if __name__ == "__main__":
    main()
