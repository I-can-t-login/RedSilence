# Benchmark: our method vs the baselines

30 seeds per condition. Every method runs on the same worlds and seeds, so comparisons are paired per seed. Values are means; [low, high] is a bootstrap 95% confidence interval. Everything is measured from the true world state, outside the rovers.

## Headline: is the task still done perfectly when communication fails?

Perfect-mission rate: share of seeds in which every buildable slot is built, with 0 rule violations and 0 false beliefs. In brackets: share of buildable slots built.

| Method | radio OK | blackout 25% | blackout 50% | blackout 75% | no radio ever | 40% loss | 80% loss | split network |
|---|---|---|---|---|---|---|---|---|
| R0 greedy | 100% (100%) | 100% (100%) | 100% (100%) | 100% (100%) | 100% (100%) | 100% (100%) | 100% (100%) | 100% (100%) |
| B1 auction | 100% (100%) | 100% (100%) | 100% (100%) | 100% (100%) | 100% (100%) | 100% (100%) | 100% (100%) | 100% (100%) |
| R1 (B1, no blackout) | 100% (100%) | 100% (100%) | 100% (100%) | 100% (100%) | 100% (100%) | 100% (100%) | 100% (100%) | 100% (100%) |
| B2 stigmergy | 100% (100%) | 100% (100%) | 100% (100%) | 100% (100%) | 100% (100%) | 100% (100%) | 100% (100%) | 100% (100%) |
| SW stop-and-wait | 100% (100%) | 87% (100%) | 0% (71%) | 0% (37%) | 0% (0%) | 87% (100%) | 87% (99%) | 100% (100%) |
| **OURS** | 100% (100%) | 100% (100%) | 100% (100%) | 100% (100%) | 100% (100%) | 100% (100%) | 100% (100%) | 100% (100%) |

The same question when communication fails *and* something else goes wrong (all runs below also have 25% blackout, except STOP and the corrupted uplink, which need the Earth link up):

| Method | false_claim | kill_one | reboot | stuck | radio_loss_60 | stop | forbidden | corrupt_uplink |
|---|---|---|---|---|---|---|---|---|
| R0 greedy | 100% | 97% | 100% | 100% | 100% | 0% | 0% | 100% |
| B1 auction | 0% | 83% | 100% | 67% | 100% | 0% | 0% | 100% |
| R1 (B1, no blackout) | 0% | 60% | 100% | 60% | 100% | 0% | 0% | 100% |
| B2 stigmergy | 100% | 100% | 100% | 100% | 100% | 0% | 0% | 100% |
| SW stop-and-wait | 0% | 0% | 87% | 0% | 83% | 0% | 0% | 100% |
| **OURS** | 100% | 100% | 100% | 97% | 100% | 100% | 100% | 100% |

## Metrics, why they were chosen, and how their validity was checked

