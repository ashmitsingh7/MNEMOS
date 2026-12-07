# Operator console

Capture a warehouse session with `python3 scripts/capture_operator.py results/local/operator-2001 --seed 2001 --ui lidar_fpv` after sourcing ROS and the workspace. The lidar console is the default. Use `--ui terminal` for the original terminal workflow.

W/S move forward/back, A/D turn, Shift boosts to Nav2's smoother limit, Space stops immediately, R releases the override, and Escape closes the session. Key release stops motion when no driving keys remain. Focus loss or 300 ms without a driving-key event stops motion and clears held keys. Key repeat supplies events while a key is held; new input is required after a watchdog stop. No memory advice is displayed.

The forward view covers ±50 degrees; the inset covers the full scan. Open or invalid ranges render as open space. The red border warns of a positive finite return below 0.35 m. Goal status uses the NavigateToPose action status code when available. This is a lidar projection, not a camera image or a reconstructed 3D scene.

The standalone node takes `--seed`, `--output`, `--linear-accel` (0.8 m/s²), `--angular-accel` (2 rad/s²), `--watchdog` (0.3 s), and `--proximity-threshold` (0.35 m). Output directories must be fresh. Nav2's installed YAML supplies nominal speed and caps. Capture retains its bag, episode DB, ledger, and session metadata, adding `ui_mode`, `ui_version`, and git revision.

For a synthetic rehearsal use `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy python3 scripts/capture_operator.py results/local/console-smoke-2001 --seed 2001 --ui lidar_fpv --scripted-check turn --headless`. It posts pygame key events after autonomous motion starts. This is synthetic evidence, not a human demonstration.

The optional camera overlay is deferred. Human velocity still enters the existing arbiter directly; lidar proximity warnings do not add autonomous collision monitoring to human commands.
