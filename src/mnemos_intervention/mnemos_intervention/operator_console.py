"""Lidar operator display and key-state control; never subscribes to memory advice."""
import argparse
import json
import math
from pathlib import Path
import statistics
import subprocess
import time

UI_VERSION = 'lidar-fpv-1'


def columns(ranges, angle_min, increment, maximum, count=200):
    """Project forward lidar beams, preserving open space and narrow gaps."""
    values = [maximum] * count
    half = math.radians(50)
    for index, value in enumerate(ranges):
        angle = angle_min + index * increment
        if abs(angle) > half:
            continue
        column = min(count - 1, max(0, int((half - angle) / (2 * half) * count)))
        if math.isfinite(value) and value > 0:
            values[column] = min(values[column], value)
    smooth = [statistics.median(values[max(0, i-1):min(count, i+2)]) for i in range(count)]
    return [0.0 if r >= maximum else min(0.95, max(0.02, 0.3 / max(r, .05))) for r in smooth]


class Controls:
    def __init__(self, nominal=.25, linear_cap=.45, angular_cap=1.5,
                 linear_accel=.8, angular_accel=2., watchdog=.3):
        self.nominal, self.linear_cap, self.angular_cap = nominal, linear_cap, angular_cap
        self.linear_accel, self.angular_accel, self.watchdog = linear_accel, angular_accel, watchdog
        self.keys = set()
        self.active = False
        self.focused = True
        self.last_event = float('-inf')
        self.linear = self.angular = 0.

    def event(self, key, down, now):
        if key == 'r' and down:
            self.active = False
            self.keys.clear()
        elif key in ('w', 's', 'a', 'd', 'space', 'shift'):
            self.last_event = now
            if down:
                self.keys.add(key)
                if key != 'shift':
                    self.active = True
            else:
                self.keys.discard(key)

    def focus(self, focused):
        self.focused = focused
        if not focused:
            self.keys.clear()
            self.linear = self.angular = 0.

    def step(self, now, dt):
        if not self.focused or now - self.last_event > self.watchdog:
            self.keys.clear()
            self.linear = self.angular = 0.
            return 0., 0.
        if not self.active or 'space' in self.keys or not self.keys.intersection(('w','s','a','d')):
            self.linear = self.angular = 0.
            return 0., 0.
        speed = self.linear_cap if 'shift' in self.keys else self.nominal
        target_l = speed * (int('w' in self.keys) - int('s' in self.keys))
        target_a = self.angular_cap * (int('a' in self.keys) - int('d' in self.keys))
        dt = min(.1, max(0., dt))
        self.linear += max(-self.linear_accel*dt, min(self.linear_accel*dt, target_l-self.linear))
        self.angular += max(-self.angular_accel*dt, min(self.angular_accel*dt, target_a-self.angular))
        self.linear = max(-self.linear_cap, min(self.linear_cap, self.linear))
        self.angular = max(-self.angular_cap, min(self.angular_cap, self.angular))
        return self.linear, self.angular


