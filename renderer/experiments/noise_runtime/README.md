# Noise vs runtime (Owner D)

Measures how image error falls, and render time grows, with samples per pixel
(spp) on one fixed scene. The error is computed in linear pixel values against a
high-sample reference.

## What is here

| File | Purpose |
| --- | --- |
| `run_benchmark.py` | Renders the reference and the timed runs, then writes CSVs, plots and crops. `--analyze-only` reruns the analysis on images that already exist. |
| `results/<name>/runs.csv` | One row per render: spp, render seed, render and wall time, MSE, RMSE, relative MSE, crop RMSE and efficiency, plus the exact command. |
| `results/<name>/summary.csv` | Mean and standard deviation over render seeds for each spp, plus the fitted log-log slopes. |
| `results/<name>/noise_runtime.png` | Error vs spp (left) and render time vs spp (right). |
| `results/<name>/crops.png` | The same crop at each spp and in the reference, tone mapped the way the renderer's PNGs are. |
| `results/<name>/run_info.txt` | Machine, commit, build, settings, scene file hashes. |
| `results/<name>/reference_noise.txt` | Estimated noise left in the reference. |

Raw `.pfm` images and per-render logs go to `renderer/renders/noise-runtime/<name>/`,
which git ignores.

## Renderer hooks this uses

- **`-f out.pfm`** writes the linear radiance buffer as a PFM: no exposure, gamma or
  clamping. Any other extension still writes the usual PNG.
- **`render_seed N`** in the volume sidecar reseeds the sampling (the volume stream
  and the light/BSDF stream) without changing the cloud, which `seed` still
  controls. The light/BSDF stream is reseeded per tile, so a `render_seed` render
  is byte-identical with 1 or 4 threads (checked with `shasum`). Without
  `render_seed`, renders behave as before.

## Run

Build the renderer first. On macOS:

```bash
cd renderer
cmake -S . -B out/build-mac -DCMAKE_BUILD_TYPE=Release
cmake --build out/build-mac --target pathtracer -j 8
```

Provisional run on the Cornell cloud that is on `main` (128x128, about 8 minutes on an M2 Pro):

```bash
python3 experiments/noise_runtime/run_benchmark.py --name provisional_cornell_cloud \
  --width 128 --height 128 --ref-spp 4096 --ref-jobs 8
```

On the frozen backlit scene, pass its files and a crop that frames the silver lining:

```bash
python3 experiments/noise_runtime/run_benchmark.py --name backlit \
  --dae <scene.dae> --cam <scene.cam> --vol <scene.vol> \
  --width 256 --height 256 --crop X Y W H
```

On Windows, add `--exe out/build/x64-Release/pathtracer.exe`. Needs `python3` with
`numpy`, `matplotlib` and `Pillow`.

## Method

- **Held fixed:** scene, camera, sidecar (cloud `seed` included), resolution,
  max depth (6), light samples (4), thread count (1), and adaptive sampling (off).
  Only spp and `render_seed` change.
- **Timed runs** execute one at a time on one thread. `render_s` is the renderer's
  own "Rendering... 100%" time. `wall_s` also includes loading the scene and
  building the BVH.
- **Reference:** several independent renders (seeds 1001 and up, never reused by a
  timed run), run as separate one-thread processes and averaged. Its remaining
  noise is estimated from their spread and subtracted from each MSE (the
  `*_corrected` columns). This is still an approximation: a finite-sample
  reference cannot settle errors below its own noise.
- **Metrics:** MSE and RMSE over all channels in linear RGB, skipping pixels whose
  reference value is above `--max-ref` (default 1.0). That removes light sources,
  whose antialiased edges are extremely noisy but say nothing about the volume.
  `rmse_all_pixels_corrected` keeps every pixel. Relative MSE
  is `(x - ref)^2 / (ref^2 + 0.01)`. Efficiency is `1 / (MSE x render time)`: if
  noise falls as 1/spp and time grows as spp, efficiency stays flat, so extra
  samples buy exactly what they cost.

## Provisional results (Cornell cloud on `main`)

These numbers come from `results/provisional_cornell_cloud/`. The scene is the
procedural cloud in the Cornell box (`scenes/volume/cornell_cloud.vol`, g = 0.5),
not the backlit scene, which is not on `main` yet. The run used 128x128, one
thread, and an Apple M2 Pro. The reference is 8 x 4096 = 32,768 spp. The main
metric excludes the 2.2% of pixels brighter than 1.0 in the reference (the
ceiling light and its edges); those pixels held 96% of the whole-frame squared
error at 64 spp.

| spp | render time (s) | RMSE, light excluded | crop RMSE |
| --- | --- | --- | --- |
| 64 | 2.58 | 0.0145 +/- 0.0020 | 0.0040 |
| 256 | 10.11 | 0.0057 +/- 0.0008 | 0.0020 |
| 1024 | 41.83 | 0.0030 +/- 0.0004 | 0.0010 |

The +/- values are standard deviations over 4 render seeds. The reference's own
estimated RMSE is 0.0005.

**Evaluation paragraph (draft for the report):** Render time grew in direct
proportion to the sample count: 2.6 s, 10.1 s and 41.8 s at 64, 256 and 1024 spp
(log-log slope 1.01). Error against a 32,768-spp reference, measured in linear
RGB with the ceiling light excluded, fell from 0.0145 to 0.0057 to 0.0030 RMSE
(slope -0.57; Monte Carlo predicts -0.5). In the center crop it halved with
each 4x increase in samples, the 1/sqrt(spp) rate. So each 4x increase in
render time roughly halves the noise, and no sample count we tested buys more
error reduction per second than the others. Going from 64 to 1024 spp costs 16x
the time and removes the grain visible in the 64-spp crop. These results come
from one machine, one thread and a provisional scene. The reference is itself
approximate, though its estimated noise is about 6x below the 1024-spp error.

The run was made on the uncommitted working tree of `feature/noise-runtime-eval`
(based on `ce67768`), so `run_info.txt` says "uncommitted changes".

## Limits

- One machine, one thread. Multithreaded timings on the current `main` are
  distorted: the shared atomic BVH counters slow rendering above 2 threads.
  At 256x256 and 64 spp, 8 threads took 13.8 s versus 10.0 s on one thread,
  and 1.4 s with the counters disabled (same image).
- The default crop is the centered quarter of the frame; choose one that frames
  the feature being judged.
- Results describe this scene and these settings only.
