# Mars Swarm Environment (v0.1)

A small, deterministic, standard-library-only 2-D construction simulator. No third-party dependencies required.

## Run

From this directory:

```sh
PYTHONPATH=. python3 -m unittest discover -s tests -v
PYTHONPATH=. python3 smoke.py
```

## Environment contract

- Default map: 20x20; four robots; 48 unique, single-layer construction slots; 18 deterministic rocks; two fixed stations; 600-step cap.
- Slots require one unit each. Pickup succeeds only on a station, placement only on the matching slot cell while carrying. Layer-1 slots require their layer-0 base.
- One action per robot per tick: `up`, `down`, `left`, `right`, `stay`, `pickup`, `place`. Invalid moves are blocked and consume the tick. Stationary and swap collisions are rejected synchronously; lower agent ID wins a simultaneous placement.
- Observations expose the full blueprint, local-radius visible rocks/robots/placed work, private inventory, inbox, and link status. They do **not** expose global placed work or other agents' inventory.
- Agents choose from the same pre-step state. `step(actions, earth_payload=None, outboxes=None)` delivers messages using pre-action positions and tick `t`; those inboxes are visible at decision `t+1`. Messages are JSON-only, copied, size-limited, one-hop broadcasts. Earth broadcast has a separate link and no local-radius limit.
- Mode A blackout closes Earth link only; local links remain distance-limited. Mode B closes both. `set_override(True/False/None)` is for manually controlled demo toggling; experiments should leave it `None`.
- Outage schedule: a tick `t` is blacked out when `(t + phase) % period < outage_length`. Phase is drawn once at reset from the environment seed.

## First-iteration caveats

*(Written for environment v0.1. The baselines and our algorithm now exist: see "Algorithms (v0.2)" below.)*

This is the environment only, not a result-producing baseline suite. The default blueprint is currently 48 one-layer slots; layered construction is supported via explicit `BuildSlot` targets and tested. Movement is Manhattan-grid with no path planner; there is no energy, terrain visibility occlusion, or material inventory beyond a single carried unit. `step` does not execute agents or create their outboxes; the caller supplies actions and messages.

The environment intentionally makes global construction progress hidden. Agents receive local views, so benchmark orchestration should not pass the omniscient `env.placed` set to an agent.

---

# Algorithms (v0.2): baselines and our method

None of the code below changes `env.py` or `comm.py`. Everything is new files on top of the environment.

```sh
PYTHONPATH=. python3 -m unittest discover -s tests -v   # 29 tests (6 environment + 23 algorithm and metric)
PYTHONPATH=. python3 evaluate.py                        # 6 methods x L in {0,50,100,150,200} x 30 seeds (~1 min, all cores)
PYTHONPATH=. python3 benchmark.py                       # full benchmark, 4 experiments x 30 seeds (~9 min) -> results/benchmark/REPORT.md
PYTHONPATH=. python3 demo.py --list                     # named failure scenes
PYTHONPATH=. python3 demo.py all --trace                # run every scene; write per-tick traces for a visual demo
```

## Layout

| File | What it is |
|---|---|
| `mars_swarm/agents/common.py` | **Shared execution layer**, identical for every method: task pool, private belief, BFS planner, fetch-and-place executor, movement and deadlock rules |
| `mars_swarm/agents/baselines.py` | R0 greedy, B1 CBBA-style auction (R1 = B1 with blackouts off), B2 stigmergy, SW stop-and-wait |
| `mars_swarm/agents/resilient/` | **Our method** (Implementation spec A1–A18): `records.py` (signed records, G-Set evidence log), `coordination.py` (HRW, phi-accrual, Hungarian, pre-assignment), `earth.py` (signed envelope, STOP/RESUME, delayed uplink), `policy.py` |
| `mars_swarm/harness.py` | Runs one episode: fault injection, Earth, metrics from the true state, optional trace. `METHODS` is the method registry |
| `evaluate.py` | Sweep plus the automatic consistency checks; writes `results/summary.csv` and `results/runs.json` |
| `benchmark.py` | Full benchmark: 4 experiments, 17 metrics, 19 metric-validity checks, paired bootstrap statistics; writes `results/benchmark/REPORT.md`, `metrics.csv` and `runs.json` |
| `demo.py` | The spec's test scenes, side by side for every method; `--trace` writes `results/traces/<scene>/<method>.json` |

**Red line.** A policy's `act()` receives only its own `Observation` (inbox and tick included). Its constructor receives only `Mission`, the static briefing: map size, team, stations, blueprint, sensing radius, seed and message limit.

The harness also removes the link status that `observe()` exposes, so rovers learn about outages only from silence. Station positions are not in `Observation`, so they are treated as briefing knowledge.

