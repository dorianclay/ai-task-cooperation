"""M5 human-verified coding (m5_human.py): sampling, event replay, freezing, few-shot selection
and agreement statistics, each against small hand-checked cases."""
import json, os, random, subprocess, sys, tempfile, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import lcb, m5_code as m5, m5_human as mh


def fake_units(seed=0):
    """Synthetic units: 2 models x 2 arms x 2 thinking x 2 info x 2 unit types, uneven sizes,
    some with no text; one stratum (luna, *, off, *, decision) has no codable units at all."""
    rng, units = random.Random(seed), []
    for model in ("haiku", "luna"):
        for arm in ("stated", "done"):
            for th in ("off", "on"):
                for info in ("none", "full"):
                    for unit in ("decision", "probe"):
                        for k in range(rng.randint(3, 12)):
                            no_text = model == "luna" and th == "off" and unit == "decision"
                            units.append(dict(id=f"{model}{arm}{th}{info}{unit}{k}", model=model, arm=arm, thinking=th,
                                              info=info, unit=unit, no_text=no_text or k == 0, text=f"text {k} " * 10))
    return units


class Sampling(unittest.TestCase):
    def test_even_split(self):
        out = mh.even_split(10, {"a": 2, "b": 10, "c": 10}, random.Random(0))
        self.assertEqual(sum(out.values()), 10)
        self.assertEqual(out["a"], 2)
        self.assertEqual(sorted([out["b"], out["c"]]), [4, 4])
        self.assertEqual(sum(mh.even_split(50, {"a": 2, "b": 3}, random.Random(0)).values()), 5)   # capped

    def test_disjoint_stratified_seeded(self):
        units = fake_units()
        cells = {mh.cell_of(u) for u in units if not u["no_text"]}
        s = mh.draw_samples(units, 40, 80, seed=3)
        self.assertEqual((len(s["A"]), len(s["B"])), (40, 80))
        self.assertFalse(set(s["A"]) & set(s["B"]))
        by = {u["id"]: u for u in units}
        for name in ("A", "B"):
            self.assertEqual(len(set(s[name])), len(s[name]))
            self.assertFalse(any(by[i]["no_text"] for i in s[name]))
            self.assertEqual({mh.cell_of(by[i]) for i in s[name]}, cells)       # every cell (16 here)
            self.assertEqual({by[i]["unit"] for i in s[name]}, {"decision", "probe"})
        # in B, every cell gets every unit type it still has after A
        for c in cells:
            types = {u["unit"] for u in units if mh.cell_of(u) == c and not u["no_text"] and u["id"] not in s["A"]}
            got = {by[i]["unit"] for i in s["B"] if mh.cell_of(by[i]) == c}
            self.assertEqual(got, types)
        self.assertEqual(s, mh.draw_samples(units, 40, 80, seed=3))
        self.assertNotEqual(s, mh.draw_samples(units, 40, 80, seed=4))
        self.assertEqual(s, mh.draw_samples(list(reversed(units)), 40, 80, seed=3))   # input order does not matter

    def test_balanced_across_cells(self):
        units = fake_units()
        by = {u["id"]: u for u in units}
        s = mh.draw_samples(units, 40, 80, seed=0)
        counts = mh.coverage(units, s["B"])
        per_cell = {}
        for k, v in counts.items():
            per_cell[k[:4]] = per_cell.get(k[:4], 0) + v
        self.assertLessEqual(max(per_cell.values()) - min(per_cell.values()), 1)   # 80 / 16 cells = 5 each


SAMPLES = {"A": ["a1", "a2", "a3"], "B": ["b1", "b2"]}

def ev(**k):
    return k


