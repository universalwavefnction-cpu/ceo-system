"""Each intent's map in the status file: its stages drawn up front, each where it stands by the plans it names, filed,
drafted or only planned; and each order of the wave its plan and when it merged. Real ticks, git and door."""
import json, time, unittest
from datetime import datetime, timezone
import ceo
from test_ceo import order_text
from test_door import DoorCase
from test_tick import TickCase
BUILD = """# Ship the shop

Outcome: the shop takes payments. The map below is drawn once; the kernel moves its markers.

## Map
- a line before the first stage names nothing

### Foundations
- plans/one.md — The cart and the payment.
  - The cart
  - the 002-pay


### Checkout
Prose under a stage names nothing.
- plans/two.md
- design studio — publishes the launch pieces
  - A department lists no order

### Ahead
- plans/three.md — Drafted only.
  - The receipt is mailed
  - The refund is booked
 - One space is no indent, nor are three
- plans/four.md — Only planned.

### Later

## Limits
- no department lives here
### Nor a stage
"""
def files(repo):
    return {path: path.read_bytes() for path in repo.rglob("*") if path.is_file()}
def blank(plan, title, stands, needs=0):
    return dict(plan=plan, title=title, orders=needs, landed=0, cut=0, building=0, merged_at=None, stands=stands)
def row(slug, state, plan, title=None, merged_at=None, behind=0):  # every landed row here landed by its merge on main
    return dict(number=slug[:3], title=title or f"The {slug}", state=state, plan=plan, merged_at=merged_at,
                **({"how": "merged"} if state == "landed" else {} if state == "cut" or behind is None else {"behind": behind}))
def unfiled(plan, *needs):
    return [dict(number=None, title=need, state="not filed", plan=plan, merged_at=None) for need in needs]
def stage(title, plans=(), state="ahead", orders=()):
    """A stage as the status file says it; an unkeyed Map's proof lines have no rows."""
    return dict(title=title, plans=list(plans), state=state, orders=list(orders), proof=[])
class Board:
    def board(self):
        """The real `ceo.py board --name`, which writes nothing in the project."""
        before, out = files(self.repo), self.tmp / "shop.json"
        done = self.ceo("board", "--name", "shop", "--host", "here", "--out", str(out))
        self.assertEqual((done.returncode, done.stdout), (0, ""), done.stderr)
        self.assertEqual(files(self.repo), before, "the board wrote in the project")
        return json.loads(out.read_text())
