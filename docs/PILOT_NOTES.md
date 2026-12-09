# Step 9 hard-scenario pilot notes

**Status: pilot in progress; no scenario is frozen or scored.** All observations here are from the original simulated warehouse map. The A/D pilot uses seeds 9001–9005, paired within each of four candidates. These seeds will never enter the scored analysis. The D arm uses the explicitly scripted commissioning `avoid` episode recorded for `warehouse-v1`; it is not a human demonstration.

The candidate fixtures and deterministic obstacle jitter are in [`experiments/fixtures/hard_scenarios/`](../experiments/fixtures/hard_scenarios/) and [`prepare_scenario_world.py`](../scripts/prepare_scenario_world.py). The draft [protocol](../experiments/protocols/mnemos_hard_scenarios.yaml) sets a 0.30 m body-clearance near-miss threshold and a 0.05 m exit hysteresis. A candidate passes the preregistration gate if A fails at least once, has near misses on at least three seeds, or D improves a paired efficiency/clearance metric on at least three seeds by the declared median margin. The primary metric for each kept scenario will be named only after all pilot pairs are audited, before the scored protocol is committed and tagged.

The `preferred_longer_corridor` candidate expresses a corridor preference indirectly with an `avoid` episode near the undesired side. The current Nav2 layer ignores negative `prefer` advice, so this pilot cannot establish efficacy for a direct `prefer` memory. That construct limit will factor into the keep/drop decision and any later claim.

| Candidate | Intended stress | Keep/drop |
| --- | --- | --- |
| Recurring hazard aisle | Repeated parked freight beside the shortest aisle route | Pending full pilot |
| Cost-minimizing-path blockage | Freight at the central route | Pending full pilot |
| Preferred longer corridor | Two stacks favor a clearer alternate side | Pending full pilot |
| Narrow aisle | Two stacks create a 0.90 m gap before jitter | Pending full pilot |

A single integration preflight using A, recurring-hazard seed 9001, timed out after 90 s and 0.754 m of wheel odometry. It observed contact sensing and zero contact events; minimum measured clearance was 0.308 m, with 72 replans and three recovery transitions. This unscored run is imported once into the pilot matrix so seed 9001 is not repeated. It is an early pilot observation, not evidence that D improves the route.

The clearance estimate subtracts a ray-to-body boundary from valid lidar ranges. Lidar is mounted 0.25 m above the floor, so low obstacles can be missed. A null minimum means no valid scan was observed. Replans count nonempty `/plan` publications after the first, including Nav2's normal periodic replanning. Recovery triggers count behavior-tree nodes entering `RUNNING`; a zero means no such transition was observed on that stream. `duration_seconds` is wall time, so it is sensitive to simulator load. Collision counts refer only to observed Gazebo contacts.

Pilot run directory (local, not published as scored results): `results/local/hard-scenarios-pilot-731/`. After completion, `scripts/hard_scenario_study.py report --output results/local/hard-scenarios-pilot-731 --seed 731` writes a reconciled audit, per-trial CSV, and gate summary here for the final keep/drop table.