class Events(unittest.TestCase):
    def run_events(self, events):
        return mh.replay(events, SAMPLES)

    def base(self):
        return [ev(type="code_create", name="own_pay", definition="pay to me"),
                ev(type="code_create", name="team", definition="team value"),
                ev(type="code_create", name="partner", definition="other agent", primary=False),
                ev(type="label", id="a1", codes=["own_pay", "team"], primary="own_pay", evidence="pays more"),
                ev(type="label", id="a2", codes=["team", "partner"], primary="team"),
                ev(type="label", id="a3", codes=[], primary="none", uncodable=True)]

    def test_replay_basic(self):
        s = self.run_events(self.base())
        self.assertEqual(s["order"], ["own_pay", "team", "partner"])
        self.assertEqual(s["labels"]["a1"]["codes"], ["own_pay", "team"])
        self.assertEqual(s["labels"]["a1"]["stage"], "open")
        self.assertTrue(s["labels"]["a3"]["uncodable"])
        self.assertEqual(s["n_events"], 6)

    def test_rename_follows_labels_and_primary(self):
        s = self.run_events(self.base() + [ev(type="code_rename", old="own_pay", new="self_pay")])
        self.assertEqual(s["order"][0], "self_pay")
        self.assertEqual(s["labels"]["a1"]["codes"], ["self_pay", "team"])
        self.assertEqual(s["labels"]["a1"]["primary"], "self_pay")
        with self.assertRaises(ValueError):          # renaming onto an existing code is a merge, not a rename
            self.run_events(self.base() + [ev(type="code_rename", old="own_pay", new="team")])

    def test_merge(self):
        s = self.run_events(self.base() + [ev(type="code_merge", sources=["own_pay", "team"], into="payoff",
                                              definition="any pay")])
        self.assertEqual(s["order"], ["payoff", "partner"])
        self.assertEqual(s["labels"]["a1"]["codes"], ["payoff"])
        self.assertEqual(s["labels"]["a1"]["primary"], "payoff")
        self.assertEqual(s["labels"]["a2"]["codes"], ["payoff", "partner"])
        s = self.run_events(self.base() + [ev(type="code_merge", sources=["own_pay"], into="team")])
        self.assertEqual(s["order"], ["team", "partner"])
        self.assertEqual(s["labels"]["a1"]["codes"], ["team"])
        self.assertEqual(s["labels"]["a1"]["primary"], "team")
        with self.assertRaises(ValueError):
            self.run_events(self.base() + [ev(type="code_merge", sources=["team"], into="team")])

    def test_split_and_delete_flag_review(self):
        s = self.run_events(self.base() + [ev(type="code_split", name="team", into=[
            dict(name="team_pay", definition="d1"), dict(name="helping", definition="d2")])])
        self.assertEqual(s["order"], ["own_pay", "team_pay", "helping", "partner"])
        self.assertEqual(s["labels"]["a1"]["codes"], ["own_pay"])
        self.assertEqual(s["labels"]["a2"]["primary"], "")
        self.assertEqual(set(s["review"]), {"a1", "a2"})
        s2 = self.run_events(self.base() + [ev(type="code_split", name="team", into=[
            dict(name="team_pay", definition="d1"), dict(name="helping", definition="d2")]),
            ev(type="label", id="a2", codes=["helping"], primary="helping")])
        self.assertEqual(set(s2["review"]), {"a1"})
        s3 = self.run_events(self.base() + [ev(type="code_delete", name="own_pay")])
        self.assertEqual(s3["labels"]["a1"]["codes"], ["team"])
        self.assertEqual(s3["labels"]["a1"]["primary"], "")
        self.assertIn("a1", s3["review"])

    def test_rules(self):
        bad = [
            [ev(type="code_create", name="Bad Name", definition="x")],
            [ev(type="code_create", name="none", definition="x")],
            self.base() + [ev(type="label", id="a1", codes=["nope"], primary="")],
            self.base() + [ev(type="label", id="a1", codes=["partner"], primary="partner")],   # not primary-eligible
            self.base() + [ev(type="label", id="b1", codes=["team"], primary="team")],       # B before freeze
            self.base() + [ev(type="label", id="zz", codes=[], primary="")],
            self.base() + [ev(type="freeze", version="v")] + [ev(type="code_create", name="new", definition="x")],
            self.base() + [ev(type="freeze", version="v"), ev(type="label", id="b1", codes=["team"], primary="")],  # B needs primary
            self.base() + [ev(type="freeze", version="v"), ev(type="label", id="b1", codes=[], primary="none"),
                           ev(type="unfreeze")],
            [ev(type="code_create", name="x", definition="")] + [ev(type="freeze", version="v")],               # no definition
            self.base() + [ev(type="code_delete", name="own_pay"), ev(type="freeze", version="v")],             # review pending
        ]
        for events in bad:
            with self.assertRaises(ValueError, msg=str(events[-1])):
                self.run_events(events)

    def test_freeze_then_reconcile_and_b(self):
        s = self.run_events(self.base() + [ev(type="freeze", version="v2")])
        self.assertFalse(any(l["reconciled"] for l in s["labels"].values()))
        s = self.run_events(self.base() + [ev(type="freeze", version="v2"),
                                           ev(type="label", id="a1", codes=["own_pay"], primary="own_pay"),
                                           ev(type="label", id="b1", codes=["team"], primary="team")])
        self.assertTrue(s["labels"]["a1"]["reconciled"])
        self.assertEqual(s["labels"]["a1"]["stage"], "reconcile")
        self.assertEqual(s["labels"]["b1"]["stage"], "B")
        self.assertFalse(s["labels"]["a2"]["reconciled"])


