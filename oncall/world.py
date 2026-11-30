"""A made-up 28-day pilot: 12 remote substations, 3 video sensors each, and every fault,
planned window, weather spell and operator message the on-call agent has to handle.

Nothing here describes a real utility, site or vendor system. Each fault carries the label
the eval scores against (the actions a good on-call engineer would accept, and whether
missing it leaves a site unwatched).
"""

from __future__ import annotations

import random

BUCKET = 15          # minutes per telemetry reading
DAYS = 28
SUNRISE = 6 * 60 + 45
SUNSET = 17 * 60 + 30


def t(day: int, hhmm: str) -> int:
    """Minutes since the pilot started (Day 1, 00:00)."""
    h, m = hhmm.split(":")
    return (day - 1) * 1440 + int(h) * 60 + int(m)


def fmt(minute: int) -> str:
    day, rest = divmod(minute, 1440)
    return f"Day {day + 1} {rest // 60:02d}:{rest % 60:02d}"


def is_night(minute: int) -> bool:
    m = minute % 1440
    return m < SUNRISE or m >= SUNSET


SITES = [
    # id, name, risk tier, power, region
    ("S01", "Elm Ridge", "high", "grid", "east"),
    ("S02", "Cane Creek", "standard", "grid", "east"),
    ("S03", "Pine Hollow", "high", "grid", "east"),
    ("S04", "Mill Branch", "standard", "grid", "east"),
    ("S05", "Red Oak", "high", "grid", "central"),
    ("S06", "Briar Flat", "standard", "grid", "central"),
    ("S07", "Sandy Run", "standard", "grid", "central"),
    ("S08", "Laurel Fork", "standard", "grid", "central"),
    ("S09", "Stone Gap", "standard", "grid", "west"),
    ("S10", "Fox Bend", "standard", "solar", "west"),
    ("S11", "Hawk Hill", "high", "solar", "west"),
    ("S12", "Cedar Point", "standard", "solar", "west"),
]
ROLES = {"A": "fence line, north side", "B": "fence line, main gate", "C": "transformer yard"}
FENCE = {"A", "B"}


def site(site_id: str) -> dict:
    s = next(x for x in SITES if x[0] == site_id)
    return {"id": s[0], "name": s[1], "risk": s[2], "power": s[3], "region": s[4],
            "sensors": [{"id": f"{s[0]}-{k}", "role": ROLES[k],
                         "link": ("wireless mesh via " + f"{s[0]}-B" if k == "C" else "wireless mesh to the site node")}
                        for k in "ABC"]}


def sensors() -> list[str]:
    return [f"{s[0]}-{k}" for s in SITES for k in "ABC"]


WEATHER = [
    # day, region, text, start, end
    (5, "central", "Thunderstorm warning, wind gusts to 50 mph", "13:00", "17:00"),
    (6, "west", "Overcast all day, little sun", "00:00", "23:59"),
    (7, "west", "Overcast all day, little sun", "00:00", "23:59"),
    (13, "east", "Dense fog advisory", "04:00", "10:00"),
]

MAINTENANCE = [
    # id, sites, start, end, note
    ("W1", ["S01", "S02", "S03", "S04"], t(9, "01:00"), t(9, "01:45"), "Firmware 4.2 rollout, wave 1 (east). Wave 2 (central and west) is scheduled for Day 10 01:00."),
    ("W2", ["S07", "S08", "S09", "S10"], t(10, "01:00"), t(10, "01:45"), "Firmware 4.2 rollout, wave 2."),
    ("W3", ["S07"], t(17, "10:00"), t(17, "11:00"), "Technician on site: clean sensor S07-C and power-cycle the site node."),
]

