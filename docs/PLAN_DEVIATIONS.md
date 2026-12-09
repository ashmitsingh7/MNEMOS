# Next-phase implementation deviations

- The existing suite contains 78 tests rather than the supplied plan's 75. All existing tests remain required.
- Step 5's original execution record still says the measured human gate is open. Appending the next phase does not declare human evidence complete.
- Nav2's velocity smoother caps commands at 0.45 m/s and 1.50 rad/s; the controller's nominal forward speed is 0.25 m/s. The console will read these installed parameters, use nominal speed normally, and reserve the cap for Shift.
- The literal 300 ms key-event watchdog requires repeated keyboard events while holding a key. The console enables pygame key repeat; a missed repeat stops motion and requires a new drive key event. Focus loss clears held keys.
- The appended plan preserves the owner's requirements in a compact execution specification; the earlier plan prefix is unchanged.
- Step 8's optional camera overlay is deferred; the lidar display and radar are implemented.
- Added an ignored `results/local/COLCON_IGNORE` so the required plain colcon command does not discover the old isolated runtime checkout as a duplicate package.
- Archives also exclude `outputs/` itself to avoid recursively embedding previous archives.
- Step 8's synthetic key sequence produced one episode classified as `wait`. The navigation goal timed out at 120 s, with one intervention and zero observed contacts. The episode-capture exit criterion passed; this run is not navigation-success or human-accuracy evidence.
- Following the owner's request after the Step 8 manual session, added an AWS warehouse asset port before Step 9. This is an environment integration smoke check, not completion of Step 12 or a scored new research study. Original frozen worlds/results are preserved; the new map session is `aws-warehouse-v1`.
- At Step 9 start the current suite contains 89 tests, not the plan's historical count of 75. The original warehouse has `goal.json` but no `initial_pose.json`; the hard-scenario fixtures add an explicit initial pose while the runner still accepts its existing `--initial-pose` argument.
- The existing trial ledger has no minimum-clearance, near-miss, replan, or recovery columns. Step 9 adds nullable columns and measures them during each navigation goal. Older results remain read-only and retain unknown values for those fields.
- The Step 9 commissioning prior contains one scripted `avoid` episode, not a `prefer` episode. The current costmap layer acts on positive avoidance advice; a negative preference does not lower cost. The preferred-corridor candidate therefore tests an indirect preference (avoid the less desired corridor) during the pilot, not direct `prefer`-episode route control. Any scored interpretation must retain that scope.
