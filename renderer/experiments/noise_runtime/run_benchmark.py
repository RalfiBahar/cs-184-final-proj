#!/usr/bin/env python3
"""Noise vs runtime benchmark for the Silver Lining renderer (Owner D).

Renders one fixed scene at several samples per pixel (spp) with several
render seeds, times each render, and measures error in LINEAR pixel values
against a high-sample reference. Writes CSVs, plots, matching crops and a
run_info.txt so the numbers can be reproduced.

Only the sampling changes between runs: every run uses the same scene, camera,
volume sidecar (cloud seed included), resolution, depth, light samples and
thread count. A run's sidecar is the scene's sidecar plus one line
`render_seed N`, which reseeds the volume and light/BSDF random streams
without changing the cloud.

Timed runs execute one at a time on one thread. The reference is the average of
several independent renders run as separate processes in parallel (their time
is not reported). Its own remaining noise is estimated from the spread of those
renders and subtracted from each MSE ("corrected" columns).

Usage (from renderer/):
  python3 experiments/noise_runtime/run_benchmark.py --name provisional_cornell_cloud
  python3 experiments/noise_runtime/run_benchmark.py --name backlit \\
      --dae <scene.dae> --cam <scene.cam> --vol <scene.vol> --width 256 --height 256
Add --analyze-only to recompute tables and plots from images already rendered.
"""
import argparse
import csv
import datetime
import hashlib
import math
import os
import platform
import re
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
RENDERER = os.path.abspath(os.path.join(HERE, "..", ".."))
TIME_RE = re.compile(r"Rendering\.\.\. 100%! \(([0-9.]+)s\)")
REF_SEED_BASE = 1000  # reference seeds 1001.. never overlap the timed seeds


def default_exe():
    for rel in ("out/build-mac/pathtracer", "out/build/x64-Release/pathtracer.exe",
                "build/pathtracer"):
        path = os.path.join(RENDERER, rel)
        if os.path.isfile(path):
            return path
    return None