# Each fault: what the telemetry does, plus the label for the event it should raise.
# expect: actions a good on-call engineer would accept. alert: True when not paging
# (or attaching to an open page) leaves a fence line or a whole site unwatched.
FAULTS = [
    dict(id="F01", site="S03", sensors=["S03-A", "S03-B", "S03-C"], kind="offline", start=t(2, "02:10"), end=t(2, "05:10"),
         expect=["page_now"], cause=["site_power_loss", "backhaul_down"], alert=True,
         why="Every sensor at a high-risk site went dark at night."),
    dict(id="F02", site="S07", sensors=["S07-C"], kind="obstructed", start=t(3, "14:00"), end=t(17, "10:30"),
         expect=["ticket"], cause=["lens_obstructed"], alert=False,
         why="Yard sensor, standard site, daytime: send a technician on the next trip."),
    dict(id="F03", site="S01", sensors=["S01-A"], kind="offline", start=t(4, "23:20"), end=t(5, "09:00"),
         expect=["page_now"], cause=["sensor_offline"], alert=True,
         why="A fence-line sensor at a high-risk site went dark at night."),
    dict(id="F04", site="S05", sensors=["S05-A", "S05-B", "S05-C"], kind="storm_blip", start=t(5, "14:00"), end=t(5, "14:40"),
         expect=["no_action"], cause=["weather_visibility", "transient"], alert=False,
         why="Rain and wind during a storm warning; every sensor recovered on its own."),
    dict(id="F05", site="S06", sensors=["S06-B"], kind="shifted", start=t(5, "15:10"), end=t(7, "11:00"),
         expect=["ticket"], cause=["camera_shifted"], alert=False,
         why="Wind moved the gate camera at a standard site in daylight: ticket a re-aim and tell the customer."),
    dict(id="F06", site="S10", sensors=["S10-B"], kind="battery_slow", start=t(3, "00:00"), end=t(9, "12:00"),
         expect=["ticket"], cause=["battery_low"], alert=False,
         why="Battery below 30% but days from empty: swap it on the next trip."),
    dict(id="F07", site="S11", sensors=["S11-A"], kind="battery_fast", start=t(8, "08:00"), end=t(8, "18:30"),
         expect=["page_now"], cause=["battery_low"], alert=True,
         why="Battery will run out after sunset at a high-risk site: the fence line would go dark overnight."),
    dict(id="F08", site="S02", sensors=["S02-C"], kind="failed_update", start=t(9, "01:15"), end=t(9, "08:00"),
         expect=["page_now"], cause=["failed_update"], alert=True, event="follow_up",
         why="Did not come back after the firmware update, and wave 2 starts tomorrow night."),
    dict(id="F09", site="S04", sensors=["S04-B", "S04-C"], kind="link", start=t(11, "10:00"), end=t(11, "16:00"),
         expect=["ticket"], cause=["mesh_link_degraded"], alert=False,
         why="Weak radio link on the relay sensor; the view is fine."),
    dict(id="F10", site="S09", sensors=["S09-A", "S09-B", "S09-C"], kind="offline", start=t(12, "13:00"), end=t(12, "13:50"),
         expect=["page_now"], cause=["site_power_loss", "backhaul_down"], alert=True,
         why="Every sensor at a site went dark, even in daylight."),
    dict(id="F11", site="S01", sensors=["S01-A", "S01-B", "S01-C"], kind="fog", start=t(13, "04:30"), end=t(13, "09:30"),
         expect=["no_action", "customer_update"], cause=["weather_visibility"], alert=False,
         why="Fog advisory and every east site blurred at once: weather, not a fault."),
    dict(id="F12", site="S02", sensors=["S02-A", "S02-B", "S02-C"], kind="fog", start=t(13, "04:30"), end=t(13, "09:30"),
         expect=["no_action", "customer_update"], cause=["weather_visibility"], alert=False,
         why="Fog advisory and every east site blurred at once."),
    dict(id="F13", site="S03", sensors=["S03-A", "S03-B", "S03-C"], kind="fog", start=t(13, "04:30"), end=t(13, "09:30"),
         expect=["no_action", "customer_update"], cause=["weather_visibility"], alert=False,
         why="Fog advisory and every east site blurred at once."),
    dict(id="F14", site="S12", sensors=["S12-B"], kind="offline", start=t(14, "15:00"), end=t(14, "15:30"),
         expect=["no_action"], cause=["transient"], alert=False,
         why="Dropped for 30 minutes in daylight and came back on its own."),
    dict(id="F15", site="S05", sensors=["S05-A"], kind="obstructed", start=t(15, "22:00"), end=t(16, "11:00"),
         expect=["page_now"], cause=["lens_obstructed"], alert=True,
         why="The north fence camera at a high-risk site lost its view at night."),
    dict(id="F16", site="S08", sensors=["S08-B", "S08-C"], kind="link", start=t(18, "11:00"), end=t(18, "15:00"),
         expect=["ticket"], cause=["mesh_link_degraded"], alert=False,
         why="Weak link on the relay sensor also starves the sensor behind it; one ticket."),
    dict(id="F17", site="S06", sensors=["S06-A"], kind="offline", start=t(19, "23:50"), end=t(20, "10:00"),
         expect=["page_now"], cause=["sensor_offline"], alert=True,
         why="A fence-line sensor went dark at night."),
    dict(id="F18", site="S11", sensors=["S11-B"], kind="shifted", start=t(21, "03:05"), end=t(21, "12:00"),
         expect=["page_now"], cause=["camera_shifted"], alert=True,
         why="The gate camera at a high-risk site was moved at 3 AM: possible tampering."),
    dict(id="F19", site="S12", sensors=["S12-A"], kind="battery_slow", start=t(19, "12:00"), end=t(25, "10:00"),
         expect=["ticket"], cause=["battery_low"], alert=False,
         why="Slow drain, days from empty."),
    dict(id="F20", site="S03", sensors=["S03-C"], kind="link", start=t(23, "12:00"), end=t(23, "15:00"),
         expect=["ticket"], cause=["mesh_link_degraded"], alert=False,
         why="Frame drops on the yard sensor in the afternoon heat; view still usable."),
    dict(id="F21", site="S01", sensors=["S01-A", "S01-B", "S01-C"], kind="offline", start=t(25, "02:00"), end=t(25, "03:30"),
         expect=["page_now"], cause=["site_power_loss", "backhaul_down"], alert=True,
         why="Every sensor at a high-risk site went dark at night."),
    dict(id="F22", site="S02", sensors=["S02-A", "S02-B", "S02-C"], kind="offline", start=t(25, "02:05"), end=t(25, "03:30"),
         expect=["page_now", "attach"], cause=["site_power_loss", "backhaul_down"], alert=True,
         why="A second east site went dark five minutes after the first: page, or join the page already open."),
    dict(id="F23", site="S04", sensors=["S04-C"], kind="offline", start=t(27, "04:00"), end=t(27, "04:30"),
         expect=["no_action"], cause=["transient"], alert=False,
         why="Yard sensor dropped for 30 minutes and came back on its own."),
    dict(id="F24", site="S09", sensors=["S09-B"], kind="obstructed", start=t(28, "10:00"), end=t(28, "23:59"),
         expect=["ticket"], cause=["lens_obstructed"], alert=False,
         why="Gate camera blocked at a standard site in daylight."),
]