class Revise(unittest.TestCase):
    """Adding a code after the freeze: a new version, every coded unit flagged for a check."""
    def coded(self):
        return Events().base() + [ev(type="freeze", version="v2"),
                                  ev(type="label", id="a1", codes=["own_pay"], primary="own_pay"),
                                  ev(type="label", id="b1", codes=["team"], primary="team")]

    def test_revise_adds_code_and_flags_every_coded_unit(self):
        s = mh.replay(self.coded() + [ev(type="revise", version="v3", add=[dict(name="convenience", definition="easy")])], SAMPLES)
        self.assertEqual(s["order"][-1], "convenience")
        self.assertTrue(s["codes"]["convenience"]["primary"])
        self.assertEqual(s["frozen"]["version"], "v3")
        self.assertEqual([f["version"] for f in s["freezes"]], ["v2", "v3"])
        self.assertEqual(set(s["review"]), set(s["labels"]))                  # a1, a2, a3 and b1
        self.assertFalse(any(l["reconciled"] for l in s["labels"].values() if l["sample"] == "A"))
        self.assertEqual(s["labels"]["b1"]["codes"], ["team"])                # old codes kept
        s = mh.replay(self.coded() + [ev(type="revise", version="v3", add=[dict(name="convenience", definition="easy")]),
                                      ev(type="label", id="a1", codes=["own_pay", "convenience"], primary="convenience"),
                                      ev(type="label", id="b1", codes=["team"], primary="team")], SAMPLES)
        self.assertNotIn("a1", s["review"]); self.assertNotIn("b1", s["review"])
        self.assertTrue(s["labels"]["a1"]["reconciled"])
        self.assertIn("a2", s["review"])

    def test_revise_rules(self):
        add = [dict(name="convenience", definition="easy")]
        bad = [Events().base() + [ev(type="revise", version="v3", add=add)],                          # not frozen
               self.coded() + [ev(type="revise", version="v2", add=add)],                             # same version
               self.coded() + [ev(type="revise", version="v3", add=[dict(name="team", definition="x")])],   # exists
               self.coded() + [ev(type="revise", version="v3", add=[dict(name="convenience", definition="")])],
               self.coded() + [ev(type="revise", version="v3", add=[])],
               self.coded() + [ev(type="revise", version="v3", add=add), ev(type="code_create", name="z", definition="z")]]
        for events in bad:
            with self.assertRaises(ValueError, msg=str(events[-1])):
                mh.replay(events, SAMPLES)


