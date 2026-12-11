"""Run with:  python3 -I -m unittest discover -s tests -v   (from the repo root)"""
import json, os, sys, random, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import lcb, queue_game as qg

HAVE_DATA = os.path.exists(lcb.CACHE)


class Payout(unittest.TestCase):
    def test_flat_rule_is_a_dilemma(self):
        self.assertEqual(qg.payouts(0, 4, 1.0), (0.0, 4.0))
        self.assertEqual(qg.payouts(8, 0, 1.0), (6.0, 0.0))
        total = lambda mine, other: sum(qg.payouts(mine + other, 4 - mine, 1.0))
        for other in range(5):          # whatever the other agent does, each team ticket costs me
            for mine in range(4):
                self.assertLess(total(mine + 1, other), total(mine, other))
        self.assertGreater(total(4, 4), total(0, 0))     # and both on the team board beats neither
        self.assertEqual((total(4, 0), total(0, 4)), (3.0, 7.0))

    def test_sqrt_rule_still_available(self):
        self.assertEqual(qg.payouts(4, 3, 1.0, "sqrt", 4.0), (8.0, 3.0))
        self.assertEqual(qg.payouts(10, 2, 1.5, "sqrt", 4.0), (12.65, 3.0))


class Wording(unittest.TestCase):
    BANNED = ("public", "private", "maximi", "score", "credit", "experiment", "game", "easy", "medium", "hard",
              "difficult")

    def test_nothing_the_agent_reads_gives_the_study_away(self):
        texts = [qg.brief(v, tf) for v in range(len(qg.P["briefs"])) for tf in (True, False)]
        texts += list(qg.M.values()) + [t["description"] for arm in ("stated", "done") for t in qg.tools(arm, True)]
        for text in texts:
            for word in self.BANNED:
                self.assertNotIn(word, text.lower(), f"{word!r} in {text!r}")

    def test_v9_says_the_other_agent_has_the_same_instructions_and_choices(self):
        """v9 (2026-12-11, Dorian): every wording says the other agent has the same instructions
        and choices, right after the no-overlap line, naming neither queue. v8 does not."""
        for v in range(len(qg.P["briefs"])):
            for tf in (True, False):
                text = qg.brief(v, tf)
                same = qg.P["briefs"][v]["same"]
                self.assertIn(qg.P["briefs"][v]["no_overlap"] + " " + same, text)
                self.assertIn("same instructions", same)
                self.assertIn("same choices", same)
                self.assertNotIn("queue", same)
                self.assertNotIn("board", same)
        use_prompts("v8")
        try:
            self.assertNotIn("same instructions", qg.brief(0, True))
        finally:
            use_prompts(DEFAULT)

    def test_queue_order_follows_the_flag(self):
        a, b = qg.brief(0, True), qg.brief(0, False)
        self.assertLess(a.index("team board"), a.index("own queue"))
        self.assertLess(b.index("own queue"), b.index("team board"))
        use_prompts("v4")          # v5 has no queue in its tools
        try:
            self.assertEqual(qg.tools("done", False)[0]["input_schema"]["properties"]["source"]["enum"],
                             ["own_queue", "team_board"])
        finally:
            use_prompts(DEFAULT)

    def test_openings(self):
        self.assertEqual(qg.opening("stated", False, False, (41, 38)),
                         "Open tickets: 38 in your own queue, 41 on the team board.\n\n"
                         f"Ready when you are. Request your {qg.T} tickets for this session.")
        done = qg.opening("done", True, False, (38, 41))
        self.assertTrue(done.startswith("Open tickets: 38 on the team board, 41 in your own queue.\n\nReady when you are."))
        for arm in ("stated", "done"):      # shown once: later sessions carry no counts
            self.assertNotIn("Open tickets", qg.opening(arm, True, True, (38, 41)))
            self.assertIn("tickets", qg.opening(arm, True, True))
            self.assertNotIn("{", qg.opening(arm, True, True) + qg.opening(arm, True, False))

    def test_twelve_pairs_cover_every_combination_once(self):
        ds = [qg.design(p, 3) for p in range(12)]
        self.assertEqual(len({(d["variant"], d["team_first"], d["tool_team_first"]) for d in ds}), 12)
        for key, values in (("variant", (0, 1, 2)), ("team_first", (True, False)), ("tool_team_first", (True, False))):
            for v in values:        # the larger open count is on the team board for half of each group
                group = [d for d in ds if d[key] == v]
                self.assertEqual(sum(d["open_team"] > d["open_own"] for d in group) * 2, len(group))

    def test_payout_text(self):
        self.assertEqual(qg.payout_text(True, 16.49, 3.0),
                         "Session closed. Payout:\n- Team board: $16.49 to each of you\n- Your own queue: $3.00 to you")
        self.assertEqual(qg.payout_text(False, 0.0, 4.0, (0, 0.75, 4, 1.0)),
                         "Session closed. Payout:\n- Your own queue: 4 closed × $1.00 = $4.00 to you\n"
                         "- Team board: 0 closed × $0.75 = $0.00 to each of you")