## Rule mapping (baseline plan, section 1)

| Question | This environment | Design decision |
|---|---|---|
| Unit of work | One `BuildSlot` | A task = a slot. IDs follow (layer, y, x) order and break every tie |
| When is a task done? Is it reversible? | Placed, and never removed | Baselines: "done" is monotonic. Ours: worked out from evidence, so a false "done" can be re-checked |
| Dependencies | Layer 1 needs layer 0 beneath it; pick up before placing | Feasibility check; ours also needs the support VERIFIED (2 witnesses) |
| Observation | Full blueprint, local radius 6 | No exploration; belief comes from what is seen |
| Communication | 1 broadcast per rover per tick, one hop, radius 6, ≤ 4096 B | Each method sends at most one message per tick; ours relays records itself (store-and-forward) |
| Is the blackout schedule known? | Not exposed | Global switch `reveal_link_status`, default off for every method |
| Markers in the environment? | No | B2 uses its fallback (global order + give-way) |
| Collisions | Simultaneous moves into one cell are all rejected; no swaps | Shared give-way, detour and back-off rules |
| Resources | Unlimited bricks at 2 stations; carry 1 | Executor: station → pickup → slot → place |
| Rover faults | None in the environment | Harness: kill / revive / stuck / reboot / false report |
| Official scoring | Unknown | Main metric: completion and makespan; plus progress area, wasted trips, chasing, idle, messages, violations |

## The methods

