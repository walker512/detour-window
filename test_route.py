from pathlib import Path
import random
import subprocess
import sys
import unittest

import route


class Routing(unittest.TestCase):
    def setUp(self):
        self.path = Path(__file__).with_name("demo.json")
        self.packet = route.load(self.path)

    def solve(self, at="10:05", by="10:30", step_free=True, covered=True, dt="2027-05-22"):
        return route.solve(self.packet,"square","gallery",dt,at,by,step_free,covered)

    def test_no_wait_ramp_requires_later_arrival(self):
        out = self.solve()
        self.assertEqual(out["arrival"],"10:19")
        self.assertEqual([step["edge"] for step in out["route"]],["to-ramp","ramp-passage"])
        self.assertEqual(out["route"][0]["wait_minutes"],3)
        self.assertEqual(out["route"][1]["wait_minutes"],0)

    def test_cannot_enter_just_before_closing(self):
        self.assertEqual(self.solve("10:04")["arrival"],"10:10")
        self.assertEqual(self.solve("10:05")["arrival"],"10:19")

    def test_duration_and_deadline(self):
        self.assertEqual(self.solve(by="10:18")["status"],"no-supported-route")
        self.assertEqual(self.solve(by="10:19")["status"],"supported")

    def test_shorter_stairs_only_without_filters_and_unknown_not_used(self):
        self.assertEqual(self.solve(step_free=False,covered=False)["route"][0]["edge"],"stairs")

    def test_date_mismatch(self):
        self.assertEqual(self.solve(dt="2027-05-23")["status"],"snapshot-date-mismatch")

    def test_adjacent_intervals_merge(self):
        self.packet["edges"][1]["windows"] = [["09:00","10:06"],["10:06","10:11"]]
        self.assertEqual(self.solve()["arrival"],"10:11")

    def test_reject_overlapping_intervals(self):
        self.packet["edges"][0]["windows"] = [["09:00","18:00"],["10:00","20:00"]]
        with self.assertRaises(ValueError):
            self.solve()

    def test_against_independent_minute_by_minute_oracle(self):
        rng = random.Random(270522)
        keys = ["a", "b", "c", "d"]
        for _ in range(120):
            nodes = [{"id": key, "wait": rng.choice((True, False))} for key in keys]
            edges = []
            for source in keys:
                for target in keys:
                    if source == target or rng.random() > .45:
                        continue
                    low = rng.randint(0, 7)
                    high = rng.randint(low + 1, 12)
                    edges.append({"id":source+target,"from":source,"to":target,
                                  "minutes":rng.randint(1,4), "access":"step-free",
                                  "shelter":"covered", "status":"verified", "source":"fictional",
                                  "windows":[[route.clock(low),route.clock(high)]]})
            pkt = {"schema":"detour-window/v1","date":"2027-05-22",
                   "nodes":nodes,"edges":edges}
            seen = [{"a"}] + [set() for _ in range(12)]
            can_wait = {n["id"]:n["wait"] for n in nodes}
            expected = None
            for minute, here in enumerate(seen):
                if "d" in here:
                    expected = route.clock(minute)
                    break
                for key in here:
                    if minute < 12 and can_wait[key]:
                        seen[minute + 1].add(key)
                    for e in edges:
                        if e["from"] != key:
                            continue
                        lo, hi = [int(t[-2:]) for t in e["windows"][0]]
                        end = minute + e["minutes"]
                        if lo <= minute and end <= hi:
                            seen[end].add(e["to"])
            answer = route.solve(pkt, "a", "d", "2027-05-22", "00:00", "00:12")
            self.assertEqual(answer.get("arrival"), expected, msg=pkt)

    def test_actual_cli(self):
        exe = Path(route.__file__)
        base = [sys.executable,str(exe),str(self.path),"--date","2027-05-22","--from","square",
                "--to","gallery","--at","10:05","--step-free","--covered","--by"]
        self.assertEqual(subprocess.run(base+["10:18"],capture_output=True).returncode,1)
        self.assertEqual(subprocess.run(base+["10:19"],capture_output=True).returncode,0)
        self.assertEqual(subprocess.run(base+["invalid"],capture_output=True).returncode,2)


if __name__ == "__main__":
    unittest.main()