def render(screen, scan, control, status='unavailable', threshold=.35):
    import pygame
    width, height = screen.get_size()
    for y in range(height):
        shade = int(18 + 28 * abs(y-height/2)/(height/2))
        pygame.draw.line(screen, (shade, shade+5, shade+10), (0,y), (width,y))
    pygame.draw.line(screen, (90,110,125), (0,height//2), (width,height//2))
    if scan:
        bars = columns(scan.ranges, scan.angle_min, scan.angle_increment, scan.range_max)
        for i, size in enumerate(bars):
            h = int(size*height)
            shade = int(65+170*size)
            pygame.draw.rect(screen, (shade//2,shade,shade), (i*width/len(bars),(height-h)/2,width/len(bars)+1,h))
        center, radius = (width-100,110), 75
        pygame.draw.circle(screen, (10,20,30), center, radius)
        pygame.draw.circle(screen, (100,130,150), center, radius, 1)
        for i,r in enumerate(scan.ranges):
            if not math.isfinite(r) or r <= 0: continue
            a=scan.angle_min+i*scan.angle_increment
            d=min(radius,r/max(scan.range_max,.1)*radius)
            pygame.draw.circle(screen,(70,220,180),(int(center[0]-math.sin(a)*d),int(center[1]-math.cos(a)*d)),1)
        pygame.draw.line(screen,(255,255,255),center,(center[0],center[1]-12),2)
        if any(math.isfinite(r) and 0 < r < threshold for r in scan.ranges):
            pygame.draw.rect(screen,(255,40,40),screen.get_rect(),6)
    font=pygame.font.Font(None,26)
    text=f'{"HUMAN" if control.active else "AUTO"}  v={control.linear:.2f} m/s  w={control.angular:.2f} rad/s  Goal: {status}'
    screen.blit(font.render(text,True,(255,255,255)),(14,height-50))
    screen.blit(font.render('WASD drive | Shift boost | Space stop | R release | Esc quit',True,(220,220,220)),(14,height-25))


def run_console(trial=None, bag=None, scripted_action=None, linear_accel=.8, angular_accel=2., watchdog=.3, threshold=.35):
    import pygame
    import rclpy
    import yaml
    from ament_index_python.packages import get_package_share_directory
    from geometry_msgs.msg import Twist
    from sensor_msgs.msg import LaserScan
    from std_msgs.msg import Bool
    from action_msgs.msg import GoalStatusArray
    from rclpy.qos import qos_profile_sensor_data
    config=yaml.safe_load((Path(get_package_share_directory('mnemos_bringup'))/'config/nav2_params.yaml').read_text())
    caps=config['velocity_smoother']['ros__parameters']['max_velocity']
    nominal=config['controller_server']['ros__parameters']['FollowPath']['desired_linear_vel']
    controls=Controls(nominal,caps[0],caps[2],linear_accel,angular_accel,watchdog)
    rclpy.init()
    node=rclpy.create_node('operator_console')
    command=node.create_publisher(Twist,'/cmd_vel_human',10)
    override=node.create_publisher(Bool,'/mnemos/human_override',10)
    state={'scan':None,'goal':'unavailable','moving':False}
    node.create_subscription(LaserScan,'/scan',lambda m: state.update(scan=m),qos_profile_sensor_data)
    node.create_subscription(Twist,'/cmd_vel_autonomy',lambda m: state.update(moving=m.linear.x>(.08 if scripted_action=='avoid-blockage' else .14)),10)
    node.create_subscription(GoalStatusArray,'/navigate_to_pose/_action/status',lambda m: state.update(goal=str(m.status_list[-1].status) if m.status_list else 'idle'),10)
    pygame.init()
    screen=pygame.display.set_mode((1000,600))
    pygame.display.set_caption('MNEMOS operator console')
    pygame.key.set_repeat(100,80)
    clock=pygame.time.Clock()
    start=None
    released=False
    previous=time.monotonic()
    try:
        while rclpy.ok() and (trial is None or trial.poll() is None):
            if bag is not None and bag.poll() is not None: raise RuntimeError('Bag recorder stopped early')
            rclpy.spin_once(node,timeout_sec=0.)
            now=time.monotonic()
            near = state['scan'] is not None and any(math.isfinite(r) and 0 < r < .62 for r in state['scan'].ranges)
            if scripted_action and state['moving'] and start is None and (scripted_action != 'avoid-blockage' or near): start=now
            if start is not None and not released:
                key=pygame.K_SPACE if scripted_action=='wait' else pygame.K_a
                if now-start<1.5:
                    pygame.event.post(pygame.event.Event(pygame.KEYDOWN,key=key))
                else:
                    pygame.event.post(pygame.event.Event(pygame.KEYUP,key=key))
                    pygame.event.post(pygame.event.Event(pygame.KEYDOWN,key=pygame.K_r))
                    released=True
            for event in pygame.event.get():
                if event.type==pygame.QUIT or (event.type==pygame.KEYDOWN and event.key==pygame.K_ESCAPE): return 130
                if event.type==pygame.WINDOWFOCUSLOST: controls.focus(False)
                if event.type==pygame.WINDOWFOCUSGAINED: controls.focus(True)
                if event.type in (pygame.KEYDOWN,pygame.KEYUP):
                    key='shift' if event.key in (pygame.K_LSHIFT,pygame.K_RSHIFT) else pygame.key.name(event.key)
                    controls.event(key,event.type==pygame.KEYDOWN,now)
            linear,angular=controls.step(now,now-previous)
            previous=now
            msg=Twist(); msg.linear.x=linear; msg.angular.z=angular
            command.publish(msg); override.publish(Bool(data=controls.active))
            render(screen,state['scan'],controls,state['goal'],threshold)
            pygame.display.flip(); clock.tick(30)
        return trial.returncode if trial else 0
    finally:
        command.publish(Twist()); override.publish(Bool(data=False))
        node.destroy_node(); rclpy.shutdown(); pygame.quit()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seed',type=int,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--linear-accel',type=float,default=.8)
    parser.add_argument('--angular-accel',type=float,default=2.)
    parser.add_argument('--watchdog',type=float,default=.3)
    parser.add_argument('--proximity-threshold',type=float,default=.35)
    args=parser.parse_args()
    if args.seed<0 or any(not math.isfinite(v) or v<=0 for v in (args.linear_accel,args.angular_accel,args.watchdog,args.proximity_threshold)):
        parser.error('seed must be nonnegative and parameters finite and positive')
    args.output.mkdir(parents=True,exist_ok=False)
    revision=subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip()
    (args.output/'metadata.json').write_text(json.dumps(dict(seed=args.seed,git_revision=revision,ui_version=UI_VERSION,ui_mode='lidar_fpv'))+'\n')
    return run_console(linear_accel=args.linear_accel,angular_accel=args.angular_accel,watchdog=args.watchdog,threshold=args.proximity_threshold)
