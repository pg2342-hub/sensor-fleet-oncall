"""What a decision sends. Builds the PagerDuty Events API v2 trigger and a Slack message.

Payloads follow the public PagerDuty Events API v2 and Slack Block Kit formats. Nothing is
sent unless PAGERDUTY_ROUTING_KEY or SLACK_WEBHOOK_URL is set; the demo writes them to outbox/.
dedup_key is site plus event ID; a repeat trigger with the same key updates the open PagerDuty
incident instead of opening a new one. Grouping separate events into one incident is the agent's attach action.
"""

from __future__ import annotations

import json
import os
import urllib.request

SEVERITY = {"sev1": "critical", "sev2": "error", "sev3": "warning", "none": "info"}


def pagerduty(event: dict, d: dict) -> dict:
    p = event["packet"]
    return {
        "routing_key": os.environ.get("PAGERDUTY_ROUTING_KEY", "<routing key>"),
        "event_action": "trigger",
        "dedup_key": f"{p['site']['id']}-{event['id']}",
        "payload": {
            "summary": d["page_summary"] or f"{p['site']['id']}: {d['cause']}",
            "source": p["site"]["id"],
            "severity": SEVERITY[d["severity"]],
            "component": ",".join(event["sensors"]) or p["site"]["id"],
            "group": p["site"]["region"],
            "class": d["cause"],
            "custom_details": {"reason": d["reason"], "first_steps": d["first_steps"],
                               "site_name": p["site"]["name"], "risk": p["site"]["risk"],
                               "local_time": p["local_time"]},
        },
    }


def slack(event: dict, d: dict) -> dict:
    p = event["packet"]
    head = {"page_now": "Paged on-call", "ticket": "Ticket opened", "attach": "Added to open item",
            "customer_update": "Reply to SOC", "no_action": "Logged"}[d["action"]]
    lines = [f"*{head}* · {p['site']['id']} {p['site']['name']} · {p['local_time']}", d["reason"]]
    if d.get("first_steps"):
        lines.append("\n".join(f"{i}. {s}" for i, s in enumerate(d["first_steps"], 1)))
    if d.get("customer_reply"):
        lines.append(f"_To SOC:_ {d['customer_reply']}")
    return {"blocks": [{"type": "section", "text": {"type": "mrkdwn", "text": "\n".join(lines)}}]}


def send(event: dict, d: dict) -> list[str]:
    """Sends for real only when the keys are set. Returns what it did."""
    done = []
    if d["action"] == "page_now" and os.environ.get("PAGERDUTY_ROUTING_KEY"):
        _post("https://events.pagerduty.com/v2/enqueue", pagerduty(event, d))
        done.append("pagerduty")
    if os.environ.get("SLACK_WEBHOOK_URL"):
        _post(os.environ["SLACK_WEBHOOK_URL"], slack(event, d))
        done.append("slack")
    return done


def _post(url: str, body: dict) -> None:
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=10).read()
