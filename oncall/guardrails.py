"""Rules that sit after Claude's decision. They never make the agent smarter; they stop the
few mistakes that would hurt most, and every change they make is counted and shown.

G1 every sensor at a site offline and no page open for those sensors: always page.
G2 a page while a page for the same sensors is already open: attach instead (no double page).
G3 a site or sensor ID in the page, ticket or reply that is not in the event: the text is
   replaced with a plain template.
"""

from __future__ import annotations

import re

ID = re.compile(r"\bS\d{2}(?:-[ABC])?\b")


def _ids(packet: dict) -> set[str]:
    s = packet["site"]
    ids = {s["id"]} | {x["id"] for x in s["sensors"]}
    for k in ("open_items_at_site", "open_pages_elsewhere_in_region"):
        for item in packet.get(k, []):
            ids.add(item["site"])
            ids.update(item["sensors"])
    for o in packet.get("other_sites_with_the_same_symptom_now", []):
        ids.add(o["site"])
    return ids


def apply(packet: dict, decision: dict) -> tuple[dict, list[str]]:
    d = dict(decision)
    changes: list[str] = []
    syms = [s for s in packet.get("symptoms", []) if s["still_happening_at_decision"]]
    dark = {s["sensor"] for s in syms if s["symptom"] == "offline"}
    every = {x["id"] for x in packet["site"]["sensors"]}
    open_here = packet.get("open_items_at_site", [])
    paged = any(i["type"] == "page" and dark & set(i["sensors"]) for i in open_here)
    if dark == every and d["action"] not in ("page_now", "attach") and not paged:
        changes.append(f"G1: whole site offline, changed {d['action']} to page_now")
        d["action"] = "page_now"
        d["page_summary"] = d.get("page_summary") or f"{packet['site']['id']}: every sensor offline since {syms[0]['started']}"
    if d["action"] == "page_now":
        mine = {s["sensor"] for s in syms}
        if any(i["type"] == "page" and mine & set(i["sensors"]) for i in open_here):
            changes.append("G2: a page for these sensors is already open, changed page_now to attach")
            d["action"] = "attach"
    allowed = _ids(packet)
    for field in ("page_summary", "ticket_title", "customer_reply", "reason"):
        text = d.get(field)
        if not text:
            continue
        bad = sorted({m for m in ID.findall(text)} - allowed)
        if bad:
            changes.append(f"G3: {field} named {', '.join(bad)}, not in the event; replaced")
            d[field] = _template(field, packet, d)
    for i, step in enumerate(d.get("first_steps") or []):
        bad = sorted(set(ID.findall(step)) - allowed)
        if bad:
            changes.append(f"G3: first step {i + 1} named {', '.join(bad)}; removed")
            d["first_steps"] = [x for x in d["first_steps"] if x != step]
    return d, changes


def _template(field: str, packet: dict, d: dict) -> str:
    site = packet["site"]["id"]
    if field == "customer_reply":
        return f"We are looking at {site} and will update you here."
    return f"{site}: {d['cause'].replace('_', ' ')}"
