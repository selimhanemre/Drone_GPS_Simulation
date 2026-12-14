import argparse
import json
import math
import os
import time
from pymavlink import mavutil


def log(msg):
    print(msg, flush=True)


def get_current_position(master):
    """Wait for and return the latest local position (x, y, z) in meters."""
    msg = master.recv_match(type="LOCAL_POSITION_NED", blocking=True, timeout=2.0)
    if msg:
        return msg.x, msg.y, msg.z
    return None


def send_setpoint(master, target_x, target_y, target_z, yaw=0.0):
    """Stream position + yaw setpoint to vehicle using local NED coordinate frame."""
    master.mav.set_position_target_local_ned_send(
        0,
        master.target_system,
        master.target_component,
        mavutil.mavlink.MAV_FRAME_LOCAL_NED,
        0b0000101111111000,  # Control x, y, z, yaw
        target_x,
        target_y,
        target_z,
        0, 0, 0,
        0, 0, 0,
        yaw,
        0,
    )


def set_px4_param(master, name, value):
    """Set a float PX4 parameter via MAVLink."""
    master.mav.param_set_send(
        master.target_system,
        master.target_component,
        name.encode("utf-8"),
        float(value),
        mavutil.mavlink.MAV_PARAM_TYPE_REAL32,
    )
    time.sleep(0.05)


def navigate_to(master, target_x, target_y, target_z, tolerance=0.5, timeout=25.0, yaw=0.0):
    """Stream setpoints until within tolerance radius of target coordinate."""
    start_time = time.time()
    log(f"Navigating to Target: x={target_x:.1f}m, y={target_y:.1f}m, z={target_z:.1f}m (Radius: {tolerance}m)")

    while True:
        send_setpoint(master, target_x, target_y, target_z, yaw=yaw)
        pos = get_current_position(master)
        if pos:
            cur_x, cur_y, cur_z = pos
            dist = math.sqrt((cur_x - target_x) ** 2 + (cur_y - target_y) ** 2 + (cur_z - target_z) ** 2)
            if dist <= tolerance:
                log(f"Reached Target: ({cur_x:.2f}, {cur_y:.2f}, {cur_z:.2f})")
                break

        if (time.time() - start_time) > timeout:
            log(f"Warning: Waypoint timed out after {timeout}s.")
            break

        time.sleep(0.1)


def write_takeoff_marker(marker_path, takeoff_epoch, attack_delay):
    """Atomically write takeoff timestamp JSON for the GNSS injector."""
    if not marker_path:
        return
    tmp_path = f"{marker_path}.tmp"
    with open(tmp_path, "w") as f:
        json.dump({"takeoff_epoch": takeoff_epoch, "attack_delay_sec": attack_delay}, f)
    os.replace(tmp_path, marker_path)
    log(f"[+] Wrote takeoff marker ({takeoff_epoch:.3f}) -> {marker_path}")


def wait_for_liftoff_and_mark(master, marker_path, attack_delay, z_thresh=-0.5, timeout=15.0):
    """Trigger takeoff marker at PX4 liftoff transition (EXTENDED_SYS_STATE) and wait until z <= z_thresh."""
    start = time.time()
    marked = False
    while (time.time() - start) < timeout:
        msg = master.recv_match(type=["EXTENDED_SYS_STATE", "LOCAL_POSITION_NED"], blocking=True, timeout=0.05)
        if not msg:
            continue
        mtype = msg.get_type()
        if not marked:
            if (mtype == "EXTENDED_SYS_STATE" and msg.landed_state != mavutil.mavlink.MAV_LANDED_STATE_ON_GROUND) or (
                mtype == "LOCAL_POSITION_NED" and msg.z <= -0.15
            ):
                write_takeoff_marker(marker_path, time.time(), attack_delay)
                marked = True
        if mtype == "LOCAL_POSITION_NED" and msg.z <= z_thresh:
            if not marked:
                write_takeoff_marker(marker_path, time.time(), attack_delay)
                marked = True
            return True
    if not marked:
        write_takeoff_marker(marker_path, time.time(), attack_delay)
    return False


def execute_box_profile(master):
    """Original 10m x 10m rectangular box mission."""
    waypoints = [
        (10.0, 0.0, -5.0),
        (10.0, 10.0, -5.0),
        (0.0, 10.0, -5.0),
        (0.0, 0.0, -5.0),
    ]
    for wp in waypoints:
        navigate_to(master, target_x=wp[0], target_y=wp[1], target_z=wp[2], tolerance=0.5, timeout=10.0)
        time.sleep(1.0)