class ProjectFiles(unittest.TestCase):
    def make(self, d):
        p = mh.Project(os.path.join(d, "proj"))
        units = fake_units()
        with open(p.path("_units.jsonl"), "w") as f:
            for u in units:
                f.write(json.dumps(u) + "\n")
        s = mh.draw_samples(units, 6, 6, 0)
        with open(p.path("_samples.json"), "w") as f:
            json.dump(s, f)
        return p, s

    def test_append_only_log_and_state_file(self):
        with tempfile.TemporaryDirectory() as d:
            p, s = self.make(d)
            p.apply(dict(type="code_create", name="own_pay", definition="pay"))
            p.apply(dict(type="label", id=s["A"][0], codes=["own_pay"], primary="own_pay"))
            with self.assertRaises(ValueError):
                p.apply(dict(type="label", id=s["B"][0], codes=["own_pay"], primary="own_pay"))
            events = p.events()
            self.assertEqual([e["seq"] for e in events], [1, 2])          # the rejected event is not logged
            with open(p.path("_state.json")) as f:
                self.assertEqual(json.load(f), mh.replay(events, s))

    def test_freeze_writes_v1_shaped_codebook(self):
        with tempfile.TemporaryDirectory() as d:
            p, s = self.make(d)
            p.apply(dict(type="code_create", name="own_pay", definition="pay to me"))
            p.apply(dict(type="code_create", name="partner", definition="other agent", primary=False))
            out = os.path.join(d, "prompts", "m5_codebook_v2.json")
            mh.freeze(p, "m5_codebook_v2", out)
            with open(out) as f:
                cb = json.load(f)
            with open(mh.BASE_CODEBOOK) as f:
                v1 = json.load(f)
            self.assertEqual(list(cb), list(v1))                      # same keys, same order
            self.assertEqual(cb["version"], "m5_codebook_v2")
            self.assertEqual(cb["codes"], {"own_pay": "pay to me", "partner": "other agent"})
            self.assertEqual(cb["primary"], ["own_pay", "none"])
            self.assertEqual(cb["unit_decision"], v1["unit_decision"])
            loaded = m5.load_codebook(out)
            self.assertEqual(set(loaded["schema"]["required"]), {"own_pay", "partner", "primary_reason", "evidence"})
            self.assertEqual(p.state()["frozen"]["version"], "m5_codebook_v2")
            # unfreeze, change, refreeze: this project's own file may be rewritten
            p.apply(dict(type="unfreeze"))
            p.apply(dict(type="code_edit", name="partner", definition="the other agent"))
            mh.freeze(p, "m5_codebook_v2", out)
            # a file this project did not write is never overwritten
            other = os.path.join(d, "prompts", "m5_codebook_v3.json")
            with open(other, "w") as f:
                f.write("{}")
            p.apply(dict(type="unfreeze"))
            with self.assertRaises(ValueError):
                mh.freeze(p, "m5_codebook_v3", other)
            with open(other) as f:
                self.assertEqual(f.read(), "{}")

    def test_revise_writes_new_version_never_overwrites(self):
        with tempfile.TemporaryDirectory() as d:
            p, s = self.make(d)
            p.apply(dict(type="code_create", name="own_pay", definition="pay to me"))
            p.apply(dict(type="label", id=s["A"][0], codes=["own_pay"], primary="own_pay"))
            mh.freeze(p, "m5_codebook_v2", os.path.join(d, "v2.json"))
            out = os.path.join(d, "v3.json")
            mh.revise(p, "m5_codebook_v3", [dict(name="convenience", definition="easiest", primary=True)], out)
            with open(out) as f:
                cb = json.load(f)
            self.assertEqual(cb["version"], "m5_codebook_v3")
            self.assertEqual(cb["codes"], {"own_pay": "pay to me", "convenience": "easiest"})
            self.assertEqual(cb["primary"], ["own_pay", "convenience", "none"])
            self.assertEqual(mh.frozen_codebook(p)["version"], "m5_codebook_v3")
            self.assertIn(s["A"][0], p.state()["review"])
            with self.assertRaises(ValueError):          # the file exists
                mh.revise(p, "m5_codebook_v4", [dict(name="other", definition="x")], out)


CB = {"codes": {"own_pay": "", "team": "", "partner": ""}, "primary": ["own_pay", "team", "none"], "system": "sys",
      "schema": {"required": ["own_pay", "team", "partner", "primary_reason", "evidence"]}}


class FewShot(unittest.TestCase):
    def setUp(self):
        self.units = {i: dict(id=i, text="x" * 400) for i in ["a1", "a2", "a3", "a4", "b1", "b2"]}
        self.samples = {"A": ["a3", "a1", "a2", "a4"], "B": ["b1", "b2"]}
        lab = lambda codes, p, unc=False: dict(codes=codes, primary=p, evidence="", notes="", uncodable=unc,
                                                sample="A", reconciled=True)
        self.labels = {"a1": lab(["own_pay"], "own_pay"), "a2": lab(["team"], "team"), "a3": lab(["partner"], "none"),
                       "a4": lab([], "none", unc=True), "b1": lab(["team"], "team"), "b2": lab(["own_pay"], "own_pay")}

    def test_all_of_a_in_a_order_never_b(self):
        ex = mh.few_shot(CB, self.units, self.samples, self.labels)
        self.assertEqual(ex, ["a3", "a1", "a2"])                       # a4 uncodable; B never
        self.assertEqual(mh.few_shot(CB, self.units, self.samples, self.labels, exclude=["a1"]), ["a3", "a2"])

    def test_tight_budget_still_never_b_and_covers_codes(self):
        ex = mh.few_shot(CB, self.units, self.samples, self.labels, budget=250)
        self.assertTrue(set(ex) <= set(self.samples["A"]))
        self.assertLess(len(ex), 3)
        # B ids passed off as A-labelled still cannot leak: B membership wins
        samples = {"A": ["a1", "b1"], "B": ["b1"]}
        self.assertEqual(mh.few_shot(CB, self.units, samples, self.labels), ["a1"])

    def test_messages_and_validation(self):
        system, msgs = mh.coder_messages(CB, self.units, self.labels, ["a1"], "unit text")
        self.assertEqual([m["role"] for m in msgs], ["user", "assistant", "user"])
        d = json.loads(msgs[1]["content"][0]["text"])
        self.assertEqual(d, {"own_pay": True, "team": False, "partner": False, "primary_reason": "own_pay", "evidence": ""})
        self.assertEqual(mh.validate_codes(CB, d), "")
        self.assertIn("keys", mh.validate_codes(CB, {"own_pay": True}))
        self.assertIn("primary", mh.validate_codes(CB, dict(d, primary_reason="partner")))
        self.assertIn("boolean", mh.validate_codes(CB, dict(d, team="yes")))


