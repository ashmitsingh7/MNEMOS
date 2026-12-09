# AWS warehouse AMR demo

[Watch the narrated mission](media/aws-warehouse-demo.mp4?raw=true) · [Download captions](media/aws-warehouse-demo.srt) · [View the compact carrier model](AMR_MODEL.md)

The video records one continuous, headless Gazebo Harmonic run in the bundled AWS Small Warehouse port. Seed `8007` drives the compact MNEMOS carrier from `(0, 0)` to `(0, 4)`, then `(0, -4)`, then back to `(0, 0)` in the `aws-warehouse-v1` map session. It combines the onboard RGB feed, four external camera angles, the occupancy grid, the live Nav2 global plan, estimated pose, odometry speed, and the adviser's published decision. The replay can speed up or pause simulation time for narration; the on-screen simulation clock shows the source time.

The three navigation actions succeeded. Wheel odometry totals **15.96 m**. Gazebo contact sensing was active on each leg, and the ledger records **zero collision events** and **zero human overrides**. This is an engineering demonstration, not a scored or preregistered study. Its numbers are specific to this simulation run.

There was no matching memory episode in the new map session. The adviser published `abstain` throughout, and the memory cost bias remained zero. The video therefore demonstrates normal Nav2 traversal and MNEMOS's guarded abstention in a new environment. The [earlier warehouse memory route comparison](media/memory-route-comparison.mp4?raw=true) shows a validated memory affecting a route in the original benchmark map; those are separate runs and environments. Neither video proves a navigation benefit from memory on the AWS map.

The [run report](../results/aws-warehouse-demo/report.json) records the seed, source revision and model hashes, three trial identifiers, measured outcomes, sensor stream counts, and video hash. Camera frames and raw telemetry are retained locally under `results/local/aws-warehouse-film/take3/` and excluded from Git due to size. The bundled [environment notes](REALISTIC_WAREHOUSE.md) describe the AWS asset license and map limitations.
