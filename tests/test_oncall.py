import unittest

from eval import run_eval
from oncall import dashboard, detect, guardrails, notify, rules, world


class Events(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.events = detect.build_events()
        cls.by = {e["id"]: e for e in cls.events}

    def test_forty_labelled_events(self):
        self.assertEqual(len(self.events), 40)
        for e in self.events:
            self.assertTrue(e["label"]["expect"])

    def test_every_fault_and_message_raises_an_event(self):
        sources = {e["label"]["source"] for e in self.events}
        for f in world.FAULTS:
            self.assertIn(f["id"], sources)
        for m in world.MESSAGES:
            self.assertIn(m["id"], sources)

    def test_packets_hold_no_future(self):
        for e in self.events:
            for s in e["packet"].get("symptoms", []):
                day, hhmm = s["detected"].split()[1:]
                self.assertLessEqual(world.t(int(day), hhmm), e["time"])

    def test_packets_hold_no_labels(self):
        for e in self.events:
            text = str(e["packet"])
            self.assertNotIn(e["label"]["why"], text)
            self.assertNotIn("expect", text)

    def test_battery_projection(self):
        r = self.by["E08"]["packet"]["symptoms"][0]["readings"]
        self.assertLess(r["hours_to_empty_at_this_rate"], 6)

    def test_failed_update_follow_up(self):
        f = [e for e in self.events if e["kind"] == "follow_up"]
        self.assertEqual([e["sensors"] for e in f], [["S02-C"]])


class Baselines(unittest.TestCase):
    def test_scores(self):
        events = detect.build_events()
        naive = run_eval.score(events, {e["id"]: rules.naive(e["packet"]) for e in events})
        pol = run_eval.score(events, {e["id"]: rules.rules(e["packet"]) for e in events})
        self.assertEqual(naive["right"], 13)
        self.assertFalse(naive["go"])
        self.assertEqual(pol["right"], 36)
        self.assertEqual(pol["critical"], 0)


class Guardrails(unittest.TestCase):
    def setUp(self):
        self.events = {e["id"]: e for e in detect.build_events()}

    def _d(self, **kw):
        d = {"action": "ticket", "cause": "unknown", "severity": "sev2", "reason": "", "page_summary": None,
             "first_steps": [], "ticket_title": None, "ticket_owner": None, "attach_to": None, "customer_reply": None}
        d.update(kw)
        return d

    def test_dark_site_always_pages(self):
        d, ch = guardrails.apply(self.events["E01"]["packet"], self._d(action="no_action"))
        self.assertEqual(d["action"], "page_now")
        self.assertTrue(ch[0].startswith("G1"))

    def test_unknown_ids_are_replaced(self):
        d, ch = guardrails.apply(self.events["E04"]["packet"],
                                 self._d(action="page_now", page_summary="S09-B offline at S01"))
        self.assertNotIn("S09", d["page_summary"])
        self.assertTrue(any(c.startswith("G3") for c in ch))

    def test_pagerduty_payload(self):
        e = self.events["E04"]
        p = notify.pagerduty(e, self._d(action="page_now", page_summary="S01-A offline", severity="sev1"))
        self.assertEqual(p["event_action"], "trigger")
        self.assertEqual(p["payload"]["severity"], "critical")
        self.assertEqual(p["payload"]["source"], "S01")


class Dashboard(unittest.TestCase):
    def test_four_weeks_twelve_sites(self):
        events = detect.build_events()
        d = dashboard.build(events, {e["id"]: rules.rules(e["packet"]) for e in events})
        self.assertEqual(sorted(d["weeks"]), [1, 2, 3, 4])
        for w in d["weeks"].values():
            self.assertEqual(len(w["sites"]), 12)
        s07 = next(s for s in d["weeks"][2]["sites"] if s["id"] == "S07")
        self.assertLess(s07["usable_view_pct"], 98)


if __name__ == "__main__":
    unittest.main()
