"""Hand-keyed sprint cycle (bake_params "cycle": "sprint"), used by bake_cygames.py and bake_mixamo.py
instead of the Unity muscle curves.

One stride = phase 0..1 (36 baked frames). Phase 0 = left foot touchdown; the right leg is the same
curve half a stride later. Joint angles in degrees, sagittal plane, measured in WORLD terms:
  hip   + = thigh forward of vertical      knee  + = bend
  ankle + = toes down (plantar flexion)    arm   + = upper arm forward of vertical
  elbow   = bend (90 = right angle)
Keys follow sprinting biomechanics and the reference video (referencia_video): short stance (~22 %
of the stride per foot, so two flight phases), knee drive up to ~70 deg, heel kicked up to the
buttocks in recovery (~125 deg knee), arms pumping opposite the legs with the elbow near 90 deg
(closing in front, opening behind), torso leaning ~30 deg with the head looking ahead.
"""
import math

# (phase, value) keys, periodic. Left leg; phase 0 = touchdown, toe-off at 0.22.
HIP = [(0.00, 32.0), (0.10, 8.0), (0.22, -24.0), (0.30, -30.0), (0.42, -8.0),
       (0.58, 45.0), (0.72, 68.0), (0.86, 55.0)]
KNEE = [(0.00, 18.0), (0.08, 40.0), (0.22, 20.0), (0.34, 75.0), (0.46, 122.0),
        (0.58, 118.0), (0.72, 80.0), (0.86, 30.0), (0.95, 16.0)]
ANKLE = [(0.00, 0.0), (0.08, -14.0), (0.22, 32.0), (0.34, 28.0), (0.55, 14.0), (0.80, 4.0)]
STANCE = 0.22          # per foot; flights are [0.22, 0.5) and [0.72, 1.0)

# Arms (degrees, world terms): upper arm = ARM_GAIN * (opposite thigh - 16), clamped
ARM_GAIN, ARM_FWD, ARM_BACK = 1.45, 82.0, -58.0
ARM_LAG = 0.03         # of a stride
ELBOW_MID, ELBOW_VAR = 92.0, 0.38
# Hands: loose fist. Curl per finger segment (proximal, middle, distal); pinky/ring curl a bit more.
FINGER_CURL = (55.0, 75.0, 55.0)
FINGER_SCALE = {"Index": 0.85, "Middle": 1.0, "Ring": 1.08, "Pinky": 1.15}
THUMB_CURL = (18.0, 25.0, 20.0)


def keyed(keys, p):
    """Periodic Catmull-Rom through (phase, value) keys."""
    p %= 1.0
    n = len(keys)
    i = max([k for k in range(n) if keys[k][0] <= p], default=n - 1)
    t0 = keys[i][0]
    t1 = keys[(i + 1) % n][0] + (1.0 if i == n - 1 else 0.0)
    pp = p + (1.0 if p < t0 else 0.0)
    u = (pp - t0) / (t1 - t0)
    v0, v1, v2, v3 = (keys[(i + k) % n][1] for k in (-1, 0, 1, 2))
    u2, u3 = u * u, u * u * u
    return 0.5 * ((2 * v1) + (-v0 + v2) * u + (2 * v0 - 5 * v1 + 4 * v2 - v3) * u2
                  + (-v0 + 3 * v1 - 3 * v2 + v3) * u3)




def tail(p, k, amp=1.0):
    """Extra rotation of tail segment k (0 = root) at phase p: (side sway, vertical wave) in degrees.
    Travelling waves (each segment lags the previous one) whose amplitude grows toward the tip and with
    speed (amp): a side-to-side whip once per stride following the pelvis, a vertical bounce on every
    footfall (twice per stride) and a small fast flutter at the tip (wind)."""
    grow = 0.6 + 0.35 * k
    sway = TAIL_SWAY * amp * grow * math.sin(2.0 * math.pi * p - 0.85 * k)
    wave = TAIL_BOUNCE * amp * grow * math.sin(4.0 * math.pi * (p - STANCE) - 0.9 * k)
    wave += 2.5 * amp * k * math.sin(6.0 * math.pi * p - 1.1 * k)
    return sway, wave


