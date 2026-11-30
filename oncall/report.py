"""Print one event: the packet the agent got and every setup's decision.

    python3 -m oncall.report E01
"""

from __future__ import annotations

import json
import sys

from oncall import agent, detect, guardrails, notify, rules


def main(event_id: str) -> None:
    events = detect.build_events()
    e = next(x for x in events if x["id"] == event_id)
    print(f"{e['id']} {e['kind']} at {e['site']} ({e['packet']['local_time']})")
    print("right call:", " or ".join(e["label"]["expect"]), "-", e["label"]["why"])
    print("\npacket:\n" + json.dumps(e["packet"], indent=1))
    print("\nnaive:", rules.naive(e["packet"])["action"])
    print("policy as code:", rules.rules(e["packet"])["action"])
    dec = agent.decisions(1, events)
    if dec:
        d, changes = guardrails.apply(e["packet"], dec[e["id"]])
        print("claude run 1:", json.dumps(d, indent=1))
        if changes:
            print("guardrails:", changes)
        if d["action"] == "page_now":
            print("\nPagerDuty event:\n" + json.dumps(notify.pagerduty(e, d), indent=1))
        print("\nSlack message:\n" + json.dumps(notify.slack(e, d), indent=1))
    else:
        print("claude: no current cached run")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "E01")
