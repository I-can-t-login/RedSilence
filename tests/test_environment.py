import unittest

from mars_swarm import Action, BuildSlot, CommChannel, CommConfig, EnvConfig, MarsEnv


class CommunicationTests(unittest.TestCase):
    def test_modes_and_radius(self):
        a = CommChannel(CommConfig(period=10, outage_length=4, radius=2, mode="A"), phase=0)
        b = CommChannel(CommConfig(period=10, outage_length=4, radius=2, mode="B"), phase=0)
        self.assertTrue(a.status(0)["earth_online"] is False)
        self.assertTrue(a.status(0)["local_online"])
        self.assertFalse(b.status(0)["local_online"])
        self.assertFalse(a.deliver({0: {"x": 1}}, {0: (0, 0), 1: (3, 0)}, 4)[1])
        got = a.deliver({0: {"x": 1}}, {0: (0, 0), 1: (2, 0)}, 4)[1]
        self.assertEqual(got[0].payload, {"x": 1})

    def test_scheduled_delivery_is_buffered_one_decision(self):
        env = MarsEnv(EnvConfig(width=8, height=8, agent_count=2, rocks=frozenset(),
                                stations=((0, 0),), targets=(BuildSlot(4, 4),),
                                comm=CommConfig(period=10, outage_length=0, radius=6)))
        env.positions = {0: (1, 1), 1: (2, 1)}
        obs, _ = env.step({0: Action.STAY, 1: Action.STAY}, outboxes={0: {"hi": True}})
        self.assertEqual(obs[1].inbox[0].payload, {"hi": True})
        self.assertEqual(obs[1].inbox[0].sent_at, 0)


class EnvironmentTests(unittest.TestCase):
    def env(self, **kwargs):
        defaults = dict(width=8, height=8, agent_count=1, max_steps=10,
                        rocks=frozenset(), stations=((0, 0),),
                        targets=(BuildSlot(2, 2, 0), BuildSlot(2, 2, 1)))
        defaults.update(kwargs)
        return MarsEnv(EnvConfig(**defaults))

    def test_pickup_and_layer_order(self):
        env = self.env()
        env.positions[0] = (2, 2)
        _, info = env.step({0: Action.PLACE})
        self.assertEqual(info["placed"], 0)
        env.positions[0] = (0, 0)
        env.step({0: Action.PICKUP})
        env.positions[0] = (2, 2)
        _, info = env.step({0: Action.PLACE})
        self.assertEqual(info["placed"], 1)
        self.assertEqual(next(iter(env.placed)).layer, 0)

    def test_rocks_and_swap_collision(self):
        env = self.env(agent_count=2, targets=(BuildSlot(5, 5),), rocks=frozenset({(3, 2)}))
        env.positions = {0: (2, 2), 1: (3, 2)}
        env.step({0: Action.RIGHT, 1: Action.STAY})
        self.assertEqual(env.positions[0], (2, 2))
        env.positions = {0: (2, 3), 1: (3, 3)}
        env.step({0: Action.RIGHT, 1: Action.LEFT})
        self.assertEqual(env.positions, {0: (2, 3), 1: (3, 3)})

    def test_repeatability_and_render(self):
        a, b = MarsEnv(EnvConfig(seed=19)), MarsEnv(EnvConfig(seed=19))
        self.assertEqual(a.rocks, b.rocks)
        self.assertEqual(a.channel.phase, b.channel.phase)
        self.assertEqual(a.positions, b.positions)
        self.assertIn("S", a.render_ascii())

    def test_message_payload_validation(self):
        channel = CommChannel(CommConfig(max_message_bytes=8))
        with self.assertRaises(ValueError):
            channel.deliver({0: {"long": "payload"}}, {0: (0, 0)}, 0)


if __name__ == "__main__":
    unittest.main()
