# Red Silence: pitch website and live demo

A presentation website for the project: six full-screen sheets for a two-minute pitch, an appendix for questions,
and a **live side-by-side demo that runs this repository's environment** (`mars_swarm`). Nothing in this folder
changes the environment, the algorithms or the benchmark; it only reads them.

## Run it

- **Windows:** double-click `Start Website.bat`.
- **Anywhere:** `python server.py --open` from this folder.

It needs Python 3, standard library only. The server opens the site in your browser and connects to the
environment in the parent folder. Without the server, `web/index.html` still opens as a pitch, but the demo stays offline.

## Present it

| Key | Does |
|---|---|
| `→` / `PageDown` | next sheet (on the Proof sheet, the first press jumps to the demo panel) |
| `←` / `PageUp` | previous sheet |
| `1`–`6` | jump to a sheet |
| `N` | speaker notes |
| `F` | full screen |
| `T` | dark / light theme |
| `P` | play / pause the demo |

Sheets: Mars → challenges → the July 2026 incident → how it works → proof (live demo and stats) → beyond Mars.
The appendix holds the results in detail, the baselines, every mechanism with a failure map, the fair-test method and sources.

## How the live demo works

- Both arenas run the same scene from `demo.py` with the same seed: ours and a chosen baseline (`B1`, `R1`, `B2`, `R0`, `SW`).
- A session runs the scene with `mars_swarm.harness.run_episode(..., record=True)` and plays the frames back.
- A failure button pressed at tick *t* adds that fault at *t + 1* and runs the episode again. The harness is
  deterministic, so everything up to *t* is identical. Each press takes 1–2 s.
- The counters under each arena (wasted trips, duplicate chases, idle share, rule violations) are rebuilt with the harness's
  own definitions and match each episode's summary.

| Button | Fault |
|---|---|
| Radio blackout | `blackout` override on / off |
| Cut rover links / Split network | `partition` (single rovers / two halves) or `heal` |
| Earth: STOP | `stop` / `resume` |
| Kill, Make stuck, Reboot, Revive / unstick | `kill`, `stuck`, `reboot`, `revive` / `unstuck` |
| Inject false report | `false_done` for an unbuilt slot |
| Corrupt next uplink | `corrupt_uplink` |
| Packet loss slider | `loss` |

Check the bridge without a browser: `python -m bridge.check --method OURS --scenario stop`.

## Stats on the site

`results/results.json` is built from `../results/benchmark/metrics.csv`, `../results/summary.csv` and the seed-0 traces:

```
python -m bridge.build_results
```

Run it again after a new `benchmark.py` / `evaluate.py` run, then restart the server. No number on the site is typed in by hand.

## Files

| Path | What |
|---|---|
| `web/` | the website (`index.html`, `css/`, `js/`); names, methods and scenes in `web/js/config.js` |
| `server.py` | local server: serves `web/` and the `/api` bridge |
| `bridge/team_env.py` | the environment adapter (methods, scenes, failure buttons, frame conversion) |
| `bridge/build_results.py` | builds `results/results.json` from the benchmark output |
| `bridge/record.py` | records a run to a JSON file the site can replay offline (Proof → Recorded run) |