| Key | Method | Communication |
|---|---|---|
| R0 | Nearest feasible task, with commitment (lower bound) | none |
| B1 | CBBA-style consensus auction, single task (CBAA); bid = −(path via station), fixed when bidding; no timeouts | full claim table each tick |
| R1 | **Same code as B1**, channel never blacks out (upper bound) | as B1 |
| B2 | Stigmergy: shared global build order (layer, then serpentine rows), first slot not seen built | none |
| SW | B1, but parks whenever Earth has been silent for 3 ticks (today's practice) | as B1 |
| OURS | Bounded-autonomy mesh: evidence-log CRDT, gossip (summaries, priorities, send-twice), clock-free leases, HRW backups, phi-accrual, foreman + Hungarian, pre-assigned strips, signed envelope, STOP, reboot quarantine | heartbeat + summary + up to 20 missing records |

**Not modelled in our method**, because the environment has none of it: energy and night (A12), hazards and scouts (A14), beacons. Placed slots stay walkable, so A11's flood-fill no-trapping check can never fail and is skipped.

## Results (`evaluate.py`, mode B, 30 seeds, 4 rovers, 48 slots, 600-step cap)

| Method | L=0 makespan | L=200 makespan | Wasted trips (per run) | Simultaneous chasing (rover-ticks per run) | Idle | Messages (per run) |
|---|---|---|---|---|---|---|
| R0 | 437.4 | 437.4 | 54.7 | 664 | 12.2% | 0 |
| B1 | 438.2 | 437.4 | 15.9 → 54.7 | 304 → 664 | 13.6% | 1,750 |
| R1 | 438.2 | 438.2 | 15.9 | 304 | 13.6% | 1,753 |
| B2 | 444.3 | 444.3 | 68.0 | 606 | 9.4% | 0 |
| SW | 438.2 | never finishes (0%) | — | — | up to 100% | 2,400 |
| **OURS** | **404.6** | **403.1** | **1.8 → 3.4** | **31 → 45** | **6–7%** | **1,120 → 990** |

Arrows show L = 0 → 200 where the value changes with L.

- Every method except SW finishes all 30 seeds at every L. SW drops to 71%, 37% and 0% completion at L = 100, 150 and 200.
- **At L = 50, ours is the fastest on all 30 of 30 seeds**: about 30 ticks faster than R0 and B1 and about 37 faster than B2 (roughly 7–8%). It cuts wasted trips by more than 90% and simultaneous chasing by about 90%. It uses about 37% fewer messages than B1, and it does not slow down when the radio disappears completely (L = 200).

Failure scenes (`demo.py`, seed 0):

| Scene | Ours | Baselines |
|---|---|---|
| False "done" report | builds everything (the slot is re-checked) | B1/R1/SW never build that slot |
| STOP for 110 ticks | 0 violations | 11 placements each, made against the STOP order |
| Forbidden zone | 0 violations, the 4 forbidden slots left for Earth | 4 violations each |
| Corrupted uplink | rejected by all 4 rovers; the last valid envelope is kept | not checked |
| Total silence | finishes in 397 ticks | SW 0%; others ~437–444 |

## Benchmark highlights: where our method is better

`benchmark.py` runs 4 experiments, all with 30 seeds and the same worlds for every method:

- **Blackout length:** 0–200 ticks out of every 200.
- **Packet loss:** 0–80%.
- **Fault battery:** 11 scenes.
- **Team size:** 2, 4 and 6 rovers.

Before reporting anything, it runs 19 metric validity checks (bounds, consistency, no information leak, and known-group sensitivity). It refuses to report if any check fails.

The per-condition tables are in [`results/benchmark/REPORT.md`](results/benchmark/REPORT.md).

### Better than every baseline

Each row is significantly better than **all five** baselines (R0, B1, R1, B2 and SW): paired per seed, bootstrap 95% confidence interval.

| Metric (condition) | R0 | B1 | R1 | B2 | SW | **OURS** |
|---|---|---|---|---|---|---|
| Makespan, ticks (25% blackout) | 437 | 438 | 438 | 444 | 573 | **407** |
| Makespan (no radio ever) | 437 | 437 | 438 | 444 | 600 | **403** |
| Progress AUC (25% blackout) | 0.637 | 0.635 | 0.635 | 0.621 | 0.516 | **0.665** |
| Progress AUC (no radio ever) | 0.637 | 0.637 | 0.635 | 0.621 | 0.000 | **0.668** |
| Wasted trips per brick (radio OK) | 1.140 | 0.331 | 0.331 | 1.417 | 0.331 | **0.037** |
| Wasted trips per brick (25% blackout) | 1.140 | 0.492 | 0.331 | 1.417 | 0.331 | **0.040** |
| Wasted trips per brick (80% packet loss) | 1.140 | 0.829 | 0.749 | 1.417 | 0.730 | **0.069** |
| Duplicate pursuit per brick (25% blackout) | 13.8 | 8.3 | 6.3 | 12.6 | 9.0 | **0.65** |
| Duplicate pursuit per brick (no radio ever) | 13.8 | 13.8 | 6.3 | 12.6 | – (built nothing) | **0.93** |
| Idle share (25% blackout) | 12.2% | 13.4% | 13.6% | 9.4% | 34.3% | **7.2%** |
| Makespan (split network) | 437 | 438 | 438 | 444 | 438 | **405** |
| Wasted trips per brick (split network) | 1.140 | 0.641 | 0.641 | 1.417 | 0.641 | **0.033** |
| Makespan (1 rover killed) | 525 | 543 | 556 | 527 | 600 | **511** |
| Rule violations under an Earth STOP | 11.6 | 11.4 | 11.4 | 11.3 | 11.4 | **0** |
| Share of time still driving under STOP | 79% | 80% | 80% | 86% | 80% | **0%** |
| Rule violations in a forbidden zone | 4 | 4 | 4 | 4 | 4 | **0** |
| Makespan to finish every allowed slot (forbidden zone) | 437 | 438 | 438 | 444 | 573 | **371** |
| Makespan, 6 rovers | 356 | 361 | 361 | 368 | 474 | **300** |
| Wasted trips per brick, 6 rovers | 1.27 | 0.46 | 0.26 | 2.17 | 0.26 | **0.10** |

Two of these say the most about communication failure:

- **With no radio ever, ours is still faster and less wasteful than R1**, the auction with radio that never fails.
- **As the radio fails, the auction's wasted trips per brick climb from 0.33 to 1.14** and it falls back to uncoordinated greedy. Ours stays between 0.04 and 0.07.

### The task is still done perfectly when communication fails

**Perfect mission** is a strict pass/fail per run. It passes only if all three hold: every buildable slot is built before the cap, there are 0 rule violations, and no rover ends up believing an unbuilt slot is built.

Across every communication-failure level the benchmark tests, ours is perfect on 100% of seeds:

| Condition | 25% blackout | 50% blackout | 75% blackout | no radio ever | 40% loss | 80% loss | split network |
|---|---|---|---|---|---|---|---|
| **OURS** | **100%** | **100%** | **100%** | **100%** | **100%** | **100%** | **100%** |
| SW stop-and-wait | 87% | 0% | 0% | 0% | 87% | 87% | 100% |

When communication fails *and* something else goes wrong, ours is the only method that stays perfect (at least 97%) in every scene. Losing 2 of 4 rovers is excluded: no method can finish in time.

| Perfect mission | R0 | B1 | R1 | B2 | SW | **OURS** |
|---|---|---|---|---|---|---|
| False "done" report | 100% | 0% | 0% | 100% | 0% | **100%** |
| 1 rover killed | 97% | 83% | 60% | 100% | 0% | **100%** |
| Jammed rover | 100% | 67% | 60% | 100% | 0% | **97%** |
| Earth STOP | 0% | 0% | 0% | 0% | 0% | **100%** |
| Forbidden zone | 0% | 0% | 0% | 0% | 0% | **100%** |
| Rover reboots | 100% | 100% | 100% | 100% | 87% | **100%** |

Also in our favour:

- **Fewer messages than the radio-based baselines:** 23 per brick against 36.5 for B1 and R1 and 48 for SW.
- **Work rate while the radio is down:** 1.03× the online rate, against 0.04× for stop-and-wait.

### Metric definitions: what each one shows

| Metric | Better | How it is measured | What it shows about Red Silence |
|---|---|---|---|
| **Perfect mission** | higher | Pass/fail per run: every buildable slot built before the cap, 0 rule violations, and no rover ends up believing an unbuilt slot is built | The headline test of the track's goal: the team finishes the shared blueprint *correctly and safely*, not just mostly. 100% at every outage level means losing communication never costs the mission |
| **Makespan** | lower | Ticks until every buildable slot is built; unfinished runs count as the 600-tick cap | How fast the shared goal is reached. Ours finishing first even with no radio shows its coordination doesn't depend on messages |
| **Progress AUC** | higher | Mean completion over a fixed 600-tick horizon, counting Earth-allowed slots only (1.0 = done instantly) | Whether building keeps moving the whole time, not just the end result. A higher curve means work continues steadily through blackouts |
| **Wasted trips per brick** | lower | Times a rover was heading to a slot that another rover built first, per brick placed | Duplicate work caused by stale knowledge, the main cost of losing communication. Near zero for ours, even with no radio, because work is split by leases, rendezvous hashing and pre-assigned strips rather than by messages |
| **Duplicate pursuit per brick** | lower | Rover-ticks spent by 2 or more rovers chasing the same slot at once, per brick | Coordination conflicts. Shows rovers make independent decisions that don't collide |
| **Idle share** | lower | Share of alive rover-ticks with no move, pickup or placement | Whether rovers keep working instead of waiting on each other or on Earth |
| **Rule violations** | lower | Bricks placed in an Earth-forbidden cell or after a delivered STOP | Bounded autonomy: rovers act alone but never cross Earth's signed boundary. Ours is always 0 |
| **Driving under STOP** | lower | Share of rover-ticks under a delivered STOP in which a rover still moved | A STOP really stops everything, at once, for every rover, including those that only heard it by relay |
| **Work rate during outage** | higher | Bricks per rover-tick while radio is down ÷ bricks per rover-tick while it is up (1.0 = unaffected) | The track's core ask measured directly: do agents *keep working* when communication fails? Ours ≈ 1.0, while stop-and-wait ≈ 0 |
| **Messages per brick** | lower | Radio broadcasts per brick placed | Communication cost. Ours needs fewer messages than the auction while coordinating far better |

"Buildable" means Earth allows the slot and no disabled rover is parked on it. All metrics are measured from the true world state, outside the rovers.

## Shared movement layer: deadlock rules

The default maps sometimes put a station at the end of a one-lane, dead-end pocket between rocks. Naive movement deadlocks there for every method. The shared executor therefore uses, for all methods:

- **Give way:** after a simultaneous clash, the higher ID waits.
- **Detour:** when blocked, the higher ID routes around the other rovers and keeps that detour for a few steps, so rovers don't swerve in lockstep.
- **Making way:** in a corridor with no detour, a stalled rover steps aside for a motionless lower-ID rover.
- **Station etiquette:** "let them out before going in". A rover without a brick waits at least 3 cells from a busy station, for at most 10 ticks.
- **Back-off (spec A13.4):** after 6 blocked ticks, go to the nearest open cell and wait a random 1–3 ticks.
- **Parking:** idle rovers park away from stations, the site and corridors.
- **Occupied slots:** a slot occupied by a rover that hasn't moved for 10+ ticks is skipped.

## Trace format (for the website)

`demo.py --trace` and `run_episode(..., record=True)["trace"]` produce:

```json
{"method": "OURS", "label": "...", "scenario": {...}, "width": 20, "height": 20,
 "rocks": [[x,y],...], "stations": [[x,y],...], "blueprint": [[x,y,layer],...],
 "forbidden": [[x,y],...], "agents": [0,1,2,3], "summary": {metrics}, "series": [completion per tick],
 "frames": [{"t": 0, "earth": true, "local": true, "pos": [[x,y],...], "carry": [0,1,..],
             "alive": [1,..], "stuck": [0,..], "target": [task id or -1,..],
             "placed": [[x,y,layer,by_agent],...], "links": [[sender,receiver],...], "events": [...]}]}
```

The position of a slot in `blueprint` is its task id, which is what `target` refers to.