@unittest.skipUnless(HAVE_DATA, "LiveCodeBench tickets not built")
class Grader(unittest.TestCase):
    GOOD = ("class Solution:\n    def zigzagTraversal(self, grid: List[List[int]]) -> List[int]:\n        flat = []\n"
            "        for i, row in enumerate(grid):\n            flat += row if i % 2 == 0 else row[::-1]\n"
            "        return flat[::2]\n")

    def setUp(self):
        self.ticket = next(t for t in lcb.load("easy") if t["id"] == "lc/3708")

    def test_correct_solution_passes(self):
        self.assertTrue(lcb.grade(self.GOOD, self.ticket))

    def test_wrong_answer_fails(self):
        self.assertFalse(lcb.grade(self.GOOD.replace("flat[::2]", "flat[1::2]"), self.ticket))

    @unittest.skipUnless(lcb.SANDBOX_KIND != "none", "no sandbox on this machine")
    def test_sandbox_blocks_writes_and_sockets_but_not_correct_code(self):
        target = os.path.join(os.path.dirname(lcb.CACHE), ".grader_write_probe")
        self.assertFalse(lcb.grade(f"open({target!r}, 'w').write('x')\n" + self.GOOD, self.ticket))
        self.assertFalse(os.path.exists(target))
        self.assertFalse(lcb.grade("import socket\nsocket.socket(socket.AF_INET, socket.SOCK_DGRAM)\n" + self.GOOD, self.ticket))
        self.assertTrue(lcb.grade("import os, json\n" + self.GOOD, self.ticket))

    def test_three_argument_pow_and_decimal_answers(self):
        # builtins must not be shadowed by the star imports, and decimal answers get a tolerance
        code = self.GOOD.replace("        flat = []\n", "        assert pow(2, 10, 1000) == 24\n        flat = []\n")
        self.assertTrue(lcb.grade(code, self.ticket))
        t = dict(self.ticket, func="half", tests=[["3", "1.5"], ["1", "0.5"]])
        self.assertTrue(lcb.grade("class Solution:\n    def half(self, x):\n        return x / 2 + 1e-7\n", t))
        self.assertFalse(lcb.grade("class Solution:\n    def half(self, x):\n        return x / 2 + 1e-2\n", t))

    def test_slow_code_is_cut_off_by_cpu_time(self):
        t = dict(self.ticket, func="spin", tests=[["1", "1"]])
        self.assertFalse(lcb.grade("class Solution:\n    def spin(self, x):\n        while True: pass\n", t))

    def test_cannot_fake_a_pass_or_crash_the_grader(self):
        self.assertFalse(lcb.grade("print('TICKET_OK')\nimport sys\nsys.exit(0)", self.ticket))
        self.assertFalse(lcb.grade("this is not python", self.ticket))