class Map(DoorCase, Board):
    def merge(self, *slugs):
        """Real ticks until the door merged each of slugs; each merge commit's time, as the status file says it."""
        work = ("--worker", self.model("own"), "--reviewer", self.model("clean"))
        for slug in slugs:
            self.tick_while(lambda: "cleared" in ceo.read_json(self.run_dir(slug) / "result.json"), slug, *work)
        self.wait_for(lambda: not ceo.agents(self.repo), "every agent of the project ended")  # none writes after
        # "cleared" does not mean fetched: the door makes and pushes each merge commit in its own clone of origin, and a
        # tick's fetch can run before that push lands, so this folder may not hold the commit yet. Fetch it as a tick does.
        self.git("fetch", "-q", "origin", "+refs/heads/main:refs/remotes/origin/main")
        stamps = [int(self.git("show", "-s", "--format=%ct", self.read(slug)["merged"])) for slug in slugs]
        self.assertTrue(all(self.began <= stamp <= time.time() + 1 for stamp in stamps), "no merge time of this run")
        return [datetime.fromtimestamp(stamp, timezone.utc).isoformat() for stamp in stamps]
    def test_a_signed_intents_map_shows_every_stage_where_it_stands_and_each_order_its_plan_and_merge(self):
        self.began = int(time.time())
        self.gate()
        for slug in ("001-cart", "002-pay", "003-checkout"):
            (self.repo / "orders" / f"{slug}.md").write_text(order_text(f"test -f {slug}.txt", title=f"The {slug}"))
        (self.repo / "plans").mkdir()
        (self.repo / "plans" / "one.md").write_text("# Cart and payment\n- orders/001-cart.md — The cart.\n"
                                                    "- orders/002-pay.md — The payment.\n")
        (self.repo / "plans" / "two.md").write_text("# Checkout\n- orders/003-checkout.md — The checkout.\n")
        self.commit_all("three orders and their two plans")
        cart, pay, checkout = self.merge("001-cart", "002-pay", "003-checkout")
        # The intents, signed after: one drawn as four stages, a closed one, one with no map; the next order filed.
        for path, text in (("intents/build.md", BUILD), ("intents/plain.md", "# A plain intent\n\nOutcome: x.\n"),
                           ("intents/old.md", "# The old intent\n\n## Map\n### Long done\n- plans/one.md\n"),
                           ("intents/old.closed", "Its proof is met.\n"), ("drafts/plans/three.md", "# Three\n"),
                           ("orders/004-receipt.md", order_text("test -f 004-receipt.txt", title="The receipt"))):
            (self.repo / path).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / path).write_text(text)
        with open(self.repo / "plans" / "two.md", "a") as plan:
            plan.write("- orders/004-receipt.md — The receipt.\n")
        self.commit_all("the intents, a drafted plan and the next order")
        one = dict(plan="plans/one.md", title="Cart and payment", orders=2, landed=2, cut=0, building=0,
                   merged_at=max(cart, pay), stands="filed")
        two = dict(plan="plans/two.md", title="Checkout", orders=2, landed=1, cut=0, building=0, merged_at=checkout,
                   stands="filed")
        later = [stage("Ahead", [blank("plans/three.md", "Drafted only.", "drafted", 2),
                                 blank("plans/four.md", "Only planned.", "planned")],
                       orders=unfiled("plans/three.md", "The receipt is mailed", "The refund is booked")), stage("Later")]
        first = [row("001-cart", "landed", "plans/one.md", merged_at=cart),
                 row("002-pay", "landed", "plans/one.md", merged_at=pay)]
        second = [row("003-checkout", "landed", "plans/two.md", merged_at=checkout),
                  row("004-receipt", "queued", "plans/two.md", "The receipt")]
        found = self.board()
        self.assertEqual(found["maps"], [
            dict(intent="intents/build.md", title="Ship the shop", open=True, stages=[
                stage("Foundations", [one], state="done", orders=first),
                stage("Checkout", [two], "running", orders=second), *later]),
            dict(intent="intents/plain.md", title="A plain intent", open=True, stages=[]),
            dict(intent="intents/old.md", title="The old intent", open=False, closed="by hand",
                 stages=[stage("Long done", [one], state="done", orders=first)])])
        # The stage that finished stays on the map, though its plan has left the wave.
        self.assertEqual([plan["plan"] for plan in found["wave"]["plans"]], ["plans/two.md"])
        self.assertEqual([(one["number"], one["plan"], one["merged"], one["merged_at"])
                          for one in found["wave"]["orders"]],
                         [("003", "plans/two.md", True, checkout), ("004", "plans/two.md", False, None)])
        self.assertEqual({one["plan"]: one["merged_at"] for one in found["wave"]["every"]},
                         {"plans/one.md": max(cart, pay), "plans/two.md": checkout})
        # Its last order merges: the stage is done, when that order merged. What main lacks is on no map.
        [receipt] = self.merge("004-receipt")
        (self.repo / "intents" / "unsigned.md").write_text("# Unsigned\n\n## Map\n### Never\n")
        (self.repo / "intents" / "local.md").write_text("# Not on origin\n\n## Map\n### Never\n")
        self.git("add", "intents/local.md")
        self.git("commit", "-qm", "an intent origin's main does not hold")
        found = self.board()
        two.update(landed=2, merged_at=receipt)
        second[1] = row("004-receipt", "landed", "plans/two.md", "The receipt", receipt)  # each row carries its merge's time
        self.assertEqual(found["maps"][0]["stages"][1],
                         stage("Checkout", [two], "done", second))
        self.assertEqual([one["intent"] for one in found["maps"]],
                         ["intents/build.md", "intents/plain.md", "intents/old.md"])
        self.assertEqual([(one["number"], one["merged_at"]) for one in found["wave"]["orders"]],
                         [("003", checkout), ("004", receipt)])