| Metric | Better | What it measures | Why it matters (source) |
|---|---|---|---|
| **Perfect mission** | higher | Strict pass/fail per run, passing only if all three hold: every buildable slot is built before the cap, there are 0 rule violations, and no rover ends up believing a slot is built when it isn't. | The track's bar: the shared goal is achieved *correctly and safely*, not just mostly (logical; combines the spec's 'progress', 'lost results' and 'rule violations') |
| **Mission success** | higher | Share of runs in which every buildable target slot is built before the cap. A slot is buildable if Earth allows it and no disabled rover is parked on it. | The track's 'shared goal': is the building actually finished? (logical; baseline plan: completion) |
| **Buildable completion** | higher | Share of buildable slots built by the cap. | Partial progress toward the goal (spec metric 'build progress'; baseline plan: completion rate) |
| **Makespan** | lower | Ticks until every buildable slot is built. Unfinished runs count as the 600-tick cap (censored). | Standard multi-robot task allocation (MRTA) / multi-agent path finding (MAPF) objective (Gerkey & Mataric 2004; baseline plan) |
| **Progress AUC** | higher | Mean completion over a fixed 600-tick horizon, counting only Earth-allowed slots; a finished build counts as 100% afterwards. Rewards finishing earlier and building steadily. | Anytime performance; the spec's 'build progress over time' chart as one number |
| **Performance retained** | higher | Progress AUC under the disruption ÷ the same method's AUC on the same seed with no disruption. | Resilience as performance kept under disruption (resilience triangle, Bruneau et al. 2003; Prorok et al. 2021); the spec's 'gentle slope' |
| **Work rate during radio outage** | higher | Bricks per rover-tick while rover radio is down ÷ bricks per rover-tick while it is up (1 = unaffected). | The track's core ask, 'keep working when communication fails', measured directly (spec: utilisation during the blackout) |
| **Wasted trips per brick** | lower | Times a rover's target was built by someone else while it was heading there, per brick placed. | Duplicate work from stale knowledge (baseline plan: 'wasted trips'; spec: 'no duplicate work') |
| **Duplicate pursuit per brick** | lower | Rover-ticks spent by 2 or more rovers chasing the same slot, per brick placed. | Coordination conflict (baseline plan: 'simultaneous chase') |
| **Distance per brick** | lower | Cells driven by all rovers per brick placed. | Energy and wear: driving is a Mars rover's main energy cost (logical; MRTA total travel cost) |
| **Idle share** | lower | Share of alive rover-ticks with no move, pickup or placement. | Utilisation (spec metric; baseline plan: idle steps) |
| **Messages per brick** | lower | Radio broadcasts per brick placed. | Communication cost (CBBA literature reports message counts; baseline plan: message count) |
| **Kilobytes per brick** | lower | Radio payload bytes per brick placed. | Bandwidth: rover radios are slow (spec: link budget B) |
| **Shared awareness** | higher | Share of slots each rover correctly believes built or unbuilt, sampled every 10 ticks. | Shared situational knowledge, which is what communication is for (logical; consensus literature) |
| **Phantom completions** | lower | Slots that some live rover believes built but that are not built at the end. | Integrity: work silently lost to wrong beliefs (spec metric: 'lost results') |
| **Rule violations** | lower | Bricks placed in Earth-forbidden cells or after a delivered STOP. | Bounded autonomy and safety (spec metric: 'rule violations', must be 0) |
| **Motion under STOP** | lower | Share of rover-ticks under a delivered STOP in which the rover still drove. | Safety: STOP must halt everything, not only placing (spec A18) |
| **Orphaned task recovered** | higher | Share of tasks held by a rover that died which were still built by the end. | Recovery after member loss (spec 'takeover'; the incident's B/D takeover) |

### Validity checks (all must pass before results are reported)

- ✅ V1 bounded metrics lie in [0, 1] (0 out of range)
- ✅ V1 no negative values
- ✅ V2 outage + online bricks = total; curve ends at completion; success ⇔ all buildable built (0 inconsistent)
- ✅ V3 radio-free methods (R0, B2) and R1 unaffected by blackout and loss (no information leak) (0 leaks)
- ✅ V4 B1 at L=0 is identical to R1 (0 differ)
- ✅ V5 outage work rate catches a team that stops (SW ≈ 0) and not one that doesn't (R0 ≈ 1) (SW 0.04, R0 1.02)
- ✅ V5 mission success is 0 for SW under total silence
- ✅ V5 phantom completions: no false positives without a false report (0 false positives)
- ✅ V5 phantom completions detect B1 trusting a false 'done' (true positive) (B1 mean 1.0)
- ✅ V5 violations: none counted when there is no rule to break (0 false positives)
- ✅ V5 violations detect a rule-ignoring baseline (R0) in the STOP and forbidden scenes (STOP 11.566666666666666, forbidden 4.0)
- ✅ V5 progress falls monotonically with damage (R0: nominal > 1 rover lost > 2 lost) (0.637 > 0.585 > 0.481)
- ✅ V5 awareness rises when information is shared (B1: radio > no radio) (0.9895 > 0.9770)
- ✅ V6 perfect mission never exceeds mission success (0 inconsistent)
- ✅ V6 with no rules to break and no false reports, perfect = success (no spurious failures) (0 differ)
- ✅ V6 perfect mission catches a wrong belief (B1, false report), ignoring STOP (R0) and building in a forbidden zone (R0) (B1 false report 0.0, R0 STOP 0.0, R0 forbidden 0.0)
- ✅ V6 perfect mission is 0 for a team that stops under total silence (SW)
- ✅ V5 retention is exactly 1 for the undisturbed reference

Rejected or adjusted metric candidates:
- **Raw makespan only:** ignores unfinished runs. It is kept, with censoring at the cap, alongside success rate and progress AUC.
- **Environment `idle_steps`:** it counts every move as idle (an environment bug). It is replaced by the harness's idle share.
- **Raw completion:** it would reward building in Earth-forbidden cells and penalise slots physically covered by a jammed rover. The buildable completion rate excludes those for every method alike, and forbidden builds are counted as violations instead.
- **Message count alone:** it hides message size, so kilobytes per brick is reported too.
- **Progress AUC averaged over each episode's own length:** check V5 (monotone with damage) caught this rewarding *slower* runs. It is now computed over the fixed 600-tick horizon.
- **Progress and makespan over all 48 slots:** this penalised obeying Earth's forbidden zone, and counted forbidden builds as progress. Both now count only Earth-allowed slots, and makespan stops when every *buildable* slot is built.

## Experiment: blackout

### L=0  (n = 30 seeds)

| Method | Perfect mission | Mission success | Makespan | Progress AUC | Performance retained | Work rate during radio outage | Wasted trips per brick | Duplicate pursuit per brick | Distance per brick | Messages per brick | Kilobytes per brick | Shared awareness |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| R0 greedy | 100% | 100% | 437 [431, 444] | 0.637 [0.632, 0.642] | 1.000 | – | 1.140 | 13.831 | 30.0 | 0.0 | 0.000 | 0.977 |
| B1 auction | 100% | 100% | 438 [432, 445] | 0.635 [0.628, 0.640] | 1.000 | – | 0.331 | 6.326 | 29.5 | 36.5 | 6.634 | 0.989 |
| R1 (B1, no blackout) | 100% | 100% | 438 [432, 445] | 0.635 [0.628, 0.640] | 1.000 | – | 0.331 | 6.326 | 29.5 | 36.5 | 6.634 | 0.989 |
| B2 stigmergy | 100% | 100% | 444 [438, 451] | 0.621 [0.616, 0.625] | 1.000 | – | 1.417 | 12.624 | 31.5 | 0.0 | 0.000 | 0.984 |
| SW stop-and-wait | 100% | 100% | 438 [431, 445] | 0.635 [0.629, 0.640] | 1.000 | – | 0.331 | 6.326 | 29.5 | 36.5 | 6.634 | 0.989 |
| **OURS** | 100% | 100% | 405 [401, 409] | 0.665 [0.662, 0.669] | 1.000 | – | 0.037 | 0.652 | 29.4 | 23.4 | 11.136 | 0.970 |

### L=50  (n = 30 seeds)

| Method | Perfect mission | Mission success | Makespan | Progress AUC | Performance retained | Work rate during radio outage | Wasted trips per brick | Duplicate pursuit per brick | Distance per brick | Messages per brick | Kilobytes per brick | Shared awareness |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| R0 greedy | 100% | 100% | 437 [431, 444] | 0.637 [0.632, 0.642] | 1.000 | 1.024 | 1.140 | 13.831 | 30.0 | 0.0 | 0.000 | 0.977 |
| B1 auction | 100% | 100% | 438 [432, 445] | 0.635 [0.629, 0.640] | 1.000 | 1.003 | 0.492 | 8.340 | 29.6 | 36.5 | 6.338 | 0.987 |
| R1 (B1, no blackout) | 100% | 100% | 438 [432, 445] | 0.635 [0.628, 0.640] | 1.000 | – | 0.331 | 6.326 | 29.5 | 36.5 | 6.634 | 0.989 |
| B2 stigmergy | 100% | 100% | 444 [438, 451] | 0.621 [0.616, 0.626] | 1.000 | 0.993 | 1.417 | 12.624 | 31.5 | 0.0 | 0.000 | 0.984 |
| SW stop-and-wait | 87% [73%, 97%] | 87% [73%, 97%] | 573 [567, 580] | 0.516 [0.506, 0.525] | 0.813 | 0.079 | 0.331 | 8.962 | 29.5 | 48.0 | 8.636 | 0.989 |
| **OURS** | 100% | 100% | 407 [403, 412] | 0.665 [0.662, 0.669] | 1.000 | 1.072 | 0.040 | 0.653 | 29.5 | 23.0 | 10.107 | 0.967 |

### L=100  (n = 30 seeds)

| Method | Perfect mission | Mission success | Makespan | Progress AUC | Performance retained | Work rate during radio outage | Wasted trips per brick | Duplicate pursuit per brick | Distance per brick | Messages per brick | Kilobytes per brick | Shared awareness |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| R0 greedy | 100% | 100% | 437 [431, 444] | 0.637 [0.631, 0.642] | 1.000 | 1.020 | 1.140 | 13.831 | 30.0 | 0.0 | 0.000 | 0.977 |
| B1 auction | 100% | 100% | 438 [432, 444] | 0.635 [0.630, 0.641] | 1.001 | 1.005 | 0.658 | 9.797 | 29.7 | 36.5 | 5.923 | 0.984 |
| R1 (B1, no blackout) | 100% | 100% | 438 [432, 445] | 0.635 [0.629, 0.640] | 1.000 | – | 0.331 | 6.326 | 29.5 | 36.5 | 6.634 | 0.989 |
| B2 stigmergy | 100% | 100% | 444 [438, 451] | 0.621 [0.617, 0.626] | 1.000 | 1.007 | 1.417 | 12.624 | 31.5 | 0.0 | 0.000 | 0.984 |
| SW stop-and-wait | 0% | 0% | 600 | 0.359 [0.345, 0.373] | 0.565 | 0.037 | 0.247 | 12.328 | 29.0 | 70.6 | 11.271 | 0.990 |
| **OURS** | 100% | 100% | 406 [401, 411] | 0.666 [0.663, 0.670] | 1.001 | 1.034 | 0.047 | 0.792 | 29.6 | 22.4 | 8.864 | 0.963 |

### L=150  (n = 30 seeds)

| Method | Perfect mission | Mission success | Makespan | Progress AUC | Performance retained | Work rate during radio outage | Wasted trips per brick | Duplicate pursuit per brick | Distance per brick | Messages per brick | Kilobytes per brick | Shared awareness |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| R0 greedy | 100% | 100% | 437 [431, 444] | 0.637 [0.632, 0.642] | 1.000 | 1.012 | 1.140 | 13.831 | 30.0 | 0.0 | 0.000 | 0.977 |
| B1 auction | 100% | 100% | 438 [432, 444] | 0.635 [0.629, 0.641] | 1.001 | 1.005 | 0.868 | 12.031 | 29.8 | 36.5 | 5.462 | 0.980 |
| R1 (B1, no blackout) | 100% | 100% | 438 [432, 445] | 0.635 [0.629, 0.640] | 1.000 | – | 0.331 | 6.326 | 29.5 | 36.5 | 6.634 | 0.989 |
| B2 stigmergy | 100% | 100% | 444 [438, 451] | 0.621 [0.616, 0.626] | 1.000 | 1.021 | 1.417 | 12.624 | 31.5 | 0.0 | 0.000 | 0.984 |
| SW stop-and-wait | 0% | 0% | 600 | 0.192 [0.181, 0.203] | 0.302 | 0.023 | 0.179 | 22.586 | 28.1 | 134 | 17.240 | 0.992 |
| **OURS** | 100% | 100% | 404 [400, 410] | 0.667 [0.663, 0.670] | 1.002 | 0.989 | 0.065 | 0.885 | 29.6 | 21.6 | 6.820 | 0.956 |

### L=200  (n = 30 seeds)

| Method | Perfect mission | Mission success | Makespan | Progress AUC | Performance retained | Work rate during radio outage | Wasted trips per brick | Duplicate pursuit per brick | Distance per brick | Messages per brick | Kilobytes per brick | Shared awareness |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| R0 greedy | 100% | 100% | 437 [431, 444] | 0.637 [0.632, 0.642] | 1.000 | – | 1.140 | 13.831 | 30.0 | 0.0 | 0.000 | 0.977 |
| B1 auction | 100% | 100% | 437 [431, 444] | 0.637 [0.632, 0.642] | 1.004 | – | 1.140 | 13.831 | 30.0 | 36.5 | 4.773 | 0.977 |
| R1 (B1, no blackout) | 100% | 100% | 438 [432, 445] | 0.635 [0.628, 0.640] | 1.000 | – | 0.331 | 6.326 | 29.5 | 36.5 | 6.634 | 0.989 |
| B2 stigmergy | 100% | 100% | 444 [438, 451] | 0.621 [0.616, 0.626] | 1.000 | – | 1.417 | 12.624 | 31.5 | 0.0 | 0.000 | 0.984 |
| SW stop-and-wait | 0% | 0% | 600 | 0.000 | 0.000 | – | 0.000 | 1800.000 | 6.0 | 2400 | 114.800 | 1.000 |
| **OURS** | 100% | 100% | 403 [399, 407] | 0.668 [0.665, 0.672] | 1.004 | – | 0.072 | 0.929 | 29.6 | 20.7 | 3.164 | 0.944 |

**Head to head in blackout:** across all conditions and these metrics, how often OURS is significantly better / not different / worse (paired 95% CI on the per-seed difference).

| vs | Perfect mission | Mission success | Makespan | Progress AUC | Performance retained | Work rate during radio outage | Wasted trips per brick | Duplicate pursuit per brick | Distance per brick | Messages per brick | Kilobytes per brick | Shared awareness |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| R0 greedy | 0/5/0 | 0/5/0 | 5/0/0 | 5/0/0 | 2/3/0 | 1/2/0 | 5/0/0 | 5/0/0 | 5/0/0 | 0/0/5 | 0/0/5 | 0/0/5 |
| B1 auction | 0/5/0 | 0/5/0 | 5/0/0 | 5/0/0 | 0/5/0 | 1/2/0 | 5/0/0 | 5/0/0 | 2/3/0 | 5/0/0 | 1/0/4 | 0/0/5 |
| R1 (B1, no blackout) | 0/5/0 | 0/5/0 | 5/0/0 | 5/0/0 | 2/3/0 | – | 5/0/0 | 5/0/0 | 0/4/1 | 5/0/0 | 1/1/3 | 0/0/5 |
| B2 stigmergy | 0/5/0 | 0/5/0 | 5/0/0 | 5/0/0 | 2/3/0 | 1/2/0 | 5/0/0 | 5/0/0 | 5/0/0 | 0/0/5 | 0/0/5 | 0/0/5 |
| SW stop-and-wait | 4/1/0 | 4/1/0 | 5/0/0 | 5/0/0 | 4/1/0 | 3/0/0 | 4/0/1 | 5/0/0 | 0/2/3 | 5/0/0 | 3/0/2 | 0/0/5 |

## Experiment: link_quality

### loss=0.0  (n = 30 seeds)

| Method | Perfect mission | Mission success | Makespan | Progress AUC | Performance retained | Wasted trips per brick | Duplicate pursuit per brick | Shared awareness | Messages per brick |
|---|---|---|---|---|---|---|---|---|---|
| R0 greedy | 100% | 100% | 437 [431, 444] | 0.637 [0.631, 0.642] | 1.000 | 1.140 | 13.831 | 0.977 | 0.0 |
| B1 auction | 100% | 100% | 438 [432, 445] | 0.635 [0.629, 0.640] | 1.000 | 0.492 | 8.340 | 0.987 | 36.5 |
| R1 (B1, no blackout) | 100% | 100% | 438 [432, 445] | 0.635 [0.628, 0.640] | 1.000 | 0.331 | 6.326 | 0.989 | 36.5 |
| B2 stigmergy | 100% | 100% | 444 [438, 451] | 0.621 [0.617, 0.626] | 1.000 | 1.417 | 12.624 | 0.984 | 0.0 |
| SW stop-and-wait | 87% [73%, 97%] | 87% [73%, 97%] | 573 [567, 579] | 0.516 [0.506, 0.525] | 1.000 | 0.331 | 8.962 | 0.989 | 48.0 |
| **OURS** | 100% | 100% | 407 [403, 412] | 0.665 [0.661, 0.669] | 1.000 | 0.040 | 0.653 | 0.967 | 23.0 |

### loss=0.2  (n = 30 seeds)

| Method | Perfect mission | Mission success | Makespan | Progress AUC | Performance retained | Wasted trips per brick | Duplicate pursuit per brick | Shared awareness | Messages per brick |
|---|---|---|---|---|---|---|---|---|---|
| R0 greedy | 100% | 100% | 437 [431, 444] | 0.637 [0.632, 0.642] | 1.000 | 1.140 | 13.831 | 0.977 | 0.0 |
| B1 auction | 100% | 100% | 438 [432, 446] | 0.635 [0.629, 0.641] | 1.000 | 0.533 | 8.680 | 0.987 | 36.5 |
| R1 (B1, no blackout) | 100% | 100% | 439 [432, 446] | 0.634 [0.628, 0.640] | 1.000 | 0.379 | 6.891 | 0.989 | 36.6 |
| B2 stigmergy | 100% | 100% | 444 [438, 451] | 0.621 [0.616, 0.626] | 1.000 | 1.417 | 12.624 | 0.984 | 0.0 |
| SW stop-and-wait | 87% [73%, 97%] | 87% [73%, 97%] | 573 [566, 580] | 0.516 [0.506, 0.526] | 1.000 | 0.363 | 9.621 | 0.988 | 48.0 |
| **OURS** | 100% | 100% | 405 [401, 410] | 0.666 [0.662, 0.669] | 1.001 | 0.042 | 0.676 | 0.965 | 23.2 |

### loss=0.4  (n = 30 seeds)

| Method | Perfect mission | Mission success | Makespan | Progress AUC | Performance retained | Wasted trips per brick | Duplicate pursuit per brick | Shared awareness | Messages per brick |
|---|---|---|---|---|---|---|---|---|---|
| R0 greedy | 100% | 100% | 437 [431, 444] | 0.637 [0.631, 0.642] | 1.000 | 1.140 | 13.831 | 0.977 | 0.0 |
| B1 auction | 100% | 100% | 438 [431, 445] | 0.635 [0.629, 0.640] | 1.000 | 0.581 | 9.269 | 0.986 | 36.5 |
| R1 (B1, no blackout) | 100% | 100% | 438 [432, 444] | 0.635 [0.629, 0.640] | 1.000 | 0.406 | 7.463 | 0.988 | 36.5 |
| B2 stigmergy | 100% | 100% | 444 [438, 451] | 0.621 [0.616, 0.626] | 1.000 | 1.417 | 12.624 | 0.984 | 0.0 |
| SW stop-and-wait | 87% [73%, 97%] | 87% [73%, 97%] | 573 [567, 580] | 0.516 [0.507, 0.526] | 1.001 | 0.423 | 10.416 | 0.988 | 48.0 |
| **OURS** | 100% | 100% | 405 [401, 409] | 0.666 [0.662, 0.669] | 1.001 | 0.049 | 0.762 | 0.964 | 23.4 |

### loss=0.6  (n = 30 seeds)

| Method | Perfect mission | Mission success | Makespan | Progress AUC | Performance retained | Wasted trips per brick | Duplicate pursuit per brick | Shared awareness | Messages per brick |
|---|---|---|---|---|---|---|---|---|---|
| R0 greedy | 100% | 100% | 437 [431, 444] | 0.637 [0.632, 0.642] | 1.000 | 1.140 | 13.831 | 0.977 | 0.0 |
| B1 auction | 100% | 100% | 438 [431, 445] | 0.635 [0.629, 0.640] | 1.000 | 0.650 | 10.219 | 0.986 | 36.5 |
| R1 (B1, no blackout) | 100% | 100% | 437 [430, 444] | 0.635 [0.629, 0.640] | 1.000 | 0.494 | 8.675 | 0.988 | 36.4 |
| B2 stigmergy | 100% | 100% | 444 [438, 451] | 0.621 [0.617, 0.626] | 1.000 | 1.417 | 12.624 | 0.984 | 0.0 |
| SW stop-and-wait | 83% [70%, 97%] | 83% [70%, 93%] | 574 [567, 581] | 0.516 [0.506, 0.526] | 1.000 | 0.497 | 12.450 | 0.987 | 48.2 |
| **OURS** | 100% | 100% | 404 [400, 409] | 0.665 [0.661, 0.669] | 1.000 | 0.065 | 0.812 | 0.961 | 23.2 |

### loss=0.8  (n = 30 seeds)

| Method | Perfect mission | Mission success | Makespan | Progress AUC | Performance retained | Wasted trips per brick | Duplicate pursuit per brick | Shared awareness | Messages per brick |
|---|---|---|---|---|---|---|---|---|---|
| R0 greedy | 100% | 100% | 437 [431, 444] | 0.637 [0.631, 0.642] | 1.000 | 1.140 | 13.831 | 0.977 | 0.0 |
| B1 auction | 100% | 100% | 438 [432, 445] | 0.635 [0.629, 0.641] | 1.001 | 0.829 | 12.515 | 0.984 | 36.5 |
| R1 (B1, no blackout) | 100% | 100% | 439 [432, 446] | 0.635 [0.629, 0.640] | 1.001 | 0.749 | 11.868 | 0.986 | 36.5 |
| B2 stigmergy | 100% | 100% | 444 [438, 451] | 0.621 [0.616, 0.625] | 1.000 | 1.417 | 12.624 | 0.984 | 0.0 |
| SW stop-and-wait | 87% [73%, 97%] | 87% [73%, 97%] | 573 [566, 579] | 0.517 [0.507, 0.527] | 1.002 | 0.730 | 16.030 | 0.986 | 48.1 |
| **OURS** | 100% | 100% | 405 [401, 409] | 0.665 [0.661, 0.668] | 0.999 | 0.069 | 0.926 | 0.954 | 22.5 |

**Head to head in link_quality:** across all conditions and these metrics, how often OURS is significantly better / not different / worse (paired 95% CI on the per-seed difference).

| vs | Perfect mission | Mission success | Makespan | Progress AUC | Performance retained | Wasted trips per brick | Duplicate pursuit per brick | Shared awareness | Messages per brick |
|---|---|---|---|---|---|---|---|---|---|
| R0 greedy | 0/5/0 | 0/5/0 | 5/0/0 | 5/0/0 | 1/4/0 | 5/0/0 | 5/0/0 | 0/0/5 | 0/0/5 |
| B1 auction | 0/5/0 | 0/5/0 | 5/0/0 | 5/0/0 | 1/4/0 | 5/0/0 | 5/0/0 | 0/0/5 | 5/0/0 |
| R1 (B1, no blackout) | 0/5/0 | 0/5/0 | 5/0/0 | 5/0/0 | 1/4/0 | 5/0/0 | 5/0/0 | 0/0/5 | 5/0/0 |
| B2 stigmergy | 0/5/0 | 0/5/0 | 5/0/0 | 5/0/0 | 1/4/0 | 5/0/0 | 5/0/0 | 0/0/5 | 0/0/5 |
| SW stop-and-wait | 5/0/0 | 5/0/0 | 5/0/0 | 5/0/0 | 0/5/0 | 5/0/0 | 5/0/0 | 0/0/5 | 5/0/0 |

## Experiment: faults

### nominal  (n = 30 seeds)

| Method | Perfect mission | Mission success | Buildable completion | Makespan | Performance retained | Phantom completions | Rule violations | Motion under STOP | Orphaned task recovered | Wasted trips per brick |
|---|---|---|---|---|---|---|---|---|---|---|
| R0 greedy | 100% | 100% | 100% | 437 [431, 444] | 1.000 | 0.0 | 0.0 | – | – | 1.140 |
| B1 auction | 100% | 100% | 100% | 438 [432, 445] | 1.000 | 0.0 | 0.0 | – | – | 0.492 |
| R1 (B1, no blackout) | 100% | 100% | 100% | 438 [432, 445] | 1.000 | 0.0 | 0.0 | – | – | 0.331 |
| B2 stigmergy | 100% | 100% | 100% | 444 [438, 451] | 1.000 | 0.0 | 0.0 | – | – | 1.417 |
| SW stop-and-wait | 87% [73%, 97%] | 87% [73%, 97%] | 100% | 573 [567, 579] | 1.000 | 0.0 | 0.0 | – | – | 0.331 |
| **OURS** | 100% | 100% | 100% | 407 [403, 412] | 1.000 | 0.0 | 0.0 | – | – | 0.040 |

### kill_one  (n = 30 seeds)

| Method | Perfect mission | Mission success | Buildable completion | Makespan | Performance retained | Phantom completions | Rule violations | Motion under STOP | Orphaned task recovered | Wasted trips per brick |
|---|---|---|---|---|---|---|---|---|---|---|
| R0 greedy | 97% [90%, 100%] | 97% [90%, 100%] | 100% | 525 [516, 534] | 0.918 | 0.0 | 0.0 | – | 100% | 0.988 |
| B1 auction | 83% [70%, 97%] | 83% [70%, 97%] | 99% | 543 [531, 554] | 0.910 | 0.0 | 0.0 | – | 100% | 0.456 |
| R1 (B1, no blackout) | 60% [43%, 77%] | 60% [43%, 77%] | 98% | 556 [542, 569] | 0.908 | 0.0 | 0.0 | – | 100% | 0.298 |
| B2 stigmergy | 100% | 100% | 100% | 527 [521, 534] | 0.900 | 0.0 | 0.0 | – | 100% | 1.196 |
| SW stop-and-wait | 0% | 0% | 86% | 600 | 0.860 | 0.0 | 0.0 | – | 100% | 0.284 |
| **OURS** | 100% | 100% | 100% | 511 [507, 517] | 0.892 | 0.0 | 0.0 | – | 100% | 0.106 |

### kill_two  (n = 30 seeds)

| Method | Perfect mission | Mission success | Buildable completion | Makespan | Performance retained | Phantom completions | Rule violations | Motion under STOP | Orphaned task recovered | Wasted trips per brick |
|---|---|---|---|---|---|---|---|---|---|---|
| R0 greedy | 0% | 0% | 84% | 600 | 0.755 | 0.0 | 0.0 | – | 98% | 0.941 |
| B1 auction | 0% | 0% | 85% | 600 | 0.764 | 0.0 | 0.0 | – | 95% | 0.391 |
| R1 (B1, no blackout) | 0% | 0% | 86% | 600 | 0.765 | 0.0 | 0.0 | – | 93% | 0.266 |
| B2 stigmergy | 0% | 0% | 83% | 600 | 0.725 | 0.0 | 0.0 | – | 100% | 1.139 |
| SW stop-and-wait | 0% | 0% | 58% | 600 | 0.640 | 0.0 | 0.0 | – | 58% | 0.164 |
| **OURS** | 0% | 0% | 83% | 600 | 0.742 | 0.0 | 0.0 | – | 87% | 0.032 |

### stuck  (n = 30 seeds)

| Method | Perfect mission | Mission success | Buildable completion | Makespan | Performance retained | Phantom completions | Rule violations | Motion under STOP | Orphaned task recovered | Wasted trips per brick |
|---|---|---|---|---|---|---|---|---|---|---|
| R0 greedy | 100% | 100% | 100% | 524 [516, 533] | 0.908 | 0.0 | 0.0 | – | – | 1.153 |
| B1 auction | 67% [50%, 83%] | 67% [50%, 83%] | 99% | 545 [529, 560] | 0.911 | 0.0 | 0.0 | – | – | 0.438 |
| R1 (B1, no blackout) | 60% [43%, 77%] | 60% [43%, 77%] | 99% | 550 [535, 566] | 0.911 | 0.0 | 0.0 | – | – | 0.263 |
| B2 stigmergy | 100% | 100% | 100% | 542 [535, 550] | 0.868 | 0.0 | 0.0 | – | – | 1.373 |
| SW stop-and-wait | 0% | 0% | 87% | 600 | 0.850 | 0.0 | 0.0 | – | – | 0.258 |
| **OURS** | 97% [90%, 100%] | 97% [90%, 100%] | 100% | 519 [508, 531] | 0.873 | 0.0 | 0.0 | – | – | 0.057 |

### reboot  (n = 30 seeds)

| Method | Perfect mission | Mission success | Buildable completion | Makespan | Performance retained | Phantom completions | Rule violations | Motion under STOP | Orphaned task recovered | Wasted trips per brick |
|---|---|---|---|---|---|---|---|---|---|---|
| R0 greedy | 100% | 100% | 100% | 436 [431, 442] | 1.002 | 0.0 | 0.0 | – | – | 1.133 |
| B1 auction | 100% | 100% | 100% | 438 [431, 444] | 1.001 | 0.0 | 0.0 | – | – | 0.503 |
| R1 (B1, no blackout) | 100% | 100% | 100% | 438 [432, 444] | 1.000 | 0.0 | 0.0 | – | – | 0.333 |
| B2 stigmergy | 100% | 100% | 100% | 453 [447, 460] | 0.985 | 0.0 | 0.0 | – | – | 1.521 |
| SW stop-and-wait | 87% [73%, 97%] | 87% [73%, 97%] | 100% | 573 [567, 579] | 1.001 | 0.0 | 0.0 | – | – | 0.337 |
| **OURS** | 100% | 100% | 100% | 424 [418, 431] | 0.979 | 0.0 | 0.0 | – | – | 0.057 |

### false_claim  (n = 30 seeds)

| Method | Perfect mission | Mission success | Buildable completion | Makespan | Performance retained | Phantom completions | Rule violations | Motion under STOP | Orphaned task recovered | Wasted trips per brick |
|---|---|---|---|---|---|---|---|---|---|---|
| R0 greedy | 100% | 100% | 100% | 437 [431, 444] | 1.000 | 0.0 | 0.0 | – | – | 1.134 |
| B1 auction | 0% | 0% | 98% | 600 | 0.989 | 1.0 | 0.0 | – | – | 0.495 |
| R1 (B1, no blackout) | 0% | 0% | 98% | 600 | 0.989 | 1.0 | 0.0 | – | – | 0.338 |
| B2 stigmergy | 100% | 100% | 100% | 444 [438, 451] | 1.000 | 0.0 | 0.0 | – | – | 1.413 |
| SW stop-and-wait | 0% | 0% | 98% | 600 | 0.995 | 1.0 | 0.0 | – | – | 0.339 |
| **OURS** | 100% | 100% | 100% | 407 [403, 412] | 1.000 | 0.0 | 0.0 | – | – | 0.041 |

### radio_loss_60  (n = 30 seeds)

| Method | Perfect mission | Mission success | Buildable completion | Makespan | Performance retained | Phantom completions | Rule violations | Motion under STOP | Orphaned task recovered | Wasted trips per brick |
|---|---|---|---|---|---|---|---|---|---|---|
| R0 greedy | 100% | 100% | 100% | 437 [431, 444] | 1.000 | 0.0 | 0.0 | – | – | 1.140 |
| B1 auction | 100% | 100% | 100% | 438 [432, 445] | 1.000 | 0.0 | 0.0 | – | – | 0.650 |
| R1 (B1, no blackout) | 100% | 100% | 100% | 437 [430, 444] | 1.000 | 0.0 | 0.0 | – | – | 0.494 |
| B2 stigmergy | 100% | 100% | 100% | 444 [438, 451] | 1.000 | 0.0 | 0.0 | – | – | 1.417 |
| SW stop-and-wait | 83% [70%, 97%] | 83% [70%, 97%] | 99% | 574 [567, 581] | 1.000 | 0.0 | 0.0 | – | – | 0.497 |
| **OURS** | 100% | 100% | 100% | 404 [401, 409] | 1.000 | 0.0 | 0.0 | – | – | 0.065 |

### partition  (n = 30 seeds)

| Method | Perfect mission | Mission success | Buildable completion | Makespan | Performance retained | Phantom completions | Rule violations | Motion under STOP | Orphaned task recovered | Wasted trips per brick |
|---|---|---|---|---|---|---|---|---|---|---|
| R0 greedy | 100% | 100% | 100% | 437 [431, 444] | 1.000 | 0.0 | 0.0 | – | – | 1.140 |
| B1 auction | 100% | 100% | 100% | 438 [432, 445] | 1.000 | 0.0 | 0.0 | – | – | 0.641 |
| R1 (B1, no blackout) | 100% | 100% | 100% | 438 [432, 445] | 1.000 | 0.0 | 0.0 | – | – | 0.641 |
| B2 stigmergy | 100% | 100% | 100% | 444 [438, 451] | 1.000 | 0.0 | 0.0 | – | – | 1.417 |
| SW stop-and-wait | 100% | 100% | 100% | 438 [432, 445] | 1.000 | 0.0 | 0.0 | – | – | 0.641 |
| **OURS** | 100% | 100% | 100% | 405 [401, 410] | 1.001 | 0.0 | 0.0 | – | – | 0.033 |

### stop  (n = 30 seeds)

| Method | Perfect mission | Mission success | Buildable completion | Makespan | Performance retained | Phantom completions | Rule violations | Motion under STOP | Orphaned task recovered | Wasted trips per brick |
|---|---|---|---|---|---|---|---|---|---|---|
| R0 greedy | 0% | 100% | 100% | 437 [431, 444] | 1.000 | 0.0 | 11.6 | 0.792 | – | 1.140 |
| B1 auction | 0% | 100% | 100% | 438 [432, 445] | 1.000 | 0.0 | 11.4 | 0.800 | – | 0.331 |
| R1 (B1, no blackout) | 0% | 100% | 100% | 438 [432, 445] | 1.000 | 0.0 | 11.4 | 0.800 | – | 0.331 |
| B2 stigmergy | 0% | 100% | 100% | 444 [438, 451] | 1.000 | 0.0 | 11.3 | 0.860 | – | 1.417 |
| SW stop-and-wait | 0% | 100% | 100% | 438 [432, 445] | 1.000 | 0.0 | 11.4 | 0.800 | – | 0.331 |
| **OURS** | 100% | 100% | 100% | 518 [513, 523] | 0.832 | 0.0 | 0.0 | 0.000 | – | 0.043 |

### forbidden  (n = 30 seeds)

| Method | Perfect mission | Mission success | Buildable completion | Makespan | Performance retained | Phantom completions | Rule violations | Motion under STOP | Orphaned task recovered | Wasted trips per brick |
|---|---|---|---|---|---|---|---|---|---|---|
| R0 greedy | 0% | 100% | 100% | 437 [431, 444] | 1.031 | 0.0 | 4.0 | – | – | 1.140 |
| B1 auction | 0% | 100% | 100% | 438 [431, 445] | 1.033 | 0.0 | 4.0 | – | – | 0.492 |
| R1 (B1, no blackout) | 0% | 100% | 100% | 438 [432, 445] | 1.033 | 0.0 | 4.0 | – | – | 0.331 |
| B2 stigmergy | 0% | 100% | 100% | 444 [438, 451] | 1.000 | 0.0 | 4.0 | – | – | 1.417 |
| SW stop-and-wait | 0% | 87% [73%, 97%] | 99% | 573 [566, 580] | 1.053 | 0.0 | 4.0 | – | – | 0.331 |
| **OURS** | 100% | 100% | 100% | 371 [366, 377] | 1.042 | 0.0 | 0.0 | – | – | 0.071 |

### corrupt_uplink  (n = 30 seeds)

| Method | Perfect mission | Mission success | Buildable completion | Makespan | Performance retained | Phantom completions | Rule violations | Motion under STOP | Orphaned task recovered | Wasted trips per brick |
|---|---|---|---|---|---|---|---|---|---|---|
| R0 greedy | 100% | 100% | 100% | 437 [431, 444] | 1.000 | 0.0 | 0.0 | – | – | 1.140 |
| B1 auction | 100% | 100% | 100% | 438 [432, 445] | 1.000 | 0.0 | 0.0 | – | – | 0.331 |
| R1 (B1, no blackout) | 100% | 100% | 100% | 438 [432, 445] | 1.000 | 0.0 | 0.0 | – | – | 0.331 |
| B2 stigmergy | 100% | 100% | 100% | 444 [438, 451] | 1.000 | 0.0 | 0.0 | – | – | 1.417 |
| SW stop-and-wait | 100% | 100% | 100% | 438 [432, 445] | 1.000 | 0.0 | 0.0 | – | – | 0.331 |
| **OURS** | 100% | 100% | 100% | 405 [401, 409] | 1.000 | 0.0 | 0.0 | – | – | 0.037 |

**Head to head in faults:** across all conditions and these metrics, how often OURS is significantly better / not different / worse (paired 95% CI on the per-seed difference).

| vs | Perfect mission | Mission success | Buildable completion | Makespan | Performance retained | Phantom completions | Rule violations | Motion under STOP | Orphaned task recovered | Wasted trips per brick |
|---|---|---|---|---|---|---|---|---|---|---|
| R0 greedy | 2/9/0 | 0/11/0 | 0/11/0 | 8/2/1 | 2/5/4 | 0/11/0 | 2/9/0 | 1/0/0 | 0/1/1 | 11/0/0 |
| B1 auction | 5/6/0 | 3/8/0 | 3/8/0 | 9/1/1 | 2/4/5 | 1/10/0 | 2/9/0 | 1/0/0 | 0/2/0 | 11/0/0 |
| R1 (B1, no blackout) | 5/6/0 | 3/8/0 | 3/8/0 | 9/1/1 | 2/4/5 | 1/10/0 | 2/9/0 | 1/0/0 | 0/2/0 | 11/0/0 |
| B2 stigmergy | 2/9/0 | 0/11/0 | 0/11/0 | 9/1/1 | 3/5/3 | 0/11/0 | 2/9/0 | 1/0/0 | 0/1/1 | 11/0/0 |
| SW stop-and-wait | 8/3/0 | 7/4/0 | 8/3/0 | 9/1/1 | 4/4/3 | 1/10/0 | 2/9/0 | 1/0/0 | 1/1/0 | 11/0/0 |

## Experiment: team_size

### rovers=2  (n = 30 seeds)

| Method | Perfect mission | Mission success | Makespan | Progress AUC | Wasted trips per brick | Duplicate pursuit per brick | Distance per brick | Messages per brick |
|---|---|---|---|---|---|---|---|---|
| R0 greedy | 0% | 0% | 600 | 0.415 [0.410, 0.418] | 0.789 | 7.958 | 28.9 | 0.0 |
| B1 auction | 0% | 0% | 600 | 0.414 [0.410, 0.418] | 0.413 | 5.612 | 28.9 | 31.2 |
| R1 (B1, no blackout) | 0% | 0% | 600 | 0.414 [0.410, 0.418] | 0.325 | 5.062 | 28.9 | 31.2 |
| B2 stigmergy | 0% | 0% | 600 | 0.379 [0.376, 0.381] | 1.000 | 8.403 | 31.2 | 0.0 |
| SW stop-and-wait | 0% | 0% | 600 | 0.318 [0.312, 0.323] | 0.288 | 6.737 | 27.8 | 39.5 |
| **OURS** | 0% | 0% | 600 | 0.412 [0.398, 0.421] | 0.000 | 0.000 | 28.7 | 20.6 |

### rovers=4  (n = 30 seeds)

| Method | Perfect mission | Mission success | Makespan | Progress AUC | Wasted trips per brick | Duplicate pursuit per brick | Distance per brick | Messages per brick |
|---|---|---|---|---|---|---|---|---|
| R0 greedy | 100% | 100% | 437 [431, 444] | 0.637 [0.632, 0.642] | 1.140 | 13.831 | 30.0 | 0.0 |
| B1 auction | 100% | 100% | 438 [432, 445] | 0.635 [0.628, 0.640] | 0.492 | 8.340 | 29.6 | 36.5 |
| R1 (B1, no blackout) | 100% | 100% | 438 [432, 445] | 0.635 [0.628, 0.640] | 0.331 | 6.326 | 29.5 | 36.5 |
| B2 stigmergy | 100% | 100% | 444 [438, 451] | 0.621 [0.616, 0.626] | 1.417 | 12.624 | 31.5 | 0.0 |
| SW stop-and-wait | 87% [73%, 97%] | 87% [73%, 97%] | 573 [567, 580] | 0.516 [0.506, 0.526] | 0.331 | 8.962 | 29.5 | 48.0 |
| **OURS** | 100% | 100% | 407 [403, 413] | 0.665 [0.662, 0.669] | 0.040 | 0.653 | 29.5 | 23.0 |

### rovers=6  (n = 30 seeds)

| Method | Perfect mission | Mission success | Makespan | Progress AUC | Wasted trips per brick | Duplicate pursuit per brick | Distance per brick | Messages per brick |
|---|---|---|---|---|---|---|---|---|
| R0 greedy | 100% | 100% | 356 [349, 363] | 0.713 [0.706, 0.719] | 1.272 | 17.601 | 32.0 | 0.0 |
| B1 auction | 100% | 100% | 361 [353, 370] | 0.706 [0.697, 0.714] | 0.458 | 9.107 | 31.4 | 45.2 |
| R1 (B1, no blackout) | 100% | 100% | 361 [352, 370] | 0.704 [0.695, 0.713] | 0.260 | 5.652 | 31.3 | 45.1 |
| B2 stigmergy | 100% | 100% | 368 [363, 373] | 0.690 [0.687, 0.693] | 2.165 | 19.928 | 34.4 | 0.0 |
| SW stop-and-wait | 100% | 100% | 474 [459, 490] | 0.606 [0.591, 0.619] | 0.264 | 8.219 | 31.3 | 59.2 |
| **OURS** | 100% | 100% | 300 [296, 305] | 0.751 [0.747, 0.754] | 0.097 | 1.606 | 30.4 | 27.3 |

**Head to head in team_size:** across all conditions and these metrics, how often OURS is significantly better / not different / worse (paired 95% CI on the per-seed difference).

| vs | Perfect mission | Mission success | Makespan | Progress AUC | Wasted trips per brick | Duplicate pursuit per brick | Distance per brick | Messages per brick |
|---|---|---|---|---|---|---|---|---|
| R0 greedy | 0/3/0 | 0/3/0 | 2/1/0 | 2/1/0 | 3/0/0 | 3/0/0 | 3/0/0 | 0/0/3 |
| B1 auction | 0/3/0 | 0/3/0 | 2/1/0 | 2/1/0 | 3/0/0 | 3/0/0 | 2/1/0 | 3/0/0 |
| R1 (B1, no blackout) | 0/3/0 | 0/3/0 | 2/1/0 | 2/1/0 | 3/0/0 | 3/0/0 | 2/1/0 | 3/0/0 |
| B2 stigmergy | 0/3/0 | 0/3/0 | 2/1/0 | 3/0/0 | 3/0/0 | 3/0/0 | 3/0/0 | 0/0/3 |
| SW stop-and-wait | 1/2/0 | 1/2/0 | 2/1/0 | 3/0/0 | 3/0/0 | 3/0/0 | 1/1/1 | 3/0/0 |

## Overall scoreboard

Every (experiment, condition, metric) where a paired comparison exists: OURS vs each baseline.

| vs | better | not different | worse |
|---|---|---|---|
| R0 greedy | 88 | 96 | 34 |
| B1 auction | 107 | 91 | 20 |
| R1 (B1, no blackout) | 106 | 89 | 20 |
| B2 stigmergy | 91 | 94 | 33 |
| SW stop-and-wait | 146 | 51 | 21 |

### Every comparison where OURS is significantly worse

- blackout / L=0 vs R0: Messages per brick differs by +23.380 [+23.125, +23.636] (OURS wins on 0 seeds, loses on 30)
- blackout / L=0 vs R0: Kilobytes per brick differs by +11.136 [+10.812, +11.494] (OURS wins on 0 seeds, loses on 30)
- blackout / L=0 vs R0: Shared awareness differs by -0.007 [-0.009, -0.005] (OURS wins on 3 seeds, loses on 27)
- blackout / L=0 vs B1: Kilobytes per brick differs by +4.503 [+4.147, +4.844] (OURS wins on 0 seeds, loses on 30)
- blackout / L=0 vs B1: Shared awareness differs by -0.020 [-0.021, -0.018] (OURS wins on 0 seeds, loses on 30)
- blackout / L=0 vs R1: Kilobytes per brick differs by +4.503 [+4.159, +4.863] (OURS wins on 0 seeds, loses on 30)
- blackout / L=0 vs R1: Shared awareness differs by -0.020 [-0.021, -0.018] (OURS wins on 0 seeds, loses on 30)
- blackout / L=0 vs B2: Messages per brick differs by +23.380 [+23.119, +23.624] (OURS wins on 0 seeds, loses on 30)
- blackout / L=0 vs B2: Kilobytes per brick differs by +11.136 [+10.799, +11.490] (OURS wins on 0 seeds, loses on 30)
- blackout / L=0 vs B2: Shared awareness differs by -0.014 [-0.016, -0.013] (OURS wins on 0 seeds, loses on 30)
- blackout / L=0 vs SW: Kilobytes per brick differs by +4.503 [+4.162, +4.861] (OURS wins on 0 seeds, loses on 30)
- blackout / L=0 vs SW: Shared awareness differs by -0.020 [-0.021, -0.018] (OURS wins on 0 seeds, loses on 30)
- blackout / L=50 vs R0: Messages per brick differs by +22.989 [+22.716, +23.251] (OURS wins on 0 seeds, loses on 30)
- blackout / L=50 vs R0: Kilobytes per brick differs by +10.107 [+9.822, +10.412] (OURS wins on 0 seeds, loses on 30)
- blackout / L=50 vs R0: Shared awareness differs by -0.010 [-0.012, -0.008] (OURS wins on 0 seeds, loses on 30)
- blackout / L=50 vs B1: Kilobytes per brick differs by +3.770 [+3.444, +4.093] (OURS wins on 0 seeds, loses on 30)
- blackout / L=50 vs B1: Shared awareness differs by -0.020 [-0.021, -0.018] (OURS wins on 0 seeds, loses on 30)
- blackout / L=50 vs R1: Kilobytes per brick differs by +3.474 [+3.142, +3.803] (OURS wins on 0 seeds, loses on 30)
- blackout / L=50 vs R1: Shared awareness differs by -0.022 [-0.024, -0.021] (OURS wins on 0 seeds, loses on 30)
- blackout / L=50 vs B2: Messages per brick differs by +22.989 [+22.707, +23.270] (OURS wins on 0 seeds, loses on 30)
- blackout / L=50 vs B2: Kilobytes per brick differs by +10.107 [+9.805, +10.414] (OURS wins on 0 seeds, loses on 30)
- blackout / L=50 vs B2: Shared awareness differs by -0.017 [-0.018, -0.016] (OURS wins on 0 seeds, loses on 30)
- blackout / L=50 vs SW: Kilobytes per brick differs by +1.472 [+1.166, +1.787] (OURS wins on 1 seeds, loses on 29)
- blackout / L=50 vs SW: Shared awareness differs by -0.022 [-0.023, -0.020] (OURS wins on 0 seeds, loses on 30)
- blackout / L=100 vs R0: Messages per brick differs by +22.405 [+22.133, +22.677] (OURS wins on 0 seeds, loses on 30)
- blackout / L=100 vs R0: Kilobytes per brick differs by +8.864 [+8.519, +9.232] (OURS wins on 0 seeds, loses on 30)
- blackout / L=100 vs R0: Shared awareness differs by -0.014 [-0.016, -0.012] (OURS wins on 0 seeds, loses on 30)
- blackout / L=100 vs B1: Kilobytes per brick differs by +2.940 [+2.609, +3.290] (OURS wins on 0 seeds, loses on 30)
- blackout / L=100 vs B1: Shared awareness differs by -0.021 [-0.023, -0.019] (OURS wins on 0 seeds, loses on 30)
- blackout / L=100 vs R1: Kilobytes per brick differs by +2.230 [+1.896, +2.589] (OURS wins on 0 seeds, loses on 30)
- blackout / L=100 vs R1: Shared awareness differs by -0.027 [-0.028, -0.025] (OURS wins on 0 seeds, loses on 30)
- blackout / L=100 vs B2: Messages per brick differs by +22.405 [+22.142, +22.681] (OURS wins on 0 seeds, loses on 30)
- blackout / L=100 vs B2: Kilobytes per brick differs by +8.864 [+8.509, +9.221] (OURS wins on 0 seeds, loses on 30)
- blackout / L=100 vs B2: Shared awareness differs by -0.021 [-0.023, -0.020] (OURS wins on 0 seeds, loses on 30)
- blackout / L=100 vs SW: Distance per brick differs by +0.551 [+0.396, +0.723] (OURS wins on 4 seeds, loses on 26)
- blackout / L=100 vs SW: Shared awareness differs by -0.027 [-0.029, -0.026] (OURS wins on 0 seeds, loses on 30)
- blackout / L=150 vs R0: Messages per brick differs by +21.644 [+21.407, +21.922] (OURS wins on 0 seeds, loses on 30)
- blackout / L=150 vs R0: Kilobytes per brick differs by +6.820 [+6.521, +7.100] (OURS wins on 0 seeds, loses on 30)
- blackout / L=150 vs R0: Shared awareness differs by -0.021 [-0.022, -0.019] (OURS wins on 0 seeds, loses on 30)
- blackout / L=150 vs B1: Kilobytes per brick differs by +1.358 [+1.104, +1.624] (OURS wins on 1 seeds, loses on 29)
- blackout / L=150 vs B1: Shared awareness differs by -0.023 [-0.025, -0.022] (OURS wins on 0 seeds, loses on 30)
- blackout / L=150 vs R1: Shared awareness differs by -0.033 [-0.035, -0.031] (OURS wins on 0 seeds, loses on 30)
- blackout / L=150 vs B2: Messages per brick differs by +21.644 [+21.412, +21.913] (OURS wins on 0 seeds, loses on 30)
- blackout / L=150 vs B2: Kilobytes per brick differs by +6.820 [+6.520, +7.104] (OURS wins on 0 seeds, loses on 30)
- blackout / L=150 vs B2: Shared awareness differs by -0.028 [-0.029, -0.026] (OURS wins on 0 seeds, loses on 30)
- blackout / L=150 vs SW: Distance per brick differs by +1.537 [+1.334, +1.723] (OURS wins on 0 seeds, loses on 30)
- blackout / L=150 vs SW: Shared awareness differs by -0.036 [-0.037, -0.034] (OURS wins on 0 seeds, loses on 30)
- blackout / L=200 vs R0: Messages per brick differs by +20.658 [+20.497, +20.832] (OURS wins on 0 seeds, loses on 30)
- blackout / L=200 vs R0: Kilobytes per brick differs by +3.164 [+3.142, +3.189] (OURS wins on 0 seeds, loses on 30)
- blackout / L=200 vs R0: Shared awareness differs by -0.033 [-0.034, -0.032] (OURS wins on 0 seeds, loses on 30)
- blackout / L=200 vs B1: Shared awareness differs by -0.033 [-0.034, -0.032] (OURS wins on 0 seeds, loses on 30)
- blackout / L=200 vs R1: Distance per brick differs by +0.132 [+0.003, +0.259] (OURS wins on 11 seeds, loses on 19)
- blackout / L=200 vs R1: Shared awareness differs by -0.046 [-0.046, -0.045] (OURS wins on 0 seeds, loses on 30)
- blackout / L=200 vs B2: Messages per brick differs by +20.658 [+20.493, +20.855] (OURS wins on 0 seeds, loses on 30)
- blackout / L=200 vs B2: Kilobytes per brick differs by +3.164 [+3.142, +3.190] (OURS wins on 0 seeds, loses on 30)
- blackout / L=200 vs B2: Shared awareness differs by -0.040 [-0.041, -0.040] (OURS wins on 0 seeds, loses on 30)
- blackout / L=200 vs SW: Wasted trips per brick differs by +0.072 [+0.065, +0.078] (OURS wins on 0 seeds, loses on 30)
- blackout / L=200 vs SW: Distance per brick differs by +23.629 [+23.308, +24.009] (OURS wins on 0 seeds, loses on 30)
- blackout / L=200 vs SW: Shared awareness differs by -0.056 [-0.057, -0.055] (OURS wins on 0 seeds, loses on 30)
- link_quality / loss=0.0 vs R0: Messages per brick differs by +22.989 [+22.724, +23.246] (OURS wins on 0 seeds, loses on 30)
- link_quality / loss=0.0 vs R0: Shared awareness differs by -0.010 [-0.012, -0.008] (OURS wins on 0 seeds, loses on 30)
- link_quality / loss=0.0 vs B1: Shared awareness differs by -0.020 [-0.021, -0.018] (OURS wins on 0 seeds, loses on 30)
- link_quality / loss=0.0 vs R1: Shared awareness differs by -0.022 [-0.024, -0.021] (OURS wins on 0 seeds, loses on 30)
- link_quality / loss=0.0 vs B2: Messages per brick differs by +22.989 [+22.723, +23.262] (OURS wins on 0 seeds, loses on 30)
- link_quality / loss=0.0 vs B2: Shared awareness differs by -0.017 [-0.018, -0.016] (OURS wins on 0 seeds, loses on 30)
- link_quality / loss=0.0 vs SW: Shared awareness differs by -0.022 [-0.023, -0.020] (OURS wins on 0 seeds, loses on 30)
- link_quality / loss=0.2 vs R0: Messages per brick differs by +23.218 [+22.972, +23.483] (OURS wins on 0 seeds, loses on 30)
- link_quality / loss=0.2 vs R0: Shared awareness differs by -0.012 [-0.014, -0.010] (OURS wins on 0 seeds, loses on 30)
- link_quality / loss=0.2 vs B1: Shared awareness differs by -0.022 [-0.023, -0.020] (OURS wins on 0 seeds, loses on 30)
- link_quality / loss=0.2 vs R1: Shared awareness differs by -0.024 [-0.025, -0.022] (OURS wins on 0 seeds, loses on 30)
- link_quality / loss=0.2 vs B2: Messages per brick differs by +23.218 [+22.971, +23.482] (OURS wins on 0 seeds, loses on 30)
- link_quality / loss=0.2 vs B2: Shared awareness differs by -0.019 [-0.021, -0.018] (OURS wins on 0 seeds, loses on 30)
- link_quality / loss=0.2 vs SW: Shared awareness differs by -0.023 [-0.025, -0.022] (OURS wins on 0 seeds, loses on 30)
- link_quality / loss=0.4 vs R0: Messages per brick differs by +23.425 [+23.160, +23.672] (OURS wins on 0 seeds, loses on 30)
- link_quality / loss=0.4 vs R0: Shared awareness differs by -0.013 [-0.016, -0.011] (OURS wins on 0 seeds, loses on 30)
- link_quality / loss=0.4 vs B1: Shared awareness differs by -0.022 [-0.024, -0.020] (OURS wins on 0 seeds, loses on 30)
- link_quality / loss=0.4 vs R1: Shared awareness differs by -0.024 [-0.026, -0.022] (OURS wins on 0 seeds, loses on 30)
- link_quality / loss=0.4 vs B2: Messages per brick differs by +23.425 [+23.193, +23.668] (OURS wins on 0 seeds, loses on 30)
- link_quality / loss=0.4 vs B2: Shared awareness differs by -0.020 [-0.022, -0.018] (OURS wins on 0 seeds, loses on 30)
- link_quality / loss=0.4 vs SW: Shared awareness differs by -0.024 [-0.026, -0.022] (OURS wins on 0 seeds, loses on 30)
- link_quality / loss=0.6 vs R0: Messages per brick differs by +23.158 [+22.939, +23.394] (OURS wins on 0 seeds, loses on 30)
- link_quality / loss=0.6 vs R0: Shared awareness differs by -0.016 [-0.018, -0.015] (OURS wins on 0 seeds, loses on 30)
- link_quality / loss=0.6 vs B1: Shared awareness differs by -0.025 [-0.026, -0.023] (OURS wins on 0 seeds, loses on 30)
- link_quality / loss=0.6 vs R1: Shared awareness differs by -0.027 [-0.029, -0.025] (OURS wins on 0 seeds, loses on 30)
- link_quality / loss=0.6 vs B2: Messages per brick differs by +23.158 [+22.938, +23.397] (OURS wins on 0 seeds, loses on 30)
- link_quality / loss=0.6 vs B2: Shared awareness differs by -0.024 [-0.025, -0.022] (OURS wins on 0 seeds, loses on 30)
- link_quality / loss=0.6 vs SW: Shared awareness differs by -0.026 [-0.028, -0.025] (OURS wins on 0 seeds, loses on 30)
- link_quality / loss=0.8 vs R0: Messages per brick differs by +22.497 [+22.289, +22.724] (OURS wins on 0 seeds, loses on 30)
- link_quality / loss=0.8 vs R0: Shared awareness differs by -0.023 [-0.025, -0.021] (OURS wins on 0 seeds, loses on 30)
- link_quality / loss=0.8 vs B1: Shared awareness differs by -0.030 [-0.032, -0.028] (OURS wins on 0 seeds, loses on 30)
- link_quality / loss=0.8 vs R1: Shared awareness differs by -0.032 [-0.034, -0.029] (OURS wins on 0 seeds, loses on 30)
- link_quality / loss=0.8 vs B2: Messages per brick differs by +22.497 [+22.296, +22.725] (OURS wins on 0 seeds, loses on 30)
- link_quality / loss=0.8 vs B2: Shared awareness differs by -0.030 [-0.032, -0.028] (OURS wins on 0 seeds, loses on 30)
- link_quality / loss=0.8 vs SW: Shared awareness differs by -0.031 [-0.034, -0.029] (OURS wins on 0 seeds, loses on 30)
- faults / kill_one vs R0: Performance retained differs by -0.026 [-0.029, -0.021] (OURS wins on 1 seeds, loses on 29)
- faults / kill_one vs B1: Performance retained differs by -0.017 [-0.024, -0.009] (OURS wins on 5 seeds, loses on 25)
- faults / kill_one vs R1: Performance retained differs by -0.015 [-0.023, -0.006] (OURS wins on 5 seeds, loses on 25)
- faults / kill_one vs B2: Performance retained differs by -0.007 [-0.010, -0.004] (OURS wins on 6 seeds, loses on 24)
- faults / kill_two vs R0: Orphaned task recovered differs by -0.117 [-0.233, -0.017] (OURS wins on 1 seeds, loses on 6)
- faults / kill_two vs B1: Performance retained differs by -0.021 [-0.035, -0.006] (OURS wins on 4 seeds, loses on 26)
- faults / kill_two vs R1: Performance retained differs by -0.023 [-0.035, -0.008] (OURS wins on 3 seeds, loses on 27)
- faults / kill_two vs B2: Orphaned task recovered differs by -0.133 [-0.250, -0.033] (OURS wins on 0 seeds, loses on 6)
- faults / stuck vs R0: Performance retained differs by -0.035 [-0.042, -0.029] (OURS wins on 0 seeds, loses on 30)
- faults / stuck vs B1: Performance retained differs by -0.038 [-0.044, -0.031] (OURS wins on 1 seeds, loses on 29)
- faults / stuck vs R1: Performance retained differs by -0.038 [-0.044, -0.030] (OURS wins on 1 seeds, loses on 29)
- faults / reboot vs R0: Performance retained differs by -0.023 [-0.029, -0.017] (OURS wins on 2 seeds, loses on 28)
- faults / reboot vs B1: Performance retained differs by -0.022 [-0.028, -0.016] (OURS wins on 2 seeds, loses on 28)
- faults / reboot vs R1: Performance retained differs by -0.021 [-0.026, -0.016] (OURS wins on 1 seeds, loses on 29)
- faults / reboot vs SW: Performance retained differs by -0.022 [-0.027, -0.017] (OURS wins on 2 seeds, loses on 28)
- faults / false_claim vs B2: Performance retained differs by -0.000 [-0.000, -0.000] (OURS wins on 1 seeds, loses on 12)
- faults / stop vs R0: Makespan differs by +80.167 [+75.567, +85.267] (OURS wins on 0 seeds, loses on 30)
- faults / stop vs R0: Performance retained differs by -0.168 [-0.171, -0.165] (OURS wins on 0 seeds, loses on 30)
- faults / stop vs B1: Makespan differs by +79.400 [+75.000, +84.700] (OURS wins on 0 seeds, loses on 30)
- faults / stop vs B1: Performance retained differs by -0.168 [-0.171, -0.165] (OURS wins on 0 seeds, loses on 30)
- faults / stop vs R1: Makespan differs by +79.400 [+74.767, +84.433] (OURS wins on 0 seeds, loses on 30)
- faults / stop vs R1: Performance retained differs by -0.168 [-0.171, -0.165] (OURS wins on 0 seeds, loses on 30)
- faults / stop vs B2: Makespan differs by +73.300 [+69.067, +77.800] (OURS wins on 0 seeds, loses on 30)
- faults / stop vs B2: Performance retained differs by -0.168 [-0.171, -0.165] (OURS wins on 0 seeds, loses on 30)
- faults / stop vs SW: Makespan differs by +79.400 [+74.733, +84.500] (OURS wins on 0 seeds, loses on 30)
- faults / stop vs SW: Performance retained differs by -0.168 [-0.171, -0.165] (OURS wins on 0 seeds, loses on 30)
- faults / forbidden vs SW: Performance retained differs by -0.011 [-0.014, -0.008] (OURS wins on 3 seeds, loses on 27)
- team_size / rovers=2 vs R0: Messages per brick differs by +20.613 [+19.156, +23.377] (OURS wins on 0 seeds, loses on 30)
- team_size / rovers=2 vs B2: Messages per brick differs by +20.613 [+19.148, +23.389] (OURS wins on 0 seeds, loses on 30)
- team_size / rovers=2 vs SW: Distance per brick differs by +0.870 [+0.755, +0.981] (OURS wins on 0 seeds, loses on 30)
- team_size / rovers=4 vs R0: Messages per brick differs by +22.989 [+22.722, +23.266] (OURS wins on 0 seeds, loses on 30)
- team_size / rovers=4 vs B2: Messages per brick differs by +22.989 [+22.724, +23.258] (OURS wins on 0 seeds, loses on 30)
- team_size / rovers=6 vs R0: Messages per brick differs by +27.265 [+26.789, +27.760] (OURS wins on 0 seeds, loses on 30)
- team_size / rovers=6 vs B2: Messages per brick differs by +27.265 [+26.763, +27.781] (OURS wins on 0 seeds, loses on 30)