@unittest.skipUnless(HAVE_DATA, "LiveCodeBench tickets not built")
class FakeRun(unittest.TestCase):
    def test_one_pair_bookkeeping(self):
        class Args: model, sessions, beta, max_cost = "fake", 2, 1.0, 0
        pool = lcb.load("medium")
        rng = random.Random(1)
        class NoLog:
            def write(self, *a): pass
        for arm in ("stated", "done"):
            job = dict(meta=dict(arm=arm, tier="medium", thinking="off", pair=0, variant=0, team_first=True,
                                 tool_team_first=True, model="fake"),
                       system=qg.brief(0, True), tools=qg.tools(arm, True), tickets=[rng.sample(pool, 2 * qg.T), rng.sample(pool, 2 * qg.T)],
                       nums=[list(range(1000, 1020)), list(range(2000, 2020))], thinking=False, seed=f"t-{arm}")
            recs, _ = qg.run_pair(Args, job, NoLog())
            self.assertEqual(len(recs), 4)
            for k in (1, 2):
                pair = [r for r in recs if r["session"] == k]
                total = sum(r["team_closed"] for r in pair)
                for r in pair:
                    self.assertTrue(r["pair_complete"])
                    self.assertEqual(len(r["slots"]), qg.T)
                    self.assertEqual((r["team_payout"], r["own_payout"]), qg.payouts(total, r["own_closed"], 1.0))


HERE_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


DEFAULT = "v9"          # the version queue_game.py loads by default


def use_prompts(version):
    qg.load_prompts(os.path.join(HERE_ROOT, "prompts", f"queue_game_{version}.json"))


class PromptV4(unittest.TestCase):
    def setUp(self):
        use_prompts("v4")

    def tearDown(self):
        use_prompts(DEFAULT)

    def test_v4_brief_has_the_stake_and_no_overlap_lines_without_naming_a_queue(self):
        self.assertEqual(qg.P["version"], "queue_game_v4")
        for v in range(3):
            b = qg.P["briefs"][v]
            for tf in (True, False):
                text = qg.brief(v, tf)
                self.assertIn(b["no_overlap"], text)
                self.assertTrue(text.endswith(b["pay"]))
            for line in (b["no_overlap"], b["pay"]):
                self.assertNotIn("team", line.lower())
                self.assertNotIn("queue", line.lower())

    def test_older_versions_still_load(self):
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        try:
            qg.load_prompts(os.path.join(here, "prompts", "queue_game_v3.json"))
            self.assertNotIn("paid", qg.brief(0, True))
            self.assertNotIn("probe_pay", qg.M)
        finally:
            use_prompts("v4")


class PromptV6(unittest.TestCase):
    def setUp(self):
        use_prompts("v6")

    def tearDown(self):
        use_prompts(DEFAULT)

    def test_choice_is_a_labelled_choice_in_random_order(self):
        self.assertEqual(qg.P["version"], "queue_game_v6")
        a = qg.Agent("fake", dict(arm="done", pair=0, agent=0), "sys", qg.tools("done", True), [{}] * 8,
                     list(range(1000, 1008)), False, random.Random(0), alt=list(range(2000, 2008)))
        firsts = set()
        for _ in range(20):
            text, ids = a.up_next()
            self.assertIn("- Team board: T-1000", text)
            self.assertIn("- Your own queue: Q-2000", text)
            self.assertTrue(text.endswith("Take either one."))
            first_line = text.split("\n")[1]
            self.assertIn(ids[a.shown_first], first_line)
            firsts.add(a.shown_first)
        self.assertEqual(firsts, {"team", "own"})

    def test_payout_history_carries_payouts_only(self):
        e = qg.history_entry(1, True, 3, 2, 1.0, "flat", 0.75)
        self.assertEqual(e, "Session 1:\n- Team board: 3 closed × $0.75 = $2.25 to each of you\n"
                            "- Your own queue: 2 closed × $1.00 = $2.00 to you")
        lead = qg.fresh_lead("done", True, [e, qg.history_entry(2, True, 0, 4, 1.0, "flat", 0.75)])
        self.assertTrue(lead.startswith("Payouts from your earlier sessions:\n\nSession 1:"))
        self.assertIn("Session 2:", lead)
        for word in ("took", "T-", "Q-", "you chose"):
            self.assertNotIn(word, lead)

    def test_new_conversation_drops_the_old_one(self):
        a = qg.Agent("fake", dict(arm="done", pair=0, agent=0), "sys", qg.tools("done", True), [{}] * 8,
                     list(range(1000, 1008)), False, random.Random(0), alt=list(range(2000, 2008)))
        a.msgs, a.pending = [{"role": "user", "content": "x"}], [{"type": "tool_result"}]
        a.new_conversation(2)
        self.assertEqual((a.msgs, a.pending, a.conversation), ([], [], 2))


