# Step 9 hard-scenario pilot notes

**Status: revised pilot complete; 40 of 40 outcomes reconciled.** All observations here are from one simulated warehouse map. The first A/D pilot design used seeds 9001–9005 and stopped after 15 of 40 trials because every measured run timed out near the first obstacle. Its partial data remains in `results/local/hard-scenarios-pilot-731/` and is not a scored result. The revised pilot used fresh seeds 9011–9015. One interrupted attempt produced no outcome and was rerun as `attempt-2`; the audit reconciles exactly one outcome for every manifest entry. Neither pilot seed range enters the scored analysis. The D arm uses an explicitly scripted commissioning `avoid` episode recorded for `warehouse-v1`, not a human demonstration.

The candidate fixtures and deterministic obstacle jitter are in [`experiments/fixtures/hard_scenarios/`](../experiments/fixtures/hard_scenarios/) and [`prepare_scenario_world.py`](../scripts/prepare_scenario_world.py). The [protocol](../experiments/protocols/mnemos_hard_scenarios.yaml) sets a 0.30 m body-clearance near-miss threshold and a 0.05 m exit hysteresis. A candidate passes the declared pilot gate if A fails at least once, has near misses on at least three seeds, or D improves a paired efficiency/clearance metric on at least three seeds by the declared median margin. Pilot outcomes and the reconciled audit are preserved in [`results/hard-scenarios-pilot/`](../results/hard-scenarios-pilot/).

The `preferred_longer_corridor` candidate expresses a corridor preference indirectly with an `avoid` episode near the undesired side. The current Nav2 layer ignores negative `prefer` advice, so this pilot cannot establish efficacy for a direct `prefer` memory. That construct limit will factor into the keep/drop decision and any later claim.

| Candidate | A goals | D goals | Gate and decision | Frozen primary metric |
| --- | --- | --- | --- | --- |
| Recurring hazard aisle | 5/5 | 5/5 | Drop: no baseline failures, near misses, or qualifying D margin | None |
| Cost-minimizing-path blockage | 5/5 | 5/5 | Keep: D was faster on 3/5 pairs; median wall-time advantage 5.83 s | Duration, with simulator-load caveat |
| Preferred longer corridor | 1/5 | 2/5 | Keep: four baseline failures | Goal success |
| Narrow aisle | 0/5 | 0/5 | Keep: five baseline failures; D also failed all five | Goal success |

The narrow-aisle gate is triggered by **absolute baseline failure**, not by a demonstrated D benefit. It is retained under the declared pilot rule and may yield a null scored result. The blockage gate rests only on wall-clock duration: both arms succeeded in every pilot seed, path lengths were similar, and wall time can vary with simulator load. No pilot finding is presented as a scored effect.

The first design's A recurring-hazard seed 9001 timed out after 90 s and 0.754 m of wheel odometry. The other 14 measured runs showed the same near-start deadlock. Nav2's default inflation radius was 0.45 m while its collision monitor stopped for scans within a 0.55 m circle. The revised pilot moves freight farther from the centerline and uses a separate Nav2 profile with 0.75 m local and global inflation. The production profile is unchanged. This is pilot redesign before any scored run.

The revised design's paired preflight at recurring-hazard seed 9011 reached the goal for both A and D. A took 20.19 s and 3.189 m of odometry; D took 20.78 s and 3.176 m. Both recorded zero near misses and zero observed contacts. This preflight was separate from the completed pilot matrix and is not included in its audit.

The clearance estimate subtracts a ray-to-body boundary from valid lidar ranges. Lidar is mounted 0.25 m above the floor, so low obstacles can be missed. A null minimum means no valid scan was observed. Replans count nonempty `/plan` publications after the first, including Nav2's normal periodic replanning. Recovery triggers count behavior-tree nodes entering `RUNNING`; a zero means no such transition was observed on that stream. `duration_seconds` is wall time, so it is sensitive to simulator load. Collision counts refer only to observed Gazebo contacts.

The full attempt logs and ledger remain in `results/local/hard-scenarios-pilot-v2-731/`. The compact published pilot directory contains the manifest, metadata, per-trial CSV, gate summary, and audit. The scored seeds 2001–2020 remain unused until the protocol commit and tag.