TAIL_SWAY, TAIL_BOUNCE = 9.5, 9.0


def is_jog(amp):
    return amp < 0.75


def air(p, amp=1.0):
    """0 while a foot is on the ground, up to 1 at the middle of each flight (jog: short flights)."""
    st = JOG_STANCE if is_jog(amp) else STANCE
    q = (p % 0.5)
    if q < st:
        return 0.0
    return math.sin(math.pi * (q - st) / (0.5 - st))


def jog_pose(p):
    """Light upright jog (the warm-up / walk-in of the reference video): body upright, short strides
    with the heel only to knee height, arms low and relaxed, elbows ~80 deg, hands half closed."""
    out = {}
    for s, off in (("L", 0.0), ("R", 0.5)):
        q = p + off
        out["hip_" + s] = keyed(JOG_HIP, q)
        out["knee_" + s] = keyed(JOG_KNEE, q)
        out["ankle_" + s] = keyed(JOG_ANKLE, q)
    for s, off in (("L", 0.5), ("R", 0.0)):
        q = p + off - ARM_LAG
        a = max(-32.0, min(34.0, JOG_ARM_GAIN * (keyed(JOG_HIP, q) - 5.0)))
        out["arm_" + s] = a
        out["elbow_" + s] = 64.0 + 0.30 * a
        out["clav_" + s] = 0.10 * a
        vel = JOG_ARM_GAIN * (keyed(JOG_HIP, q + 0.02) - keyed(JOG_HIP, q - 0.02))
        out["wrist_" + s] = max(-12.0, min(12.0, -0.5 * vel))
    d = out["hip_L"] - out["hip_R"]
    out["pelvis_yaw"] = -0.12 * d
    out["chest_yaw"] = 0.14 * d
    out["lean_bob"] = 1.5 * math.cos(4.0 * math.pi * (p - 0.2))
    out["lean_fixed"] = JOG_LEAN
    out["hand_curl"] = 0.65
    return out


# Jog keys (left leg, phase 0 = touchdown, toe-off at JOG_STANCE): duty ~36 %, small flights.
JOG_HIP = [(0.00, 24.0), (0.14, 6.0), (0.30, -12.0), (0.40, -14.0), (0.52, -2.0),
           (0.68, 20.0), (0.84, 28.0)]
JOG_KNEE = [(0.00, 12.0), (0.12, 32.0), (0.30, 18.0), (0.40, 42.0), (0.56, 88.0),
            (0.70, 72.0), (0.86, 26.0), (0.95, 12.0)]
JOG_ANKLE = [(0.00, -4.0), (0.12, -10.0), (0.30, 22.0), (0.42, 20.0), (0.62, 2.0), (0.86, -6.0)]
JOG_STANCE = 0.36
JOG_ARM_GAIN = 1.25
JOG_LEAN = 9.0         # degrees of trunk lean (sprint: trunk_lean * lean ~ 55)