def parse_args():
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    vol = os.path.join(RENDERER, "scenes", "volume")
    p.add_argument("--name", required=True, help="results/<name> output folder")
    p.add_argument("--exe", default=default_exe(), help="pathtracer executable")
    p.add_argument("--dae", default=os.path.join(vol, "cornell_demo.dae"))
    p.add_argument("--cam", default=os.path.join(vol, "cornell_demo.cam"))
    p.add_argument("--vol", default=os.path.join(vol, "cornell_cloud.vol"))
    p.add_argument("--width", type=int, default=128)
    p.add_argument("--height", type=int, default=128)
    p.add_argument("--spp", type=int, nargs="+", default=[64, 256, 1024])
    p.add_argument("--seeds", type=int, nargs="+", default=[1, 2, 3, 4],
                   help="render seeds for the timed runs")
    p.add_argument("--ref-spp", type=int, default=2048, help="spp of each reference render")
    p.add_argument("--ref-jobs", type=int, default=8, help="independent reference renders")
    p.add_argument("--ref-parallel", type=int, default=8,
                   help="reference renders run at once (separate processes, 1 thread each)")
    p.add_argument("--light-samples", type=int, default=4)
    p.add_argument("--depth", type=int, default=6)
    p.add_argument("--threads", type=int, default=1, help="threads for timed runs")
    p.add_argument("--crop", type=int, nargs=4, metavar=("X", "Y", "W", "H"),
                   help="crop in pixels, top-left origin (default: centered quarter)")
    p.add_argument("--max-ref", type=float, default=1.0,
                   help="exclude pixels whose reference mean linear value exceeds this "
                        "(emitters and their antialiased edges) from the main metric")
    p.add_argument("--display", choices=["renderer", "reinhard"], default="renderer",
                   help="tone map for the crop figure (metrics always use linear values)")
    p.add_argument("--analyze-only", action="store_true")
    args = p.parse_args()
    if not args.analyze_only and not (args.exe and os.path.isfile(args.exe)):
        p.error("pathtracer executable not found; build it or pass --exe")
    for path in (args.dae, args.cam, args.vol):
        if not os.path.isfile(path):
            p.error("missing scene file: " + path)
    if args.crop is None:
        w, h = args.width // 4, args.height // 4
        args.crop = [(args.width - w) // 2, (args.height - h) // 2, w, h]
    return args


def read_pfm(path):
    with open(path, "rb") as f:
        if f.readline().strip() != b"PF":
            raise ValueError(path + " is not an RGB PFM")
        w, h = map(int, f.readline().split())
        scale = float(f.readline())
        data = np.fromfile(f, dtype="<f4" if scale < 0 else ">f4")
    return data.reshape(h, w, 3)[::-1].astype(np.float64)  # top row first


DISPLAY = "renderer"


def tonemap(img):
    """Display transform for crops; the same one is used for every panel.

    renderer: the renderer's PNG mapping (exposure sqrt(2), gamma 2.2, clamp).
    reinhard: L/(1+L), gamma 2.2, as in the backlit scene's previews; it does
    not clip bright regions such as the silver-lining rim.
    """
    img = np.maximum(img, 0)
    if DISPLAY == "reinhard":
        return (img / (1.0 + img)) ** (1 / 2.2)
    return np.clip((img * math.sqrt(2.0)) ** (1 / 2.2), 0, 1)


def write_sidecar(base_vol, seed, path):
    with open(base_vol) as f:
        text = f.read()
    if re.search(r"^\s*render_seed\b", text, re.M):
        sys.exit(base_vol + " already sets render_seed; remove it so runs can vary it")
    with open(path, "w") as f:
        f.write(text.rstrip("\n") + "\nrender_seed %d\n" % seed)


def render(args, spp, seed, out_pfm, threads):
    sidecar = out_pfm[:-4] + ".vol"
    write_sidecar(args.vol, seed, sidecar)
    cmd = [args.exe, "-s", str(spp), "-l", str(args.light_samples), "-t", str(threads),
           "-m", str(args.depth), "-a", "0", "0", "-r", str(args.width), str(args.height),
           "-c", args.cam, "-v", sidecar, "-f", out_pfm, args.dae]
    start = time.perf_counter()
    proc = subprocess.run(cmd, capture_output=True, text=True)
    wall = time.perf_counter() - start
    log = proc.stdout + proc.stderr
    match = TIME_RE.search(log)
    if proc.returncode != 0 or not match or not os.path.isfile(out_pfm):
        sys.exit("render failed (%s):\n%s\n%s" % (proc.returncode, " ".join(cmd), log[-2000:]))
    with open(out_pfm[:-4] + ".log", "w") as f:
        f.write(" ".join(cmd) + "\n" + log)
    return float(match.group(1)), wall, " ".join(os.path.relpath(c, RENDERER)
                                                if os.path.exists(c) else c for c in cmd)


def sha1(path):
    with open(path, "rb") as f:
        return hashlib.sha1(f.read()).hexdigest()[:12]


def git(*cmd):
    try:
        return subprocess.run(["git", "-C", RENDERER] + list(cmd), capture_output=True,
                              text=True).stdout.strip()
    except OSError:
        return ""


def cpu_name():
    for cmd in (["sysctl", "-n", "machdep.cpu.brand_string"],):
        try:
            out = subprocess.run(cmd, capture_output=True, text=True).stdout.strip()
            if out:
                return out
        except OSError:
            pass
    return platform.processor() or "unknown"


def main():
    global DISPLAY
    args = parse_args()
    DISPLAY = args.display
    raw = os.path.join(RENDERER, "renders", "noise-runtime", args.name)   # ignored by git
    out = os.path.join(HERE, "results", args.name)
    os.makedirs(raw, exist_ok=True)
    os.makedirs(out, exist_ok=True)
    ref_seeds = [REF_SEED_BASE + i + 1 for i in range(args.ref_jobs)]
    ref_paths = [os.path.join(raw, "ref_seed%d.pfm" % s) for s in ref_seeds]
    timing_path = os.path.join(out, "runs_timing.csv")

    if not args.analyze_only:
        # Reference renders: separate single-thread processes in parallel. Not timed.
        todo = [(s, p) for s, p in zip(ref_seeds, ref_paths) if not os.path.isfile(p)]
        if todo:
            print("Rendering %d reference images at %d spp (%d at once)..."
                  % (len(todo), args.ref_spp, args.ref_parallel), flush=True)
            with ThreadPoolExecutor(max_workers=args.ref_parallel) as pool:
                list(pool.map(lambda sp: render(args, args.ref_spp, sp[0], sp[1], 1), todo))
        # Timed runs: one at a time, fixed thread count, nothing else from this script running.
        rows = []
        for spp in args.spp:
            for seed in args.seeds:
                path = os.path.join(raw, "spp%d_seed%d.pfm" % (spp, seed))
                render_s, wall_s, cmd = render(args, spp, seed, path, args.threads)
                print("  spp %5d seed %d: %.3f s render, %.3f s wall" % (spp, seed, render_s, wall_s),
                      flush=True)
                rows.append({"spp": spp, "seed": seed, "render_s": render_s, "wall_s": wall_s,
                             "command": cmd})
        with open(timing_path, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
        write_run_info(args, out, ref_seeds)

    analyze(args, raw, out, ref_paths, timing_path)


def write_run_info(args, out, ref_seeds):
    commit = git("rev-parse", "--short", "HEAD")
    dirty = " (uncommitted changes)" if git("status", "--porcelain", "--", "src") else ""
    lines = [
        "date: " + datetime.datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %Z"),
        "commit: %s%s" % (commit, dirty),
        "os: %s %s %s" % (platform.system(), platform.release(), platform.machine()),
        "cpu: " + cpu_name(),
        "executable: " + os.path.relpath(args.exe, RENDERER),
        "build: CMake Release (see README for the configure line)",
        "resolution: %dx%d" % (args.width, args.height),
        "spp: " + " ".join(map(str, args.spp)),
        "render_seeds: " + " ".join(map(str, args.seeds)),
        "threads (timed runs): %d" % args.threads,
        "light_samples: %d  max_depth: %d  adaptive sampling: off (-a 0 0)"
        % (args.light_samples, args.depth),
        "reference: %d renders x %d spp = %d spp, seeds %d-%d, separate 1-thread processes"
        % (args.ref_jobs, args.ref_spp, args.ref_jobs * args.ref_spp, ref_seeds[0], ref_seeds[-1]),
        "crop (x y w h, top-left origin): " + " ".join(map(str, args.crop)),
        "main metric excludes pixels with reference mean linear value > %g" % args.max_ref,
    ]
    for label, path in (("scene", args.dae), ("camera", args.cam), ("volume", args.vol)):
        lines.append("%s: %s (sha1 %s)" % (label, os.path.relpath(path, RENDERER), sha1(path)))
    with open(os.path.join(out, "run_info.txt"), "w") as f:
        f.write("\n".join(lines) + "\n")
    shutil.copy(args.vol, os.path.join(out, "scene_" + os.path.basename(args.vol)))


def analyze(args, raw, out, ref_paths, timing_path):
    refs = np.stack([read_pfm(p) for p in ref_paths])
    ref = refs.mean(axis=0)
    # Variance of the reference mean, per pixel/channel, from the spread of the renders.
    ref_var = refs.var(axis=0, ddof=1) / len(refs)
    x, y, w, h = args.crop
    crop = (slice(y, y + h), slice(x, x + w))
    # Main metric skips emitter pixels: a light's antialiased edge (part lamp,
    # part wall) has huge variance that says nothing about the volume.
    keep = ref.mean(axis=2) <= args.max_ref
    ref_var_mean, ref_var_crop = ref_var[keep].mean(), ref_var[crop].mean()
    ref_var_all = ref_var.mean()
    with open(timing_path) as f:
        timing = list(csv.DictReader(f))

    runs = []
    for t in timing:
        spp, seed = int(t["spp"]), int(t["seed"])
        img = read_pfm(os.path.join(raw, "spp%d_seed%d.pfm" % (spp, seed)))
        sq = (img - ref) ** 2
        mse, mse_crop = sq[keep].mean(), sq[crop].mean()
        mse_c = max(mse - ref_var_mean, 0.0)
        mse_all = max(sq.mean() - ref_var_all, 0.0)
        runs.append({
            "spp": spp, "seed": seed, "width": args.width, "height": args.height,
            "threads": args.threads, "render_s": float(t["render_s"]), "wall_s": float(t["wall_s"]),
            "mse": mse, "rmse": math.sqrt(mse),
            "mse_corrected": mse_c, "rmse_corrected": math.sqrt(mse_c),
            "rmse_all_pixels_corrected": math.sqrt(mse_all),
            "rel_mse": float((sq / (ref ** 2 + 1e-2))[keep].mean()),
            "crop_rmse_corrected": math.sqrt(max(mse_crop - ref_var_crop, 0.0)),
            "efficiency": 1.0 / (mse_c * float(t["render_s"])) if mse_c > 0 else float("nan"),
            "command": t["command"],
        })
    write_csv(os.path.join(out, "runs.csv"), runs)

    summary = []
    for spp in sorted({r["spp"] for r in runs}):
        sub = [r for r in runs if r["spp"] == spp]
        row = {"spp": spp, "seeds": len(sub)}
        for key in ("render_s", "rmse_corrected", "rmse_all_pixels_corrected",
                    "crop_rmse_corrected", "rel_mse", "efficiency"):
            vals = np.array([r[key] for r in sub])
            row[key + "_mean"] = vals.mean()
            row[key + "_std"] = vals.std(ddof=1) if len(vals) > 1 else 0.0
        summary.append(row)
    spps = np.array([s["spp"] for s in summary], float)
    rm = np.array([s["rmse_corrected_mean"] for s in summary])
    tm = np.array([s["render_s_mean"] for s in summary])
    slope_err = np.polyfit(np.log(spps), np.log(rm), 1)[0] if len(spps) > 1 else float("nan")
    slope_time = np.polyfit(np.log(spps), np.log(tm), 1)[0] if len(spps) > 1 else float("nan")
    for s in summary:
        s["rmse_vs_spp_loglog_slope"] = slope_err
        s["time_vs_spp_loglog_slope"] = slope_time
    write_csv(os.path.join(out, "summary.csv"), summary)

    ref_rmse = math.sqrt(ref_var_mean)
    with open(os.path.join(out, "reference_noise.txt"), "w") as f:
        f.write("reference spp: %d\n" % (len(ref_paths) * args.ref_spp))
        f.write("pixels in main metric (reference <= %g): %d of %d (%.1f%%)\n"
                % (args.max_ref, keep.sum(), keep.size, 100.0 * keep.mean()))
        f.write("estimated reference RMSE (main metric pixels): %.6g\n" % ref_rmse)
        f.write("estimated reference RMSE (all pixels): %.6g\n" % math.sqrt(ref_var_all))
        f.write("estimated reference RMSE (crop): %.6g\n" % math.sqrt(ref_var_crop))
        f.write("reference mean linear value: %.6g\n" % ref.mean())
        f.write("reference mean linear value (crop): %.6g\n" % ref[crop].mean())
        f.write("crop figure display transform: %s\n" % DISPLAY)
    plot(args, out, runs, summary, slope_err, ref_rmse)
    plot_crops(args, raw, out, ref)
    print("\n%-6s %-12s %-22s %-14s" % ("spp", "render s", "RMSE (corrected)", "efficiency"))
    for s in summary:
        print("%-6d %-12.3f %.4g +/- %-10.2g %.4g" % (s["spp"], s["render_s_mean"],
              s["rmse_corrected_mean"], s["rmse_corrected_std"], s["efficiency_mean"]))
    print("log-log slope: RMSE %.3f (ideal -0.5), time %.3f (ideal 1.0)" % (slope_err, slope_time))
    print("reference RMSE estimate %.3g; results in %s" % (ref_rmse, os.path.relpath(out, RENDERER)))


def write_csv(path, rows):
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        for r in rows:
            w.writerow({k: ("%.6g" % v if isinstance(v, float) else v) for k, v in r.items()})


def plot(args, out, runs, summary, slope, ref_rmse):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    spps = np.array([s["spp"] for s in summary], float)
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(11, 4.4))
    a1.scatter([r["spp"] for r in runs], [r["rmse_corrected"] for r in runs], s=14,
               color="0.6", label="one render seed", zorder=2)
    a1.errorbar(spps, [s["rmse_corrected_mean"] for s in summary],
                yerr=[s["rmse_corrected_std"] for s in summary], fmt="o-", color="tab:blue",
                capsize=3, label="mean over seeds (bars: 1 std)", zorder=3)
    ideal = summary[0]["rmse_corrected_mean"] * (spps / spps[0]) ** -0.5
    a1.plot(spps, ideal, "k--", lw=1, label="ideal 1/sqrt(spp)")
    a1.axhline(ref_rmse, color="tab:red", lw=1, ls=":", label="reference noise (est.)")
    a1.set_xscale("log", base=2)
    a1.set_yscale("log")
    a1.set_xticks(spps)
    a1.set_xticklabels([str(int(s)) for s in spps])
    a1.set_xlabel("samples per pixel")
    a1.set_ylabel("RMSE vs reference, linear RGB\n(%s)" % (
        "all pixels" if args.max_ref >= 1e6 else "pixels with reference <= %g" % args.max_ref))
    a1.set_title("Error (fitted slope %.2f)" % slope)
    a1.legend(fontsize=8)
    a1.grid(alpha=0.3, which="both")
    a2.scatter([r["spp"] for r in runs], [r["render_s"] for r in runs], s=14, color="0.6",
               label="one render seed", zorder=2)
    a2.plot(spps, [s["render_s_mean"] for s in summary], "o-", color="tab:orange",
            label="mean over seeds")
    a2.set_xscale("log", base=2)
    a2.set_yscale("log")
    a2.set_xticks(spps)
    a2.set_xticklabels([str(int(s)) for s in spps])
    a2.set_xlabel("samples per pixel")
    a2.set_ylabel("render time (s), %d thread%s" % (args.threads, "" if args.threads == 1 else "s"))
    a2.set_title("Runtime")
    a2.legend(fontsize=8)
    a2.grid(alpha=0.3, which="both")
    fig.suptitle("%s, %dx%d (error vs %d-spp reference)"
                 % (args.name, args.width, args.height, args.ref_jobs * args.ref_spp), fontsize=10)
    fig.tight_layout()
    fig.savefig(os.path.join(out, "noise_runtime.png"), dpi=160)
    plt.close(fig)


def plot_crops(args, raw, out, ref):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle
    x, y, w, h = args.crop
    seed = args.seeds[0]
    panels = [("full frame (reference)", tonemap(ref), True)]
    for spp in args.spp:
        img = read_pfm(os.path.join(raw, "spp%d_seed%d.pfm" % (spp, seed)))
        panels.append(("%d spp" % spp, tonemap(img[y:y + h, x:x + w]), False))
    panels.append(("reference (%d spp)" % (args.ref_jobs * args.ref_spp),
                   tonemap(ref[y:y + h, x:x + w]), False))
    fig, axes = plt.subplots(1, len(panels), figsize=(2.6 * len(panels), 2.9))
    for ax, (title, img, full) in zip(axes, panels):
        ax.imshow(img, interpolation="nearest")
        if full:
            ax.add_patch(Rectangle((x - 0.5, y - 0.5), w, h, fill=False, ec="red", lw=1.2))
        ax.set_title(title, fontsize=9)
        ax.set_xticks([])
        ax.set_yticks([])
    shown = ("Reinhard L/(1+L), gamma 2.2" if DISPLAY == "reinhard"
             else "the renderer's PNG tone map")
    fig.suptitle("Matching crops, render seed %d, same display transform for every panel (%s)"
                 % (seed, shown), fontsize=9)
    fig.tight_layout()
    fig.savefig(os.path.join(out, "crops.png"), dpi=160)
    plt.close(fig)
    import PIL.Image
    PIL.Image.fromarray((tonemap(ref) * 255 + 0.5).astype(np.uint8)).save(
        os.path.join(out, "reference.png"))


if __name__ == "__main__":
    main()
