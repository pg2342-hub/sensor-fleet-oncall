"""The on-call policy for the pilot, written once and used by both the rules router and Claude."""

ACTIONS = ["page_now", "ticket", "attach", "customer_update", "no_action"]
CAUSES = ["site_power_loss", "backhaul_down", "sensor_offline", "lens_obstructed", "camera_shifted",
          "battery_low", "mesh_link_degraded", "failed_update", "planned_maintenance",
          "weather_visibility", "transient", "none_found", "unknown"]
OWNERS = ["field_ops", "firmware", "rf", "customer_success"]

POLICY = """On-call policy for the substation sensor pilot.

Actions (pick exactly one):
- page_now: wake the on-call engineer now (PagerDuty). For anything that leaves a fence line or a whole site unwatched.
- ticket: open a ticket for the next business day or the next site trip.
- attach: add this to an item that is already open (listed under open_items_at_site or open_pages_elsewhere_in_region). Never open a second page or ticket for the same problem.
- customer_update: nothing on our side needs work; reply to the customer's security operations center (SOC).
- no_action: log it only.

Rules:
1. Every sensor at a site offline at the same time: page_now, day or night. If another site in the same region went dark minutes earlier and is already paged, attach to that page is also fine.
2. Fence-line sensors (A and B) watch the perimeter. A fence-line sensor that is offline, or has no usable view (sharpness under 0.5 or scene match under 0.6) and is still happening at decision time: page_now if the site is high-risk (any time of day) or if it is night at any site. Otherwise ticket, and tell the customer.
3. Yard sensors (C) do not watch the perimeter: ticket, unless rule 1 or rule 5 applies.
4. Battery: page_now if, at the current rate, the battery empties before sunrise of the next morning and the sensor is a fence-line sensor at a high-risk site or the site has no other power. Otherwise ticket.
5. Planned maintenance: symptoms that started inside a declared window are no_action when you decide, even if a sensor has not come back yet; a separate check runs 30 minutes after the window ends. A sensor still offline at that check 30 minutes after its window ended is a failed update: page_now, because the next wave would repeat it.
6. Weather: when several sites in the same region degrade at once during a weather advisory or storm, it is weather, not a fault: no_action. If the customer asks about it, customer_update.
7. Transient: a sensor that recovered on its own within 45 minutes with nothing else wrong is no_action.
8. Radio link problems (low signal, dropped frames) with a usable view: ticket. Problems on the relay sensor and the sensor behind it are one ticket.
9. Messages from the SOC: if an item for that problem is already open, attach and reply. If it is about planned work, weather, or something telemetry shows is fine, customer_update. If it reports a problem nobody has detected, apply rules 1 to 8.
10. A problem that is already covered by an open item at the site (for example the same sensor again after a reboot) is attach.

Rules 5, 6, 7 and 10 come before rules 2, 3 and 4: a symptom explained by planned work, weather, a quick recovery or an open item is not a new security gap.

Write for an engineer reading a phone at 3 AM: say which site and sensors, what is wrong, what you think caused it, and the first steps. Only use site and sensor IDs that appear in the event. Never promise the customer a time we do not control.
"""
