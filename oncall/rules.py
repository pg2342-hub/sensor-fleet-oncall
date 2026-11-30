"""Two baselines that need no model.

- naive: what a plain threshold alerter does, a page for every detected event.
- rules: the on-call policy written as code. It reads telemetry well but cannot read the
  SOC's messages, so every message gets a generic reply.
"""

from __future__ import annotations


def naive(packet: dict) -> dict:
    if packet["event"] == "message":
        return {"action": "customer_update", "cause": "unknown"}
    return {"action": "page_now", "cause": "unknown"}


def _covered(packet: dict) -> bool:
    syms = {s["sensor"] for s in packet.get("symptoms", [])}
    return any(syms & set(i["sensors"]) for i in packet.get("open_items_at_site", []))


def rules(packet: dict) -> dict:
    if packet["event"] == "message":
        return {"action": "customer_update", "cause": "unknown"}
    syms = packet["symptoms"]
    site = packet["site"]
    ongoing = [s for s in syms if s["still_happening_at_decision"]]
    kinds = {s["symptom"] for s in syms}
    if packet["event"] == "follow_up":
        return {"action": "page_now", "cause": "failed_update"}
    if _in_window(packet):
        return {"action": "no_action", "cause": "planned_maintenance"}
    if _covered(packet):
        return {"action": "attach", "cause": "unknown"}
    weather = packet["weather_in_region_today"] != ["Clear"]
    if weather and packet["other_sites_with_the_same_symptom_now"]:
        return {"action": "no_action", "cause": "weather_visibility"}
    if not ongoing:
        return {"action": "no_action", "cause": "weather_visibility" if weather else "transient"}
    offline = {s["sensor"] for s in ongoing if s["symptom"] == "offline"}
    if len(offline) == len(site["sensors"]):
        if packet["open_pages_elsewhere_in_region"]:
            return {"action": "attach", "cause": "backhaul_down"}
        return {"action": "page_now", "cause": "site_power_loss"}
    high, night = site["risk"] == "high", packet["is_night"]
    if "battery_low" in kinds:
        r = next(s for s in ongoing if s["symptom"] == "battery_low")["readings"]
        hrs = r.get("hours_to_empty_at_this_rate", 999)
        sunrise_in = (24 * 60 - _minute(packet["local_time"]) + 6 * 60 + 45) / 60
        fence = any(s["sensor"][-1] in "AB" for s in ongoing)
        if hrs < sunrise_in and ((fence and high) or site["power"] == "solar"):
            return {"action": "page_now", "cause": "battery_low"}
        return {"action": "ticket", "cause": "battery_low"}
    for s in ongoing:
        if s["sensor"][-1] in "AB" and s["symptom"] in ("offline", "view_low") and (high or night):
            return {"action": "page_now", "cause": "sensor_offline" if s["symptom"] == "offline" else "lens_obstructed"}
    if kinds == {"link_poor"}:
        return {"action": "ticket", "cause": "mesh_link_degraded"}
    return {"action": "ticket", "cause": "sensor_offline" if "offline" in kinds else "lens_obstructed"}


def _in_window(packet: dict) -> bool:
    for m in packet["maintenance_windows_near_now"]:
        lo, hi = _abs(m["from"]), _abs(m["to"])
        if all(lo <= _abs(s["started"]) < hi for s in packet["symptoms"]):
            return True
    return False


def _abs(stamp: str) -> int:
    day = int(stamp.split()[1])
    return (day - 1) * 1440 + _minute(stamp)


def _minute(local: str) -> int:
    hh, mm = local.split()[-1].split(":")
    return int(hh) * 60 + int(mm)