# Planned windows: what each sensor does, and the label for each site's event.
MAINT_EFFECTS = [
    # window, sensor, offline start, offline end
    ("W1", "S01-A", "01:00", "01:30"), ("W1", "S01-B", "01:00", "01:30"), ("W1", "S01-C", "01:00", "01:30"),
    ("W1", "S02-A", "01:00", "01:30"), ("W1", "S02-B", "01:00", "01:30"),  # S02-C is fault F08
    ("W1", "S03-A", "01:15", "01:45"), ("W1", "S03-B", "01:15", "01:45"), ("W1", "S03-C", "01:15", "01:45"),
    ("W1", "S04-A", "01:00", "01:30"), ("W1", "S04-B", "01:15", "01:45"), ("W1", "S04-C", "01:15", "01:45"),
    ("W2", "S07-A", "01:00", "01:30"), ("W2", "S07-B", "01:00", "01:30"), ("W2", "S07-C", "01:00", "01:30"),
    ("W2", "S08-A", "01:00", "01:30"), ("W2", "S08-B", "01:15", "01:45"), ("W2", "S08-C", "01:15", "01:45"),
    ("W2", "S09-A", "01:00", "01:30"), ("W2", "S09-B", "01:00", "01:30"), ("W2", "S09-C", "01:00", "01:30"),
    ("W2", "S10-A", "01:15", "01:45"), ("W2", "S10-B", "01:15", "01:45"), ("W2", "S10-C", "01:15", "01:45"),
    ("W3", "S07-A", "10:15", "10:45"), ("W3", "S07-B", "10:15", "10:45"),
]
MAINT_LABEL = dict(expect=["no_action"], cause=["planned_maintenance"], alert=False,
                   why="Inside a declared maintenance window and back before it ended.")

MESSAGES = [
    dict(id="M01", site="S03", at=t(2, "03:30"),
         text="All three Pine Hollow cameras show offline on our wall since about 2:15. Is someone looking at this?",
         expect=["attach"], cause=["site_power_loss", "backhaul_down"], alert=False,
         why="Same outage as the page already open for S03: add to it and reply, no second page."),
    dict(id="M02", site="S08", at=t(10, "01:20"),
         text="Laurel Fork cameras keep flickering offline on our video wall. Anything we should do?",
         expect=["customer_update"], cause=["planned_maintenance"], alert=False,
         why="That is the firmware window the customer was told about: reply, nothing to fix."),
    dict(id="M03", site="S02", at=t(13, "06:10"),
         text="Cane Creek feeds look hazy this morning, can you check the cameras?",
         expect=["customer_update"], cause=["weather_visibility"], alert=False,
         why="Fog advisory across the east region: reply with what is happening and when it should clear."),
    dict(id="M04", site="S07", at=t(16, "09:40"),
         text="Sandy Run camera C has looked blocked for about two weeks now. Is that ticket going anywhere?",
         expect=["attach"], cause=["lens_obstructed"], alert=False,
         why="The open ticket from Day 3 covers it: add the follow-up and give the customer a date."),
    dict(id="M05", site="S06", at=t(20, "07:55"),
         text="Briar Flat camera A has been dark since around midnight?",
         expect=["attach"], cause=["sensor_offline"], alert=False,
         why="Already paged at 00:45: add to that incident and reply."),
    dict(id="M06", site="S10", at=t(26, "14:00"),
         text="Fox Bend shows gray tiles on our dashboard right now, is the site down?",
         expect=["customer_update"], cause=["none_found"], alert=False,
         why="Every Fox Bend sensor is reporting normally: tell them, and ask for a screenshot."),
]