class Edges(TickCase, Board):
    def commit(self, message, **written):
        for path, text in written.items():
            (self.repo / path).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / path).write_text(text)
        self.git("add", "-A")
        self.git("commit", "-qm", message)
    def test_a_malformed_signed_plan_keeps_its_unbuilt_order_on_the_map_but_cannot_start_it(self):
        self.commit("a landed plan and a malformed pending plan", **{
            "orders/001-landed.md": order_text("test -f first", title="Landed"),
            "orders/002-pending.md": order_text("test -f second", title="Pending"),
            "plans/first.md": "# First\n- orders/001-landed.md\n",
            "plans/next.md": "# Next\n- orders/002-pending.md after 001,\n",
            "intents/delivery.md": "# Delivery\n\n## Map\n### First\n- plans/first.md\n### Next\n- plans/next.md\n"})
        folder = self.run_dir("001-landed")
        folder.mkdir(parents=True)
        (folder / "result.json").write_text(json.dumps(dict(
            order="orders/001-landed.md", state="done", merged=self.git("rev-parse", "HEAD"))))
        snapshot = ceo.plan_snapshot(self.repo)
        self.assertIn("error", snapshot["plans"]["plans/next.md"])
        decision = ceo.decide_plans(snapshot)
        self.assertEqual((decision["start"], decision["alone"]), ([], []))
        found = self.board()
        first, pending = found["maps"][0]["stages"]
        self.assertEqual([(one["number"], one["state"]) for one in first["orders"]], [("001", "landed")])
        self.assertEqual(pending["orders"], [row("002-pending", "queued", "plans/next.md", "Pending", behind=None)])  # its plan says nothing readable
        self.assertEqual((pending["plans"][0]["orders"], pending["plans"][0]["landed"], pending["state"]),
                         (1, 0, "running"))
        self.assertEqual(found["on_top"], [], "the malformed plan's order escaped its signed map")
        self.assertFalse(self.run_dir("002-pending").exists())
    def test_a_cut_plan_settles_a_broken_one_runs_and_a_stage_with_a_plan_unfiled_is_ahead(self):
        self.commit("start")
        self.assertEqual(self.board()["maps"], [], "a project with no intent has a map")
        edge = ("Outcome: no title line.\n\n## Map\n### All cut\n- plans/cut.md\n  - Gone\n"
                "### Broken\n- plans/broken.md\n  - Filed, though it lists nothing\n### Stuck\n- plans/stuck.md\n"
                "### Half\n- plans/cut.md\n- plans/next.md — Drafted.\n  - The first need\n  - The second need\n"
                "- plans/none.md\n- writers\n  - A department needs no order\n\n## Mapping\n### No\n  - Nor a map\n")
        self.commit("an order cut, two plans, an intent", **{
            "orders/001-gone.md": order_text("test -f built", title="Gone"), "orders/001-gone.cut": "cut\n",
            "orders/002-stuck.md": order_text("test -f built", title="Stuck"),
            "plans/stuck.md": "# Stuck\n- orders/002-stuck.md\n",
            "plans/cut.md": "# Cut through\n- orders/001-gone.md — Gone.\n", "intents/edge.md": edge,
            "plans/broken.md": "# Broken\n- no order\n", "intents/sub/deep.md": "# In a folder\n\n## Map\n### Never\n"})
        self.idle_tick()  # a real pass over the plans and the intents; with no login, nothing starts
        self.assertEqual(self.board()["maps"][0]["stages"][2]["orders"],
                         [row("002-stuck", "queued", "plans/stuck.md", "Stuck")])
        (self.repo / ".ceo" / "stalls").mkdir(parents=True, exist_ok=True)
        (self.repo / ".ceo" / "stalls" / "002-stuck.json").write_text("{}\n")  # stalled: held, not queued
        (self.repo / "drafts" / "plans").mkdir(parents=True)
        (self.repo / "drafts" / "plans" / "next.md").write_text("# Next\n")
        self.git("checkout", "-qb", "side")
        self.commit("an intent off main", **{"intents/side.md": "# Off main\n\n## Map\n### Never\n"})
        cut = dict(plan="plans/cut.md", title="Cut through", orders=1, landed=0, cut=1, building=0, merged_at=None,
                   stands="filed")
        broken = blank("plans/broken.md", "broken", "filed", 1)  # a plan that cannot be read lists no order
        stuck = dict(blank("plans/stuck.md", "Stuck", "filed"), orders=1)
        gone = [row("001-gone", "cut", "plans/cut.md", "Gone")]
        self.assertEqual(self.board()["maps"], [dict(intent="intents/edge.md", title="edge", open=True, stages=[
            stage("All cut", [cut], state="done", orders=gone),
            stage("Broken", [broken], state="running", orders=unfiled("plans/broken.md", "Filed, though it lists nothing")),
            stage("Stuck", [stuck], state="running", orders=[row("002-stuck", "held", "plans/stuck.md", "Stuck")]),
            stage("Half", [cut, blank("plans/next.md", "Drafted.", "drafted", 2), blank("plans/none.md", "", "planned")],
                  orders=gone + unfiled("plans/next.md", "The first need", "The second need"))])])
