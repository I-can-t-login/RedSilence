/* Everything you are likely to rename lives here: project name, team, methods, scenarios. */
window.RS_CONFIG = {
  project: 'Red Silence',
  tagline: 'Robots that keep building when Mars stops answering.',
  event: 'GreatUniHack 2026',
  team: '', // e.g. 'Team Conjunction: A. Name, B. Name'
  repo: 'https://github.com/I-can-t-login/RedSilence',

  // Method keys match the environment (RedSilence/mars_swarm/harness.py METHODS).
  // slot = categorical colour slot (validated palette, fixed order). ref = drawn as a grey reference line.
  methods: [
    { key: 'OURS', short: 'Ours', name: 'Red Silence (ours)', slot: 2 },
    { key: 'B1', short: 'B1', name: 'Consensus auction (CBBA-style)', slot: 1 },
    { key: 'B2', short: 'B2', name: 'Stigmergy (TERMES-inspired)', slot: 3 },
    { key: 'SW', short: 'SW', name: 'Stop-and-wait', slot: 4 },
    { key: 'R0', short: 'R0', name: 'No-comm greedy (lower bound)', ref: 'lower' },
    { key: 'R1', short: 'R1', name: 'Auction, never disconnected (upper bound)', ref: 'upper' },
  ],

  // The environment's test scenes (RedSilence/demo.py). When the bridge is live it sends this list itself.
  scenarios: [
    { key: 'normal', name: 'Normal day', watch: 'Everyone builds the blueprint. Ours finishes first, with almost no wasted trips.' },
    { key: 'blackout', name: 'Scheduled blackouts', watch: 'Both links go dark 50 of every 200 ticks. Ours keeps building; stop-and-wait parks.' },
    { key: 'total_silence', name: 'No radio, ever', watch: 'No radio at all. Stop-and-wait builds 0%. The auction chases the same bricks; ours finishes first.' },
    { key: 'earth_cut', name: 'Earth goes silent', watch: 'Earth is cut for most of the mission while the rover radio stays up. Stop-and-wait builds almost nothing.' },
    { key: 'radio_loss', name: 'Lossy radio', watch: 'Earth blackouts plus 60% packet loss on rover links.' },
    { key: 'partition', name: 'Split network', watch: 'Rovers 1-2 and 3-4 cannot hear each other for ticks 30-250.' },
    { key: 'kill', name: 'Two rovers die', watch: 'Rover 2 dies at tick 60, then rover 1, the foreman, at tick 150. No method can finish with half the team.' },
    { key: 'stuck', name: 'A rover gets stuck', watch: "Rover 3's wheels jam at tick 60: alive and talking, but it cannot move. Its lease lapses and a backup takes over." },
    { key: 'false_claim', name: 'A false report', watch: 'Rover 1 wrongly reports slot (13,11) built at tick 5. The auction never builds it; ours re-checks and builds it.' },
    { key: 'corrupt_uplink', name: 'Corrupted uplink', watch: 'An Earth uplink is corrupted at tick 20. Every one of our rovers rejects it and keeps the last valid envelope.' },
    { key: 'reboot', name: 'Rovers reboot', watch: 'Rover 2 reboots at tick 80 and rover 4 at tick 200, losing working memory.' },
    { key: 'stop', name: 'Earth says STOP', watch: 'Earth sends STOP at tick 150 and RESUME at 260. Every baseline keeps building (11 violations); ours holds.' },
    { key: 'forbidden', name: 'Forbidden zone', watch: "Earth's envelope forbids four slots. Baselines build them anyway; ours leaves them for Earth." },
  ],

  // Failure buttons used when the environment does not send its own list. id becomes cmd.type.
  controls: [
    { id: 'blackout', label: 'Radio blackout', toggle: true },
    { id: 'isolate', label: 'Cut rover links', toggle: true },
    { id: 'split', label: 'Split network', toggle: true },
    { id: 'stop', label: 'Earth: STOP', toggle: true },
    { id: 'kill', label: 'Kill rover', rover: true },
    { id: 'stuck', label: 'Make stuck', rover: true },
    { id: 'revive', label: 'Revive / unstick', rover: true },
    { id: 'reboot', label: 'Reboot', rover: true },
    { id: 'false_claim', label: 'Inject false report' },
    { id: 'corrupt_uplink', label: 'Corrupt next uplink' },
    { id: 'reconnect_all', label: 'Reconnect all' },
  ],

  api: '/api',
};