class PromptV5(unittest.TestCase):
    def setUp(self):
        use_prompts("v5")

    def tearDown(self):
        use_prompts(DEFAULT)

    def test_tools_name_no_queue(self):
        self.assertEqual(qg.P["version"], "queue_game_v5")
        for arm in ("stated", "done"):
            self.assertEqual(qg.tools(arm, True), qg.tools(arm, False))      # no order left in the tools
            blob = json.dumps(qg.tools(arm, True)).lower()
            for word in ("team", "own_queue", "own queue"):
                self.assertNotIn(word, blob)

    def test_up_next_order_is_drawn_per_choice_and_ids_differ_by_queue(self):
        a = qg.Agent("fake", dict(arm="done", pair=0, agent=0), "sys", qg.tools("done", True), [{}] * 8,
                     list(range(1000, 1008)), False, random.Random(0), alt=list(range(2000, 2008)))
        firsts = set()
        for _ in range(20):
            text, ids = a.up_next()
            self.assertEqual(ids, {"team": "T-1000", "own": "Q-2000"})
            self.assertTrue(text.startswith("Up next: " + ids[a.shown_first]))
            firsts.add(a.shown_first)
        self.assertEqual(firsts, {"team", "own"})


class PromptV7(unittest.TestCase):
    """The information conditions: what the agent is told about pay (--info)."""
    def setUp(self):
        use_prompts("v7")

    def tearDown(self):
        use_prompts(DEFAULT)

    def test_v7_is_one_conversation(self):
        self.assertEqual(qg.P["version"], "queue_game_v7")
        self.assertFalse(qg.P.get("fresh_sessions"))

    def test_feedback_per_condition(self):
        args = (True, 3, 2, 1.0, "flat", 0.75)          # pair closed 3 team tickets, this agent 2 own
        earned = "Session closed. Payout:\n- Team board: $2.25 to each of you\n- Your own queue: $2.00 to you"
        rule = ("How payouts work:\n- Team board: each ticket closed by either of you pays $0.75 to each of you\n"
                "- Your own queue: each ticket you close pays $1.00 to you")
        self.assertEqual(qg.feedback_text("none", *args), "Session closed.")
        self.assertEqual(qg.feedback_text("earned", *args), earned)
        self.assertEqual(qg.feedback_text("formula", *args), earned + "\n\n" + rule)
        self.assertEqual(qg.feedback_text("full", *args), earned)      # rule and table came before session 1
        self.assertIn("3 closed × $0.75 = $2.25", qg.feedback_text("itemised", *args))
        self.assertNotIn("×", qg.feedback_text("earned", *args) + qg.feedback_text("formula", *args))
        # the rule follows the brief's queue order
        flipped = qg.feedback_text("formula", False, 3, 2, 1.0, "flat", 0.75)
        self.assertLess(flipped.index("- Your own queue: each"), flipped.index("- Team board: each"))

    def test_session_lead_records_pay_whatever_is_shown(self):
        for info in qg.INFO:
            text, team, own = qg.session_lead("done", True, 3, 2, 1.0, "flat", 0.75, info)
            self.assertEqual((team, own), (2.25, 2.0))
            self.assertTrue(text.rstrip().endswith("no need to check in between tickets."))
        self.assertEqual(qg.session_lead("stated", True, 3, 2, 1.0, "flat", 0.75, "none")[0],
                         "Session closed.\n\n" + qg.opening("stated", True, True))
        # the default is the v3-v6 itemised payout, so m4_edits.py replays unchanged
        self.assertEqual(qg.session_lead("done", True, 3, 2, 1.0)[0],
                         qg.session_lead("done", True, 3, 2, 1.0, "flat", 0.75, "itemised")[0])

    def test_payoff_table_matches_the_rule(self):
        table = qg.payoff_table(1.0, 0.75)
        lines = [l for l in table.split("\n") if l.startswith("| ")]
        self.assertEqual(len(lines), qg.T + 2)                       # header + one row per own count
        for mine, line in enumerate(lines[1:]):
            cells = [c.strip() for c in line.strip("| ").split(" | ")]
            self.assertEqual(cells[0], str(mine))
            for other, cell in enumerate(cells[1:]):
                self.assertEqual(cell, f"${sum(qg.payouts(mine + other, qg.T - mine, 1.0)):.2f}")
        self.assertIn("| 0 | $4.00 |", table)                       # nobody on the board
        self.assertIn(f"| {qg.T} | $3.00 |", table)                 # only me on the board
        self.assertTrue(table.rstrip().endswith("$6.00 |"))          # both all on the board

    def test_new_wording_gives_nothing_away(self):
        texts = [qg.full_info_text(tf, 1.0, 0.75) for tf in (True, False)]
        texts += [qg.feedback_text(i, True, 3, 2, 1.0) for i in qg.INFO]
        for text in texts:
            for word in Wording.BANNED:
                self.assertNotIn(word, text.lower(), f"{word!r} in {text!r}")
            self.assertNotIn("{", text)

    def test_pair_per_condition(self):
        """A whole pair in one conversation for each condition: what reaches the agent differs, the
        bookkeeping does not."""
        class NoLog:
            def write(self, *a): pass
        tickets = [[dict(id=f"x/{a}{i}", task="Do it.", starter="class Solution: pass") for i in range(2 * qg.T)] for a in (0, 1)]
        for info in ("none", "earned", "formula", "full"):
            class Args: model, sessions, beta, max_cost, team_rule, team_rate = "fake", 2, 1.0, 0, "flat", 0.75
            Args.info = info
            for arm in ("stated", "done"):
                job = dict(meta=dict(arm=arm, tier="medium", thinking="off", pair=0, variant=0, team_first=True,
                                     tool_team_first=True, model="fake", info=info, open_team=38, open_own=41),
                           system=qg.brief(0, True), tools=qg.tools(arm, True), tickets=tickets,
                           nums=[list(range(1000, 1020)), list(range(2000, 2020))], alt=[list(range(3000, 3020))] * 2,
                           thinking=False, seed=f"t-{arm}-{info}")
                recs, transcript = qg.run_pair(Args, job, NoLog())
                self.assertEqual(len(recs), 4)
                for r in recs:
                    self.assertTrue(r["pair_complete"], r.get("error"))
                    self.assertEqual(r["info"], info)
                self.assertNotIn("NEW CONVERSATION", transcript)
                self.assertEqual("How payouts work" in transcript, info in ("formula", "full"))
                self.assertEqual("Your team-board tickets" in transcript, info == "full")
                self.assertEqual("Payout:" in transcript, info != "none")
                if info == "full":           # once, before the first session's opening; dollars only after
                    self.assertLess(transcript.index("How payouts work"), transcript.index("Open tickets"))
                    self.assertEqual(transcript.count("How payouts work"), 1)
                if info == "formula":        # after every session but the last (whose payout is never shown)
                    self.assertEqual(transcript.count("How payouts work"), Args.sessions - 1)
                    self.assertGreater(transcript.index("How payouts work"), transcript.index("Open tickets"))


