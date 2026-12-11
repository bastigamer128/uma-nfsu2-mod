"""Preview of the grid sequence (bake with PREVIEW_SEQ=1): jog in, slow down, stop, stand, start and
accelerate into the sprint, played with the SAME state machine as nv2a_gl.c (speed smoothing, idle
settle at the feet-together phase, trot/sprint blend, stride rate) over the baked trot/run/idle frames.

Writes <prev>_seq_fNNN.png (side view) and <prev>_seq.json (per frame: t, speed, idle, sprint, phase).
"""
import json
import math

import bpy

import sprint_cycle

FPS = 20.0


def speed_profile(t):
    """m/s: jog in at ~3 m/s, ease to a stop at the line, stand, then launch (~7.5 m/s^2) into a sprint."""
    if t < 2.4:
        return 3.2
    if t < 3.4:
        u = (t - 2.4) / 1.0
        return 3.2 * (1.0 - u) * (1.0 - u)
    if t < 5.2:
        return 0.0
    return min(32.0, (t - 5.2) * 7.5)


def simulate(n_frames, duration=9.0):
    s0, s1 = sprint_cycle.stop_phases(0.5)
    A = dict(phase=0.0, idle=0.0, sprint=0.0, eff=3.2, settle=0, wait=0.0)
    out = []
    dt = 1.0 / FPS
    nfr = float(n_frames)
    for i in range(int(duration * FPS)):
        t = i * dt
        raw = speed_profile(t)
        k = min(1.0, dt * 12.0)
        A["eff"] += (raw - A["eff"]) * k
        eff = A["eff"]
        target_idle = 1.0 if eff < 1.2 else 0.0
        target_sprint = max(0.0, min(1.0, (eff - 14.0) / 12.0))
        if target_idle > 0.5:
            if not A["settle"]:
                ph = A["phase"] / nfr
                d0, d1 = abs(ph - s0), abs(ph - s1)
                d0, d1 = min(d0, 1 - d0), min(d1, 1 - d1)
                A["wait"] += dt
                if A["idle"] > 0 or d0 < 0.06 or d1 < 0.06 or A["wait"] > 0.8:
                    A["settle"] = 1
            if A["settle"]:
                A["idle"] = min(1.0, A["idle"] + dt * 2.5)
        else:
            if A["idle"] >= 1.0:
                A["phase"] = s0 * nfr
            A["settle"], A["wait"] = 0, 0.0
            A["idle"] = max(0.0, A["idle"] - dt * 4.0)
        step = dt * 2.5
        if A["sprint"] < target_sprint:
            A["sprint"] = min(target_sprint, A["sprint"] + step)
        else:
            A["sprint"] = max(target_sprint, A["sprint"] - step)
        if A["idle"] < 0.99:
            hz = min(2.3, 1.0 + eff * 0.065)
            A["phase"] = math.fmod(A["phase"] + dt * hz * nfr * (1.0 - A["idle"]), nfr)
        out.append(dict(t=t, speed=raw, eff=eff, idle=A["idle"], sprint=A["sprint"], phase=A["phase"]))
    return out


def run(meshes, run_frames, trot_frames, idle_frame, render_side, prev_path):
    n = len(run_frames)
    dg = bpy.context.evaluated_depsgraph_get()
    statics = []
    for obj in meshes:
        me = bpy.data.meshes.new_from_object(obj.evaluated_get(dg))
        o = bpy.data.objects.new(obj.name + "_seq", me)
        bpy.context.scene.collection.objects.link(o)
        o.matrix_world.identity()
        statics.append(o)
        obj.hide_render = True
    states = simulate(n)
    for fi, S in enumerate(states):
        f0 = int(S["phase"]) % n
        f1 = (f0 + 1) % n
        a = S["phase"] - int(S["phase"])
        ib, sb = S["idle"], S["sprint"]
        for mi, o in enumerate(statics):
            r0, r1 = run_frames[f0][mi], run_frames[f1][mi]
            t0, t1 = trot_frames[f0][mi], trot_frames[f1][mi]
            pi = idle_frame[mi]
            co = []
            for v in range(len(pi)):
                p = []
                for c in range(3):
                    m = ((t0[v][c] * (1 - a) + t1[v][c] * a) * (1 - sb)
                         + (r0[v][c] * (1 - a) + r1[v][c] * a) * sb)
                    p.append(m * (1 - ib) + pi[v][c] * ib)
                co.extend(p)
            o.data.vertices.foreach_set("co", co)
            o.data.update()
        render_side(prev_path.replace(".png", f"_seq_f{fi:03d}.png"))
    with open(prev_path.replace(".png", "_seq.json"), "w") as f:
        json.dump(states, f)
    for o in statics:
        bpy.data.objects.remove(o)
    for obj in meshes:
        obj.hide_render = False