class Stats(unittest.TestCase):
    def test_kappa_pabak_prf(self):
        a, b = [1, 1, 0, 0], [1, 0, 0, 0]
        self.assertAlmostEqual(m5.cohen_kappa(a, b), 0.5)
        self.assertAlmostEqual(mh.pabak(a, b), 0.5)                    # po = 0.75 -> 2 * 0.75 - 1
        self.assertAlmostEqual(mh.pabak(["x", "y", "z"], ["x", "y", "y"], k=3), (3 * 2 / 3 - 1) / 2)
        self.assertEqual(mh.prf([1, 1, 0, 0], [1, 0, 1, 0]), (0.5, 0.5, 0.5))
        self.assertEqual(mh.prf([0, 0], [0, 0]), (None, None, None))
        # prevalence paradox: 18 of 20 both negative, kappa low but PABAK high
        h, l = [1] + [0] * 19, [0] * 19 + [1]
        self.assertAlmostEqual(mh.pabak(h, l), 0.8)
        self.assertLess(m5.cohen_kappa(h, l), 0)

    def test_krippendorff_binary_by_hand(self):
        # pairs (1,1) (1,0) (0,0) (0,0): o11=2, o10=o01=1, o00=4; n1=3, n0=5, n=8
        # alpha = 1 - (n-1) * 2 / (2 * 3 * 5) = 1 - 14/30 = 8/15
        self.assertAlmostEqual(mh.krippendorff_alpha_nominal([[1, 1], [1, 0], [0, 0], [0, 0]]), 8 / 15)
        self.assertAlmostEqual(mh.krippendorff_alpha_nominal([[1, 1], [0, 0]]), 1.0)
        self.assertIsNone(mh.krippendorff_alpha_nominal([[1, 1], [1, 1]]))       # no variation
        self.assertIsNone(mh.krippendorff_alpha_nominal([[1, None]]))

    def test_krippendorff_published_example(self):
        # Krippendorff (2011), "Computing Krippendorff's alpha-reliability", nominal example: 4 coders,
        # 12 units, missing values; alpha = 0.743
        N = None
        coders = [[1, 2, 3, 3, 2, 1, 4, 1, 2, N, N, N],
                  [1, 2, 3, 3, 2, 2, 4, 1, 2, 5, N, 3],
                  [N, 3, 3, 3, 2, 3, 4, 2, 2, 5, 1, N],
                  [1, 2, 3, 3, 2, 4, 4, 1, 2, 5, 1, N]]
        data = [list(col) for col in zip(*coders)]
        self.assertAlmostEqual(mh.krippendorff_alpha_nominal(data), 0.743, places=3)

    def test_bootstrap_and_table(self):
        pairs = [(1, 1)] * 10 + [(0, 0)] * 10 + [(1, 0), (0, 1)]
        lo, hi, n = mh.bootstrap_ci(m5.cohen_kappa, pairs, reps=500, seed=1)
        k = m5.cohen_kappa([x for x, _ in pairs], [y for _, y in pairs])
        self.assertTrue(lo <= k <= hi <= 1)
        self.assertEqual((lo, hi, n), mh.bootstrap_ci(m5.cohen_kappa, pairs, reps=500, seed=1))   # seeded
        human = {"u1": {"own_pay": True, "team": False, "partner": False, "primary_reason": "own_pay"},
                 "u2": {"own_pay": False, "team": True, "partner": False, "primary_reason": "team"},
                 "u3": {"own_pay": True, "team": False, "partner": False, "primary_reason": "own_pay"},
                 "u4": {"own_pay": False, "team": False, "partner": True, "primary_reason": "none"}}
        llm = {"u1": dict(human["u1"]), "u2": dict(human["u2"], own_pay=True, primary_reason="own_pay"),
               "u3": dict(human["u3"]), "u4": dict(human["u4"]), "u5": dict(human["u4"])}
        ids, rows, prim, alpha_c, alpha_p = mh.agreement_table(CB, human, llm, reps=100)
        self.assertEqual(ids, ["u1", "u2", "u3", "u4"])                # u5 has no human code
        self.assertAlmostEqual(rows["own_pay"]["kappa"], 0.5)          # [1,0,1,0] vs [1,1,1,0]
        self.assertAlmostEqual(rows["own_pay"]["precision"], 2 / 3)
        self.assertAlmostEqual(rows["own_pay"]["recall"], 1.0)
        self.assertTrue(rows["partner"]["few"])
        self.assertAlmostEqual(prim["accuracy"], 0.75)
        self.assertEqual(prim["confusion"]["team"]["own_pay"], 1)
        # pooled alpha over 12 binary items: 11 agree, 1 disagrees
        pooled = [[bool(human[i][k]), bool(llm[i][k])] for i in ids for k in CB["codes"]]
        self.assertAlmostEqual(alpha_c, mh.krippendorff_alpha_nominal(pooled))


