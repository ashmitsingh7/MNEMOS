# Next-phase implementation deviations

- The existing suite contains 78 tests rather than the supplied plan's 75. All existing tests remain required.
- Step 5's original execution record still says the measured human gate is open. Appending the next phase does not declare human evidence complete.
- Nav2's velocity smoother caps commands at 0.45 m/s and 1.50 rad/s; the controller's nominal forward speed is 0.25 m/s. The console will read these installed parameters, use nominal speed normally, and reserve the cap for Shift.
- The literal 300 ms key-event watchdog requires repeated keyboard events while holding a key. The console enables pygame key repeat; a missed repeat stops motion and requires a new drive key event. Focus loss clears held keys.
- The appended plan preserves the owner's requirements in a compact execution specification; the earlier plan prefix is unchanged.