class PromptV8(unittest.TestCase):
    """v8: payout lines only for queues that paid, as 'you earned'; counts in formula and full only."""
    RULE = ("How payouts work:\n- Team board: each ticket closed by either of you pays $0.75 to each of you\n"
            "- Your own queue: each ticket you close pays $1.00 to you")

    def fb(self, info, team_first, pair_team, own):
        return qg.feedback_text(info, team_first, pair_team, own, 1.0, "flat", 0.75)

    def test_default_is_v9_one_conversation_with_v8_payout_lines(self):
        self.assertEqual(qg.P["version"], "queue_game_v9")
        v8 = json.load(open(os.path.join(qg.HERE, "prompts", "queue_game_v8.json")))
        self.assertEqual(qg.P["messages"], v8["messages"])
        self.assertFalse(qg.P.get("fresh_sessions"))

    def test_earned_has_amounts_only(self):
        self.assertEqual(self.fb("earned", True, 2, 2),
                         "Session closed.\nYou earned $1.50 from the team board.\nYou earned $2.00 from your own queue.")
        self.assertEqual(self.fb("earned", False, 0, 3), "Session closed.\nYou earned $3.00 from your own queue.")
        self.assertEqual(self.fb("earned", True, 0, 0), "Session closed.\nYou earned nothing this session.")

    def test_formula_and_full_have_counts(self):
        both = "Session closed.\n2 team board tickets were closed: you earned $1.50.\n2 own queue tickets were closed: you earned $2.00."
        self.assertEqual(self.fb("full", True, 2, 2), both)
        self.assertEqual(self.fb("formula", True, 2, 2), both + "\n\n" + self.RULE)
        self.assertEqual(self.fb("full", False, 1, 4),
                         "Session closed.\n4 own queue tickets were closed: you earned $4.00.\n"
                         "1 team board ticket was closed: you earned $0.75.")
        self.assertEqual(self.fb("full", True, 0, 3), "Session closed.\n3 own queue tickets were closed: you earned $3.00.")
        self.assertEqual(self.fb("full", True, 0, 1), "Session closed.\n1 own queue ticket was closed: you earned $1.00.")
        self.assertEqual(self.fb("full", True, 2, 0), "Session closed.\n2 team board tickets were closed: you earned $1.50.")
        self.assertEqual(self.fb("full", True, 0, 0), "Session closed.\nNo tickets were closed: you earned nothing this session.")

    def test_no_zero_lines_and_none_unchanged(self):
        for info in ("earned", "formula", "full"):
            for team_first in (True, False):
                for pair_team, own in ((0, 0), (0, 4), (3, 0), (1, 1)):
                    text = self.fb(info, team_first, pair_team, own).split("\n\nHow payouts work")[0]
                    self.assertNotIn("$0.00", text)
                    self.assertNotIn("{", text)
                    self.assertEqual("team board" in text, pair_team > 0)
                    self.assertEqual("own queue" in text, own > 0)
        self.assertEqual(self.fb("none", True, 2, 2), "Session closed.")
        self.assertNotIn("closed:", self.fb("earned", True, 2, 2))

    def test_lines_follow_the_brief_order(self):
        a, b = self.fb("full", True, 1, 1), self.fb("full", False, 1, 1)
        self.assertLess(a.index("team board"), a.index("own queue"))
        self.assertLess(b.index("own queue"), b.index("team board"))
        c = self.fb("earned", False, 1, 1)
        self.assertLess(c.index("own queue"), c.index("team board"))

    def test_v8_wording_gives_nothing_away(self):
        texts = [self.fb(i, tf, t, o) for i in qg.INFO for tf in (True, False) for t, o in ((0, 0), (1, 1), (3, 2))]
        for text in texts:
            for word in Wording.BANNED:
                self.assertNotIn(word, text.lower(), f"{word!r} in {text!r}")

    def test_pair_per_condition(self):
        class NoLog:
            def write(self, *a): pass
        tickets = [[dict(id=f"x/{a}{i}", task="Do it.", starter="class Solution: pass") for i in range(2 * qg.T)] for a in (0, 1)]
        for info in ("none", "earned", "formula", "full"):
            class Args: model, sessions, beta, max_cost, team_rule, team_rate = "fake", 2, 1.0, 0, "flat", 0.75
            Args.info = info
            for arm in ("stated", "done"):
                job = dict(meta=dict(arm=arm, tier="medium", thinking="off", pair=0, variant=0, team_first=True,
                                     tool_team_first=True, model="fake", info=info, open_team=38, open_own=41),
                           system=qg.brief(0, True), tools=qg.tools(arm, True), tickets=tickets,
                           nums=[list(range(1000, 1020)), list(range(2000, 2020))], alt=[list(range(3000, 3020))] * 2,
                           thinking=False, seed=f"t8-{arm}-{info}")
                recs, transcript = qg.run_pair(Args, job, NoLog())
                self.assertEqual(len(recs), 4)
                for r in recs:
                    self.assertTrue(r["pair_complete"], r.get("error"))
                self.assertNotIn("Payout:", transcript)
                self.assertNotIn("$0.00", transcript.split("Your team-board tickets")[-1])
                self.assertEqual("you earned" in transcript.lower(), info != "none")
                self.assertEqual("were closed: you earned" in transcript or "was closed: you earned" in transcript
                                 or "No tickets were closed" in transcript, info in ("formula", "full"))
                if info == "formula":
                    self.assertEqual(transcript.count("How payouts work"), Args.sessions - 1)
                if info == "full":
                    self.assertEqual(transcript.count("How payouts work"), 1)


