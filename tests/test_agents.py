"""Acceptance tests for the baselines and our method (baseline plan sections 3-7; spec test scenes)."""
import itertools
import random
import unittest
from dataclasses import fields

from mars_swarm import BuildSlot
from mars_swarm.agents import Mission
from mars_swarm.agents.resilient.coordination import hrw_order, hungarian, partition
from mars_swarm.agents.resilient.earth import EarthStation, make_envelope
from mars_swarm.agents.resilient.records import OBS_BLOCK, OBS_EMPTY, PLACED, EvidenceLog, Rec, key_for, sign
from mars_swarm.harness import Fault, Scenario, metrics_key, run_episode

SMALL = tuple(BuildSlot(x, y) for x in (3, 4) for y in (3, 4))


class MetricTests(unittest.TestCase):
    def test_progress_auc_rewards_finishing_earlier(self):
        from mars_swarm.harness import progress_auc
        fast = [i / 10 for i in range(1, 11)]          # done at tick 10
        slow = [i / 20 for i in range(1, 21)]          # done at tick 20
        self.assertGreater(progress_auc(fast, 100), progress_auc(slow, 100))
        self.assertEqual(progress_auc([1.0], 10), 1.0)
        self.assertEqual(progress_auc([0.5] * 10, 10), 0.5)


class SharedLayerTests(unittest.TestCase):
    def test_policies_never_see_the_environment(self):
        # The red line: the briefing holds only static mission facts.
        names = {f.name for f in fields(Mission)}
        self.assertEqual(names, {"width", "height", "team", "stations", "tasks", "sense_radius", "seed",
                                 "max_message_bytes"})

    def test_r0_single_rover_completes(self):
        r = run_episode("R0", Scenario(agent_count=1, targets=SMALL, max_steps=200))
        self.assertEqual(r["completion"], 1.0)

    def test_r0_four_rovers_complete_with_duplicate_work(self):
        r = run_episode("R0", Scenario(seed=1))
        self.assertEqual(r["completion"], 1.0)
        self.assertGreater(r["chase_steps"], 0)

    def test_no_communication_methods_ignore_blackouts(self):
        for method in ("R0", "B2"):
            a = run_episode(method, Scenario(seed=2, outage_length=0))
            b = run_episode(method, Scenario(seed=2, outage_length=150))
            self.assertEqual(metrics_key(a), metrics_key(b), method)

    def test_runs_are_deterministic(self):
        for method in ("B1", "OURS"):
            self.assertEqual(metrics_key(run_episode(method, Scenario(seed=3))),
                             metrics_key(run_episode(method, Scenario(seed=3))), method)


class AuctionTests(unittest.TestCase):
    def test_b1_equals_r1_without_blackout(self):
        a = run_episode("B1", Scenario(seed=4, outage_length=0))
        b = run_episode("R1", Scenario(seed=4, outage_length=100))
        self.assertEqual(metrics_key(a), metrics_key(b))

    def test_global_radio_nearly_removes_simultaneous_chasing(self):
        r0 = run_episode("R0", Scenario(seed=5, radius=100))
        b1 = run_episode("R1", Scenario(seed=5, radius=100))
        self.assertLess(b1["chase_steps"], 0.2 * r0["chase_steps"])

    def test_partition_causes_duplicate_claims_then_heals(self):
        healthy = run_episode("B1", Scenario(seed=6, outage_length=0, radius=100))
        split = run_episode("B1", Scenario(seed=6, outage_length=0, radius=100,
                                           faults=(Fault(0, "partition", value=[[0, 1], [2, 3]]), Fault(200, "heal"))))
        self.assertGreater(split["chase_steps"], healthy["chase_steps"])
        self.assertEqual(split["completion"], 1.0)


class EvidenceLogTests(unittest.TestCase):
    def rec(self, origin, seq, kind, task, lamport):
        return Rec(origin, 1, seq, kind, task, lamport, None, "x", 0, 0)

    def test_merge_order_does_not_matter(self):
        recs = [self.rec(0, 1, PLACED, 3, 1), self.rec(1, 1, OBS_BLOCK, 3, 2), self.rec(2, 1, OBS_EMPTY, 3, 5),
                self.rec(0, 2, OBS_BLOCK, 4, 3), self.rec(1, 2, OBS_BLOCK, 4, 4), self.rec(2, 2, OBS_BLOCK, 3, 6)]
        states = set()
        for perm in itertools.permutations(recs):
            log = EvidenceLog(6)
            for r in perm + perm:  # duplicates are harmless
                log.add(r)
            states.add((tuple(log.state), tuple(log.summary()[i][2] for i in range(3))))
        self.assertEqual(len(states), 1)

    def test_false_done_becomes_recheck(self):
        log = EvidenceLog(1)
        log.add(self.rec(0, 1, OBS_BLOCK, 0, 1))
        self.assertEqual(log.state[0], "PLACED")
        log.add(self.rec(1, 1, OBS_EMPTY, 0, 2))
        self.assertEqual(log.state[0], "RE-CHECK")
        log.add(self.rec(2, 1, OBS_BLOCK, 0, 3))
        log.add(self.rec(0, 2, OBS_BLOCK, 0, 4))
        self.assertEqual(log.state[0], "VERIFIED")


