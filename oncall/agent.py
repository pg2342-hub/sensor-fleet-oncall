"""The on-call agent: Claude reads one event packet and the on-call policy, picks the action,
names the likely cause, and drafts the page, ticket and customer reply.

Live runs need the `anthropic` package and ANTHROPIC_API_KEY; the `claude runs` GitHub Action
does them and commits the results to data/runs/. Everything else reads the cached runs.

    python3 -m oncall.agent --live --runs 3
"""

from __future__ import annotations

import argparse
import concurrent.futures as cf
import hashlib
import json
import os
import time

from oncall import detect
from oncall.policy import ACTIONS, CAUSES, OWNERS, POLICY

MODEL = "claude-opus-5-5"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNS = os.path.join(ROOT, "data", "runs")

SCHEMA = {
    "type": "object",
    "properties": {
        "action": {"type": "string", "enum": ACTIONS},
        "cause": {"type": "string", "enum": CAUSES},
        "severity": {"type": "string", "enum": ["sev1", "sev2", "sev3", "none"]},
        "reason": {"type": "string"},
        "page_summary": {"type": ["string", "null"]},
        "first_steps": {"type": "array", "items": {"type": "string"}},
        "ticket_title": {"type": ["string", "null"]},
        "ticket_owner": {"anyOf": [{"type": "string", "enum": OWNERS}, {"type": "null"}]},
        "attach_to": {"type": ["string", "null"]},
        "customer_reply": {"type": ["string", "null"]},
    },
    "required": ["action", "cause", "severity", "reason", "page_summary", "first_steps", "ticket_title",
                 "ticket_owner", "attach_to", "customer_reply"],
    "additionalProperties": False,
}

SYSTEM = f"""You are the on-call agent for a pilot of video sensors at remote electric substations.
Each turn you get one event as JSON: a new incident from telemetry, a follow-up check, or a message
from the customer's security operations center (SOC). Decide what happens next under this policy.

{POLICY}
Fill the fields this way:
- reason: one or two sentences naming the rule you applied and the facts that decided it.
- page_summary: only for page_now; one line under 160 characters, site ID and sensor IDs first.
- first_steps: for page_now or ticket, two to four short steps for whoever picks it up; otherwise empty.
- ticket_title and ticket_owner: only for ticket.
- attach_to: only for attach; say which open item (its type, site and when it was opened).
- customer_reply: for customer_update and attach after a SOC message, and for a ticket the customer
  should hear about; two or three plain sentences to the SOC. Otherwise null.
Use only facts in the event. Do not invent times, names or causes you cannot see."""


def _key(packet: dict) -> str:
    return hashlib.sha256((SYSTEM + json.dumps(packet, sort_keys=True)).encode()).hexdigest()[:16]


def decide_live(client, packet: dict) -> dict:
    t0 = time.time()
    resp = client.beta.messages.create(
        model=MODEL,
        max_tokens=8000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        system=SYSTEM,
        messages=[{"role": "user", "content": json.dumps(packet, indent=1)}],
        output_config={"effort": "medium", "format": {"type": "json_schema", "schema": SCHEMA}},
    )
    if resp.stop_reason == "refusal":
        raise RuntimeError(f"refused {packet['event_id']}")
    text = next(b.text for b in resp.content if b.type == "text")
    return {"decision": json.loads(text), "model": resp.model, "input_tokens": resp.usage.input_tokens,
            "output_tokens": resp.usage.output_tokens, "seconds": round(time.time() - t0, 1)}


def run_path(run: int) -> str:
    return os.path.join(RUNS, f"claude_run{run}.json")


def load_run(run: int) -> dict | None:
    p = run_path(run)
    if not os.path.exists(p):
        return None
    return json.load(open(p))


def decisions(run: int, events: list[dict]) -> dict[str, dict] | None:
    """Cached decisions for one run, keyed by event ID; None if missing or out of date."""
    d = load_run(run)
    if d is None:
        return None
    out = {}
    for e in events:
        rec = d["events"].get(e["id"])
        if rec is None or rec["key"] != _key(e["packet"]):
            return None
        out[e["id"]] = rec["decision"]
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--runs", type=int, default=3)
    args = ap.parse_args()
    events = detect.build_events()
    if not args.live:
        for r in range(1, args.runs + 1):
            print(f"run {r}:", "cached and current" if decisions(r, events) else "missing or stale")
        return
    import anthropic

    client = anthropic.Anthropic()
    os.makedirs(RUNS, exist_ok=True)
    for r in range(1, args.runs + 1):
        out = {"model_requested": MODEL, "events": {}}
        with cf.ThreadPoolExecutor(max_workers=6) as pool:
            futs = {pool.submit(decide_live, client, e["packet"]): e for e in events}
            for f in cf.as_completed(futs):
                e = futs[f]
                rec = f.result()
                rec["key"] = _key(e["packet"])
                out["events"][e["id"]] = rec
                print(r, e["id"], rec["decision"]["action"], rec["seconds"], "s")
        out["events"] = dict(sorted(out["events"].items()))
        json.dump(out, open(run_path(r), "w"), indent=1)


if __name__ == "__main__":
    main()