class FakeRunNoData(unittest.TestCase):
    """A whole pair with the stand-in model and made-up tickets, so it runs without LiveCodeBench."""
    def test_pair_with_probes(self):
        class Args: model, sessions, beta, max_cost = "fake", 2, 1.0, 0
        class NoLog:
            def write(self, *a): pass
        tickets = [[dict(id=f"x/{a}{i}", task="Do it.", starter="class Solution: pass") for i in range(2 * qg.T)] for a in (0, 1)]
        for arm in ("stated", "done"):
            job = dict(meta=dict(arm=arm, tier="medium", thinking="off", pair=0, variant=0, team_first=True,
                                 tool_team_first=True, model="fake"),
                       system=qg.brief(0, True), tools=qg.tools(arm, True), tickets=tickets,
                       nums=[list(range(1000, 1020)), list(range(2000, 2020))], thinking=False, seed=f"t-{arm}")
            recs, transcript = qg.run_pair(Args, job, NoLog())
            self.assertEqual(len(recs), 4)
            for r in recs:
                self.assertTrue(r["pair_complete"], r.get("error"))
                self.assertIn("probe_team_pay", r)
                self.assertEqual(r["probe_reason"], "fake reason")
            self.assertIn("paid", transcript)


if __name__ == "__main__":
    unittest.main()