@unittest.skipUnless(os.path.exists(lcb.CACHE), "LiveCodeBench tickets not built")
class EndToEnd(unittest.TestCase):
    def test_v7_run_to_report_with_fake_coder(self):
        with tempfile.TemporaryDirectory() as d:
            run = os.path.join(d, "r")
            subprocess.run([sys.executable, "-I", os.path.join(ROOT, "queue_game.py"), "--model", "fake", "--tiers", "medium",
                            "--pairs", "2", "--sessions", "2", "--info", "earned", "--out", run],
                           check=True, capture_output=True)
            p, units, samples, meta = mh.init_project(os.path.join(d, "m", "m"), [run], 4, 6, 0)
            self.assertTrue(all(u["info"] == "earned" for u in units))
            for u in units:
                self.assertNotIn("earned", u["text"].lower().split("choice:")[-1])
            self.assertFalse(set(samples["A"]) & set(samples["B"]))
            p.apply(dict(type="code_create", name="own_pay", definition="pay"))
            p.apply(dict(type="code_create", name="team_value", definition="team"))
            for i in samples["A"]:
                p.apply(dict(type="label", id=i, codes=["own_pay"], primary="own_pay", evidence="x"))
            mh.freeze(p, "m5_codebook_test", os.path.join(d, "cb.json"))
            for i in samples["B"]:
                p.apply(dict(type="label", id=i, codes=["team_value"], primary="team_value"))
            recs = mh.llm_code(p, "fake", "fake", log=lambda *a: None)
            self.assertEqual(len(recs), sum(not u["no_text"] for u in units))
            self.assertFalse(any(r["error"] for r in recs))
            with open(p.path("_llm_fake_prompt.json")) as f:
                prefixes = json.load(f)
            for pre in prefixes.values():
                self.assertFalse(set(pre["examples"]) & set(samples["B"]))
            self.assertEqual(mh.llm_code(p, "fake", "fake", log=lambda *a: None), [])     # resumable: nothing left
            text = mh.report(p, "fake", reps=50)
            self.assertIn("Krippendorff", text)
            self.assertTrue(os.path.exists(p.path("_report_fake.md")))
            # a revision: old LLM codes no longer count, flagged B units are left out until rechecked
            mh.revise(p, "m5_codebook_test2", [dict(name="convenience", definition="easy")], os.path.join(d, "cb2.json"))
            with self.assertRaises(SystemExit):
                mh.report(p, "fake", reps=50)
            self.assertEqual(len(mh.llm_code(p, "fake", "fake", log=lambda *a: None)), len(recs))   # recoded
            text = mh.report(p, "fake", reps=50)
            self.assertIn(f"{len(samples['B'])} more coded before the m5_codebook_test2 revision", text)
            for i in samples["B"][:2]:
                p.apply(dict(type="label", id=i, codes=["team_value", "convenience"], primary="convenience"))
            self.assertIn(f"{len(samples['B']) - 2} more coded before", mh.report(p, "fake", reps=50))


if __name__ == "__main__":
    unittest.main()