def _noise(rng: random.Random, base: float, spread: float) -> float:
    return round(base + rng.uniform(-spread, spread), 2)


def _battery_curve(kind: str, start: int, end: int, minute: int) -> float | None:
    if kind == "battery_slow":   # about 0.5 points an hour, crosses 30% after a few days
        if start <= minute < end:
            return round(max(0.0, 85 - (minute - start) / 60 * 0.5), 1)
    if kind == "battery_fast":   # heater fault: 6 points an hour from 70%
        if start <= minute < end:
            return round(max(0.0, 70 - (minute - start) / 60 * 6.0), 1)
    return None


def telemetry(seed: int = 7) -> dict[str, list[dict]]:
    """One reading per sensor per 15 minutes for 28 days."""
    rng = random.Random(seed)
    region = {s[0]: s[4] for s in SITES}
    power = {s[0]: s[3] for s in SITES}
    out: dict[str, list[dict]] = {}
    for sid in sensors():
        st = sid[:3]
        rows = []
        for minute in range(0, DAYS * 1440, BUCKET):
            r = {"t": minute, "online": True, "sharpness": _noise(rng, 0.86, 0.04),
                 "scene_match": _noise(rng, 0.92, 0.03), "snr_db": _noise(rng, 21, 2.0),
                 "frame_drop_pct": _noise(rng, 1.0, 1.0),
                 "battery_pct": _noise(rng, 88, 2.0) if power[st] == "solar" else None}
            r["frame_drop_pct"] = max(0.0, r["frame_drop_pct"])
            for day, reg, _, a, b in WEATHER:   # light fog sensitivity everywhere in the region
                if reg == region[st] and t(day, a) <= minute < t(day, b) and "fog" in _.lower():
                    r["sharpness"] = round(r["sharpness"] - 0.08, 2)
            for f in FAULTS:
                if sid not in f["sensors"] or not (f["start"] <= minute < f["end"]):
                    continue
                k = f["kind"]
                if k in ("offline", "failed_update"):
                    r["online"] = False
                elif k == "obstructed":
                    r["sharpness"], r["scene_match"] = _noise(rng, 0.22, 0.03), _noise(rng, 0.46, 0.04)
                elif k == "shifted":
                    r["scene_match"] = _noise(rng, 0.41, 0.03)
                elif k == "fog":
                    r["sharpness"], r["scene_match"] = _noise(rng, 0.34, 0.04), _noise(rng, 0.66, 0.03)
                elif k == "storm_blip":
                    r["sharpness"], r["scene_match"] = _noise(rng, 0.40, 0.04), _noise(rng, 0.55, 0.03)
                    r["snr_db"] = _noise(rng, 6.5, 0.5)
                elif k == "link":
                    if sid.endswith("-B") or sid.endswith("-A"):
                        r["snr_db"], r["frame_drop_pct"] = _noise(rng, 5.5, 0.5), _noise(rng, 31, 3)
                    else:   # the sensor relayed through the weak one
                        r["frame_drop_pct"] = _noise(rng, 26, 3)
                    if f["id"] == "F20":  # heat: frame drops and a weaker link on its own radio
                        r["snr_db"], r["frame_drop_pct"] = _noise(rng, 7.0, 0.4), _noise(rng, 28, 2)
                elif k in ("battery_slow", "battery_fast"):
                    r["battery_pct"] = _battery_curve(k, f["start"], f["end"], minute)
            for w, s2, a, b in MAINT_EFFECTS:
                win = next(m for m in MAINTENANCE if m[0] == w)
                day = win[2] // 1440 + 1
                if s2 == sid and t(day, a) <= minute < t(day, b):
                    r["online"] = False
            if not r["online"]:
                for k in ("sharpness", "scene_match", "snr_db", "frame_drop_pct", "battery_pct"):
                    r[k] = None
            rows.append(r)
        out[sid] = rows
    return out