def stop_phases(amp=0.5):
    """Phases (0..1) of a stride where the legs are closest together (one under the body, the other
    passing it): the C runtime only settles into the idle pose from one of these."""
    pose_f = jog_pose if is_jog(amp) else (lambda q: pose(q, amp))
    n = 360
    gap = [abs(pose_f(i / n)["hip_L"] - pose_f(i / n)["hip_R"]) for i in range(n)]
    best = min(range(n // 2), key=lambda i: gap[i])
    return best / n, best / n + 0.5


def pose(p, amp=1.0):
    """Angles for phase p. amp < 0.75 = the jog (trot) gait, else the sprint scaled by amp."""
    if is_jog(amp):
        return jog_pose(p)
    out = {}
    for s, off in (("L", 0.0), ("R", 0.5)):
        q = p + off
        hip = keyed(HIP, q)
        knee = keyed(KNEE, q)
        ank = keyed(ANKLE, q)
        out["hip_" + s] = 12.0 + (hip - 12.0) * amp
        out["knee_" + s] = 15.0 + (knee - 15.0) * (0.35 + 0.65 * amp)
        out["ankle_" + s] = ank * (0.5 + 0.5 * amp)
    for s, off in (("L", 0.5), ("R", 0.0)):
        # arm swings with the OPPOSITE thigh (left arm forward when the right thigh is forward), lagging a
        # little behind it (the arm is a pendulum driven by the shoulders, not locked to the leg)
        q = p + off - ARM_LAG
        hip_o = 12.0 + (keyed(HIP, q) - 12.0) * amp
        a = ARM_GAIN * (hip_o - 16.0)
        a = max(ARM_BACK, min(ARM_FWD, a))
        out["arm_" + s] = a
        # elbow closes in front (hand up to the chin) and opens behind (hand past the hip)
        out["elbow_" + s] = (ELBOW_MID + ELBOW_VAR * a) * (0.8 + 0.2 * amp)
        # clavicle follows the swing (protraction in front, retraction behind)
        out["clav_" + s] = 0.16 * a
        # the hand trails the swing: wrist flexes back when the arm drives forward and vice versa
        vel = ARM_GAIN * (keyed(HIP, q + 0.02) - keyed(HIP, q - 0.02)) * amp
        out["wrist_" + s] = max(-20.0, min(20.0, -0.35 * vel))
    # pelvis turns with the forward thigh, chest counter-turns (degrees, + = toward the left side)
    d = out["hip_L"] - out["hip_R"]
    out["pelvis_yaw"] = -0.08 * d * amp
    out["chest_yaw"] = 0.10 * d * amp
    # small vertical bob of the torso pitch: lean a bit more at push-off
    out["lean_bob"] = 3.0 * amp * math.cos(4.0 * math.pi * (p - 0.15))
    out["hand_curl"] = 1.0
    return out


# ---- Victory lap wave (2026-12-08): the jog with the right arm raised, palm to the crowd, the
# forearm swinging side to side once per stride. All in the rigs' rest axes (+X her left, -Y
# forward, +Z up; T-pose with the palms down): the upper arm is twisted 90 deg about its own axis
# (palm forward, the elbow then bends upward), raised WAVE_RAISE above horizontal and brought
# WAVE_FWD forward; the elbow bends WAVE_BEND +- WAVE_SWING.
WAVE_RAISE, WAVE_FWD, WAVE_BEND, WAVE_SWING = 26.0, 18.0, 62.0, 24.0


def wave_arm(set_rest_rot, B, FINGER, RX, RY, RZ, p, s="R"):
    sgn = 1.0 if s == "L" else -1.0
    w = math.sin(2.0 * math.pi * p)
    lag = math.sin(2.0 * math.pi * p - 0.9)
    set_rest_rot(B["shoulder_" + s], RY(-sgn * 9.0))
    set_rest_rot(B["arm_" + s], RZ(-sgn * WAVE_FWD) @ RY(-sgn * WAVE_RAISE) @ RX(-90.0))
    set_rest_rot(B["elbow_" + s], RZ(-sgn * (WAVE_BEND + WAVE_SWING * w)))
    set_rest_rot(B["wrist_" + s], RZ(-sgn * 10.0 * lag))
    for f, sc in FINGER_SCALE.items():          # open hand, fingers barely curled
        for k, c in enumerate(FINGER_CURL):
            set_rest_rot(FINGER(s, f, k + 1), RY(sgn * c * sc * 0.06))
    for k, c in enumerate(THUMB_CURL):
        set_rest_rot(FINGER(s, "Thumb", k + 1), RX(c * 0.1))