def execute_agile_profile(master, duration_sec=48.0):
    """
    Realistic 3D agile figure-8 trajectory with dynamic heading/yaw turns,
    banked lateral accelerations, and smooth altitude climbs/descents.
    """
    log(f"Executing agile 3D figure-8 profile for {duration_sec:.1f}s...")
    t0 = time.time()
    ax = 16.0  # North amplitude (m)
    ay = 12.0  # East amplitude (m)
    omega = 2.0 * math.pi / 24.0  # 24 s per full figure-8 (~5 m/s peak speed)

    while True:
        tau = time.time() - t0
        if tau >= duration_sec:
            break
        # Smooth ramp-in over first 2 seconds
        scale = min(1.0, tau / 2.0)
        x = scale * ax * math.sin(omega * tau)
        y = scale * ay * math.sin(2.0 * omega * tau)
        z = -6.5 - 2.0 * math.sin(omega * tau)  # Altitude varies 4.5 m <-> 8.5 m
        vx_dir = ax * omega * math.cos(omega * tau)
        vy_dir = ay * 2.0 * omega * math.cos(2.0 * omega * tau)
        yaw = math.atan2(vy_dir, vx_dir)

        send_setpoint(master, x, y, z, yaw=yaw)
        _ = master.recv_match(type="LOCAL_POSITION_NED", blocking=False)
        time.sleep(0.05)  # 20 Hz trajectory streaming


def run_flight(profile="box", takeoff_marker=None, attack_delay=30.0):
    log(f"Connecting to PX4 SITL on UDP 14540 (profile={profile})...")
    master = mavutil.mavlink_connection("udpin:0.0.0.0:14540")
    master.wait_heartbeat()
    log("Heartbeat detected.")
    # Stream EXTENDED_SYS_STATE (245) at 50 Hz so takeoff marker locks tightly to vehicle_land_detected.landed==0
    master.mav.command_long_send(
        master.target_system,
        master.target_component,
        mavutil.mavlink.MAV_CMD_SET_MESSAGE_INTERVAL,
        0, 245, 20000, 0, 0, 0, 0, 0,
    )

    if profile == "agile":
        set_px4_param(master, "MPC_XY_VEL_MAX", 6.5)
        set_px4_param(master, "MPC_XY_CRUISE", 5.5)
        set_px4_param(master, "MPC_ACC_HOR", 3.5)
        set_px4_param(master, "MPC_Z_VEL_MAX_UP", 3.0)
        set_px4_param(master, "MPC_Z_VEL_MAX_DN", 2.0)

    # 1. Arm vehicle with explicit COMMAND_ACK verification
    armed = False
    for attempt in range(1, 11):
        log(f"Arming (attempt {attempt}/10)...")
        master.mav.command_long_send(
            master.target_system,
            master.target_component,
            mavutil.mavlink.MAV_CMD_COMPONENT_ARM_DISARM,
            0, 1, 0, 0, 0, 0, 0, 0,
        )
        ack = master.recv_match(type="COMMAND_ACK", blocking=True, timeout=2.0)
        if ack and ack.command == mavutil.mavlink.MAV_CMD_COMPONENT_ARM_DISARM and ack.result == 0:
            log("[+] Arming accepted by PX4.")
            armed = True
            break
        res = ack.result if ack else "no_ack"
        log(f"[-] Arming attempt {attempt} rejected (result={res}); retrying...")
        time.sleep(1.0)
    if not armed:
        raise RuntimeError("Failed to arm PX4 after 10 attempts.")
    time.sleep(1.0)

    # 2. Takeoff to 5 m
    log("Commanding Takeoff to 5m...")
    master.mav.command_long_send(
        master.target_system,
        master.target_component,
        mavutil.mavlink.MAV_CMD_NAV_TAKEOFF,
        0, 0, 0, 0, 0, 0, 0, 5,
    )
    lifted = wait_for_liftoff_and_mark(master, takeoff_marker, attack_delay, z_thresh=-0.5, timeout=15.0)
    if not lifted:
        raise RuntimeError("Vehicle failed to climb past 0.5 m during takeoff.")
    navigate_to(master, target_x=0.0, target_y=0.0, target_z=-5.0, tolerance=0.6, timeout=10.0)

    # 3. Prime Offboard mode
    log("Streaming initial setpoint to prime Offboard mode...")
    for _ in range(15):
        send_setpoint(master, 0.0, 0.0, -5.0)
        time.sleep(0.1)

    master.mav.command_long_send(
        master.target_system,
        master.target_component,
        mavutil.mavlink.MAV_CMD_DO_SET_MODE,
        0,
        mavutil.mavlink.MAV_MODE_FLAG_CUSTOM_MODE_ENABLED,
        6,  # OFFBOARD
        0, 0, 0, 0, 0,
    )
    time.sleep(0.5)

    # 4. Execute requested flight profile
    if profile == "agile":
        execute_agile_profile(master, duration_sec=48.0)
    else:
        execute_box_profile(master)

    # 5. Land
    log("Mission complete. Commanding Land...")
    master.mav.command_long_send(
        master.target_system,
        master.target_component,
        mavutil.mavlink.MAV_CMD_NAV_LAND,
        0, 0, 0, 0, 0, 0, 0, 0,
    )
    time.sleep(3.0)
    log("Landed. Flight routine finished.")


def parse_args():
    parser = argparse.ArgumentParser(description="PX4 Offboard Mission Runner")
    parser.add_argument("--profile", choices=["box", "agile"], default="box")
    parser.add_argument("--takeoff-marker", type=str, default=None, help="Path to JSON marker written at liftoff")
    parser.add_argument("--attack-delay", type=float, default=30.0, help="Seconds after takeoff before attack onset")
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    run_flight(profile=args.profile, takeoff_marker=args.takeoff_marker, attack_delay=args.attack_delay)