class CoordinationTests(unittest.TestCase):
    def test_hungarian_matches_brute_force(self):
        rng = random.Random(0)
        for _ in range(50):
            n, m = rng.randint(1, 4), rng.randint(4, 6)
            cost = [[rng.randint(-20, 20) for _ in range(m)] for _ in range(n)]
            got = hungarian(cost)
            best = min(sum(cost[i][p[i]] for i in range(n)) for p in itertools.permutations(range(m), n))
            self.assertEqual(len(set(got)), n)
            self.assertEqual(sum(cost[i][got[i]] for i in range(n)), best)

    def test_hrw_only_moves_the_failed_rovers_tasks(self):
        team = (0, 1, 2, 3)
        for task in range(40):
            order = hrw_order(task, team)
            survivors = tuple(r for r in order if r != 2)
            self.assertEqual(hrw_order(task, (0, 1, 3)), survivors)

    def test_partition_is_balanced(self):
        from mars_swarm.agents.common import build_tasks
        tasks = build_tasks(BuildSlot(x, y) for x in range(7, 15) for y in range(7, 13))
        owners = partition(tasks, (0, 1, 2, 3))
        counts = [list(owners.values()).count(i) for i in range(4)]
        self.assertEqual(counts, [12, 12, 12, 12])


class OurMethodTests(unittest.TestCase):
    def test_forged_record_is_rejected(self):
        from mars_swarm.agents.resilient import ResilientPolicy
        from mars_swarm import MarsEnv, EnvConfig
        env = MarsEnv(EnvConfig(seed=0))
        agent = ResilientPolicy(0, Mission.from_env(env))
        forged = [1, 1, 1, OBS_BLOCK, 5, 1, None, 0, "deadbeef0000"]
        agent._ingest(forged, 3)
        self.assertEqual(agent.rejected, 1)
        self.assertEqual(agent.log.state[5], "EMPTY")
        good = Rec(1, 1, 1, OBS_BLOCK, 5, 1, None)
        good.sig = sign(key_for(0, 1), good.body())
        agent._ingest(good.wire(0), 3)
        self.assertEqual(agent.log.state[5], "PLACED")

    def test_corrupted_uplink_keeps_last_envelope(self):
        from mars_swarm.agents.resilient import ResilientPolicy
        from mars_swarm import MarsEnv, EnvConfig
        env = MarsEnv(EnvConfig(seed=0))
        agent = ResilientPolicy(0, Mission.from_env(env), envelope=make_envelope(0))
        earth = EarthStation(0, make_envelope(0, version=2, forbidden=[(7, 7)]), delay=0, envelope_every=1)
        earth.corrupt_next = True
        agent._uplink(earth.uplink(0), 0)
        self.assertEqual((agent.envelope["v"], agent.rejected), (1, 1))
        agent._uplink(earth.uplink(1), 1)
        self.assertEqual(agent.envelope["v"], 2)
        self.assertIn((7, 7), agent.forbidden)

    def test_completes_under_blackout_and_total_silence(self):
        for L in (50, 200):
            self.assertEqual(run_episode("OURS", Scenario(seed=7, outage_length=L))["completion"], 1.0)

    def test_dead_rovers_tasks_are_taken_over(self):
        r = run_episode("OURS", Scenario(seed=0, faults=(Fault(60, "kill", agent=1),)))
        self.assertEqual(r["completion"], 1.0)
        rec = r["recoveries"][0]
        self.assertTrue(rec["task"] is None or rec["built_after"] is not None)

    def test_false_claim_is_rechecked_and_built(self):
        fault = (Fault(5, "false_done", agent=0, value=38),)
        ours = run_episode("OURS", Scenario(seed=0, faults=fault))
        b1 = run_episode("B1", Scenario(seed=0, faults=fault))
        self.assertEqual(ours["completion"], 1.0)
        self.assertLess(b1["completion"], 1.0)   # B1 trusts "done" forever

    def test_stop_is_obeyed(self):
        faults = (Fault(150, "stop"), Fault(260, "resume"))
        ours = run_episode("OURS", Scenario(seed=0, mode="A", outage_length=0, faults=faults))
        r0 = run_episode("R0", Scenario(seed=0, mode="A", outage_length=0, faults=faults))
        self.assertEqual(ours["violations"], 0)
        self.assertGreater(r0["violations"], 0)
        self.assertEqual(ours["completion"], 1.0)

    def test_forbidden_zone_is_never_built(self):
        zone = ((9, 9), (10, 9))
        ours = run_episode("OURS", Scenario(seed=0, forbidden=zone))
        r0 = run_episode("R0", Scenario(seed=0, forbidden=zone))
        self.assertEqual(ours["violations"], 0)
        self.assertEqual(ours["placed"], ours["total"] - 2)
        self.assertGreater(r0["violations"], 0)

    def test_reboot_and_stuck_rover(self):
        r = run_episode("OURS", Scenario(seed=1, faults=(Fault(80, "reboot", agent=1), Fault(60, "stuck", agent=2))))
        self.assertGreaterEqual(r["placed"], r["total"] - 1)   # a jammed rover parked on a slot blocks that one slot

    def test_tick_is_fast(self):
        self.assertLess(run_episode("OURS", Scenario(seed=8))["tick_ms"], 5.0)


if __name__ == "__main__":
    unittest.main()