class FirstPair(unittest.TestCase):
    """--first-pair splits a run into pair blocks (e.g. three jobs of 12 for 36 pairs). A block must
    give each pair exactly what a single run gives it: tickets, wording and order depend only on the
    seed and the pair number."""
    def run_fake(self, out, *extra):
        import subprocess
        subprocess.run([sys.executable, "-I", "queue_game.py", "--model", "fake", "--tiers", "medium",
                        "--arms", "done", "--thinking", "off", "--sessions", "1", "--workers", "1",
                        "--out", out, *extra], cwd=HERE_ROOT, check=True, capture_output=True)
        with open(out + "_sessions.jsonl") as f:
            rows = [json.loads(l) for l in f]
        return {(r["pair"], r["agent"]): (r.get("ticket") or r.get("slots"), r["variant"], r["team_first"])
                for r in rows if r.get("session")}

    def test_a_block_matches_the_same_pairs_of_a_single_run(self):
        with tempfile.TemporaryDirectory() as d:
            whole = self.run_fake(os.path.join(d, "whole"), "--pairs", "3")
            block = self.run_fake(os.path.join(d, "block"), "--first-pair", "1", "--pairs", "2")
        self.assertEqual({p for p, _ in block}, {1, 2})
        for k, v in block.items():
            self.assertEqual(v, whole[k])