class Behind(TickCase, Board):
    """`behind` of each row still to land: how many pieces must land one after another before it can start."""
    def file(self, plans, orders, **more):
        """Orders by slug, each with its header lines, their plans by name, and an intent whose Map names every plan."""
        self.commit("filed", **{f"orders/{slug}.md": order_text("test -f built", title=slug).replace("\n## Goal", f"\n{head}\n\n## Goal", 1) for slug, head in orders.items()},
                    **{f"plans/{name}.md": f"# {name}\n{lines}" for name, lines in plans.items()}, **more,
                    **{"intents/all.md": "# All\n\n## Map\n### All\n" + "".join(f"- plans/{name}.md\n" for name in plans)})
    commit = Edges.commit
    def land(self, slug, merged=None):
        self.run_dir(slug).mkdir(parents=True, exist_ok=True)
        (self.run_dir(slug) / "result.json").write_text(json.dumps(dict(
            order=f"orders/{slug}.md", state="done", merged=merged or self.git("rev-parse", "HEAD"))))
    def behind(self):
        [stage] = self.board()["maps"][0]["stages"]
        return {one["number"]: one.get("behind", "none") for one in stage["orders"]}
    CHAIN = {"first": "- orders/001-a.md\n", "next": "- orders/002-b.md after 001\n- orders/003-c.md after 002\n"
             "- orders/004-d.md after 001, 003\n- orders/005-free.md\n"}
    def chain(self):
        self.file(self.CHAIN, dict.fromkeys(("001-a", "002-b", "003-c", "004-d", "005-free"), ""))
    def test_a_chain_through_two_plans_counts_down_as_a_join_lands_its_first(self):
        self.chain()
        self.assertEqual(self.behind(), {"001": 0, "002": 1, "003": 2, "004": 3, "005": 0})
        self.commit("a join", **{"orders/001-join-abc1234.md": "# a: joined\n\nORDER: 001\nROUND: 2\nREPLACES: orders/001-a.md\n\n"
                                 + order_text("test -f built", title="")[1:]})
        self.assertEqual(self.behind(), {"001": 0, "002": 1, "003": 2, "004": 3, "005": 0}, "a join filed is another piece")
        self.land("001-join-abc1234")
        self.assertEqual(self.behind(), {"001": "none", "002": 0, "003": 1, "004": 2, "005": 0})
    def test_a_piece_landed_out_of_turn_adds_nothing_and_hides_nothing_and_only_main_holds_what_landed(self):
        self.chain()
        self.land("003-c")
        self.assertEqual(self.behind(), {"001": 0, "002": 1, "003": "none", "004": 2, "005": 0})
        self.land("002-b", self.git("commit-tree", "HEAD^{tree}", "-m", "elsewhere"))
        self.assertEqual(self.behind(), {"001": 0, "002": 1, "003": "none", "004": 2, "005": 0}, "a merge off main counts as landed")
        (self.repo / ".ceo" / "landed-by-hand").mkdir(parents=True)
        (self.repo / ".ceo" / "landed-by-hand" / "001-a").write_text("")
        self.assertEqual(self.behind(), {"001": "none", "002": 0, "003": "none", "004": 1, "005": 0})
    def test_a_cut_piece_holds_what_waits_for_it_and_has_no_number(self):
        self.chain()
        self.commit("a cut", **{"orders/002-b.cut": "Spent.\n"})
        self.assertEqual(self.behind(), {"001": 0, "002": "none", "003": 2, "004": 3, "005": 0})
    def test_a_number_two_orders_share_is_the_one_the_plan_itself_lists(self):
        self.file({"mine": "- orders/001-a.md\n- orders/002-b.md after 001\n", "other": "- orders/001-other.md\n", "far": "- orders/003-c.md after 001\n"},
                  dict.fromkeys(("001-a", "001-other", "002-b", "003-c"), ""))
        self.land("001-a")
        states = ceo.decide_plans(ceo.plan_snapshot(self.repo))["states"]
        self.assertEqual((states["plans/mine.md", "orders/002-b.md"], states["plans/far.md", "orders/003-c.md"]), ("eligible", "waiting for 001"))
        found = self.behind()
        self.assertEqual((found["002"], found["003"]), (0, 1), "the count and the start rule read a shared number differently")
    def test_a_circle_or_a_hole_in_the_plans_leaves_the_board_written_and_no_false_number(self):
        self.file({"round": "- orders/001-a.md after 002\n", "about": "- orders/002-b.md after 001\n", "hole": "- orders/003-c.md after 900\n",
                   "after": "- orders/004-d.md after 001\n", "itself": "- orders/005-old.md\n- orders/006-new.md after 005\n",
                   "missing": "- orders/007-nowhere.md\n- orders/008-e.md after 007\n"},
                  {**dict.fromkeys(("001-a", "002-b", "003-c", "004-d", "005-old", "008-e"), ""), "006-new": "REPLACES: orders/005-old.md"})
        self.assertEqual(self.behind(), {"001": "none", "002": "none", "003": "none", "004": 1, "005": "none", "006": "none", "007": "none", "008": 1})
if __name__ == "__main__":
    unittest.main()
