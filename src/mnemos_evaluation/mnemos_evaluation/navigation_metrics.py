"""Goal-scoped navigation observations for the hard-scenario study."""
from math import cos, isfinite, sin


class NavigationMetrics:
    def __init__(self, near_miss_threshold: float = 0.30):
        if not isfinite(near_miss_threshold) or near_miss_threshold <= 0:
            raise ValueError('near_miss_threshold must be finite and positive')
        self.threshold = near_miss_threshold
        self.reset()

    def reset(self):
        self.minimum_clearance_meters = None
        self.near_miss_count = 0
        self.in_near_miss = False
        self.plan_count = 0
        self.recovery_behavior_count = 0

    @staticmethod
    def _body_boundary_distance(angle: float) -> float:
        """Distance from the lidar at (0.18, 0) to the 0.54 x 0.42 m body edge."""
        dx, dy = cos(angle), sin(angle)
        x_exit = (0.27 - 0.18) / dx if dx > 1e-9 else ((-0.27 - 0.18) / dx if dx < -1e-9 else float('inf'))
        y_exit = 0.21 / abs(dy) if abs(dy) > 1e-9 else float('inf')
        return min(x_exit, y_exit)

    def observe_scan(self, ranges, angle_min, angle_increment, range_min, range_max):
        clearances = [max(0.0, distance - self._body_boundary_distance(angle_min + i * angle_increment))
                      for i, distance in enumerate(ranges)
                      if isfinite(distance) and range_min <= distance <= range_max]
        if not clearances:
            return
        clearance = min(clearances)
        if self.minimum_clearance_meters is None or clearance < self.minimum_clearance_meters:
            self.minimum_clearance_meters = clearance
        if clearance < self.threshold and not self.in_near_miss:
            self.near_miss_count += 1
            self.in_near_miss = True
        elif clearance >= self.threshold + 0.05:
            self.in_near_miss = False

    def observe_plan(self, pose_count: int):
        if pose_count > 0:
            self.plan_count += 1

    @property
    def replan_count(self) -> int:
        return max(0, self.plan_count - 1)

    def observe_behavior_changes(self, changes):
        for change in changes:
            name = change.node_name
            if (change.current_status == 'RUNNING' and change.previous_status != 'RUNNING'
                    and (name.startswith(('Spin', 'BackUp', 'Wait', 'Clear')))):
                self.recovery_behavior_count += 1
