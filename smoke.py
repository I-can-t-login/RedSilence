from mars_swarm import Action, EnvConfig, MarsEnv


env = MarsEnv(EnvConfig(seed=7))
print(f"targets={len(env.targets)} rocks={len(env.rocks)} phase={env.channel.phase}")
print(env.render_ascii())
for _ in range(3):
    observations, info = env.step({i: Action.STAY for i in env.agent_ids})
    print(f"t={env.t} blackout={info['blackout']} placed={info['placed']}")
assert len(observations) == 4
assert env.channel.status(0)["blackout"] is False  # seed 7 samples phase 95
print("SMOKE OK")
