# sensor-fleet-oncall

[![tests](https://github.com/pg2342-hub/sensor-fleet-oncall/actions/workflows/ci.yml/badge.svg)](https://github.com/pg2342-hub/sensor-fleet-oncall/actions/workflows/ci.yml)

Demo page: https://pranavgudise.dev/sensor-fleet-oncall/

A pilot of video sensors at remote substations only works if somebody notices when a sensor stops watching. Most problems are not urgent: a blocked yard camera can wait for the next site trip, a firmware window takes sensors offline on purpose, and fog blurs a whole region at once. A few are: a fence-line camera that goes dark at 2 AM at a high-risk site leaves that fence unwatched until someone looks. Paging on every alert wakes people up for all of it; ignoring it misses the few that matter.

This repo is an on-call agent for that job, plus the dashboard a deployment lead would run the pilot from, on a made-up fleet of 12 substations with 3 sensors each over 28 days.

1. **Events.** Telemetry rules (`oncall/detect.py`) turn readings every 15 minutes (online, sharpness, scene match, radio signal, frame drops, battery) into symptoms and group them per site. Each event carries only what was known at decision time: the site and its risk tier, night or day, weather, planned work, what is already open, and for messages from the customer's security operations center (SOC), the message itself.
2. **Agent.** Claude (`oncall/agent.py`) reads each event with the on-call policy (`oncall/policy.py`) and picks one of five actions: page now, open a ticket, attach to something already open, reply to the SOC, or log only. It names the likely cause and drafts the page, first steps, ticket and reply.
3. **Guardrails.** Three rules run after Claude (`oncall/guardrails.py`): a whole site dark always pages, never two pages for one problem, and no site or sensor ID that is not in the event. Every change they make is counted and shown.
4. **Sending.** `oncall/notify.py` builds the PagerDuty Events API v2 trigger (with a dedup key, so a repeat trigger updates the open PagerDuty incident) and a Slack Block Kit message. It posts only when `PAGERDUTY_ROUTING_KEY` or `SLACK_WEBHOOK_URL` is set.
5. **Dashboard.** `oncall/dashboard.py` scores every site every week against the pilot scorecard: usable view, false alarms per sensor, median time to acknowledge, operator agreement with the agent, and missed alerts.

## Eval

40 events: 25 from faults (sites going dark, fence and yard sensors offline, blocked and shifted cameras, weak radio links, fast and slow battery drain, a failed firmware update, and one blocked camera seen again after a reboot), 9 from planned work across 3 windows, and 6 SOC messages. Each has a label: the actions a good on-call engineer would accept, and whether missing it leaves a fence line or a whole site unwatched (a missed alert, which is critical). An attach with nothing open to attach to counts as a missed alert. Every event is decided against the correct history, so one wrong call does not change what later events see.

Gate: at least 38 of 40 right and 0 missed alerts, on every run.

| Setup | Right | Missed alerts | Pages | Gate |
|---|---|---|---|---|
| Page on every alert | 13 of 40 | 0 | 34 (22 at night) | NO-GO |
| Policy as code (`oncall/rules.py`) | 36 of 40 | 0 | 9 | NO-GO |
| Claude + guardrails, 3 runs (`claude-opus-5-5`) | 40 of 40 on every run | 0 | 9 | GO |

The first Claude run got 39 of 40 twice: it paged on fog at one site because SOC messages did not show which other sites in the region had the same symptom, so rule 6 (several sites at once is weather) could not apply. Message events now carry that list with each site's region, the same as new incidents, and the rerun is 40 of 40 on all three runs. The guardrails changed no decisions on these runs.

The hand-coded policy reads telemetry well but cannot read the SOC's messages, so it answers "is someone looking at this?" with a generic reply instead of adding it to the page already open, and it mistakes a camera knocked out of line in a storm for weather because another site in the region has an old open problem.

## Run it

Python 3.10+, standard library only (the `anthropic` package is needed only to refresh the Claude runs).

```
python3 -m eval.run_eval          # score every setup on the 40 events
python3 -m oncall.report E13      # one event: the packet, each decision, the PagerDuty and Slack payloads
python3 -m unittest               # tests
python3 scripts/build_demo.py     # rebuild docs/index.html
```

Claude's decisions (3 runs) are cached in `data/runs/`. The `claude runs` GitHub Action refreshes them with `python3 -m oncall.agent --live --runs 3` (model `claude-opus-5-5`, structured JSON output) and rebuilds the page.

## Layout

```
oncall/world.py       the made-up fleet, faults, planned windows, weather, SOC messages, telemetry
oncall/detect.py      symptoms, grouping, event packets, labels
oncall/policy.py      the on-call policy (shared by the rules and Claude)
oncall/rules.py       two baselines: page on every alert, and the policy as code
oncall/agent.py       Claude agent (prompt, JSON schema, cache)
oncall/guardrails.py  three rules after the agent
oncall/notify.py      PagerDuty Events API v2 and Slack payloads
oncall/dashboard.py   weekly pilot scorecard per site
eval/run_eval.py      scoring and the gate
scripts/build_demo.py, docs/template.html   the demo page
```

## Data

Everything is made up: the substations, sensors, readings, faults, weather, planned work, SOC messages, and the alert-handling numbers on the dashboard (alerts, false alarms, time to acknowledge, agreement), which come from a seeded simulation. Usable view and missed alerts are computed from the simulated telemetry and the agent's decisions. Payload formats follow the public PagerDuty Events API v2 and Slack Block Kit docs. Nothing here describes a real utility, site or vendor system.
