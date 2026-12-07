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

Backlit silver-lining scene (Yuheng's `scenes/backlit-cloud`, g = 0.8, his
settings), about 40 minutes on an M2 Pro. The scene has no visible light, so the
light mask is off. The crop frames the left rim, and the crops use the scene's
Reinhard display so the rim does not clip:

```bash
S=scenes/backlit-cloud
python3 experiments/noise_runtime/run_benchmark.py --name backlit_g08 \
  --dae $S/backlit.dae --cam $S/backlit.cam --vol $S/backlit_g08.vol \
  --width 256 --height 256 --light-samples 1 --depth 6 \
  --ref-spp 4096 --ref-jobs 8 --max-ref 1e9 --crop 16 88 64 64 --display reinhard
```

(The committed run read the same files from a copy of commit `2fb914e`, before
PR #8 was merged; `run_info.txt` lists their hashes.)

On Windows, add `--exe out/build/x64-Release/pathtracer.exe`. Needs `python3` with
`numpy`, `matplotlib` and `Pillow`.

## Method

- **Held fixed:** scene, camera, sidecar (cloud `seed` included), resolution,
  max depth, light samples, thread count (1), and adaptive sampling (off).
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

## Results: backlit silver-lining scene (main result)

From `results/backlit_g08/`. The scene is Yuheng's backlit cloud with
`backlit_g08.vol` (g = 0.8), 256x256, depth 6, 1 light sample, one thread, on an
Apple M2 Pro. The reference is 8 x 4096 = 32,768 spp. Every pixel counts (no
light is visible). The crop is the 64x64 patch of the left rim, where the
silver lining is brightest.

| spp | render time (s) | RMSE, whole image | RMSE, rim crop | crop error / crop brightness |
| --- | --- | --- | --- | --- |
| 64 | 12.99 | 0.0928 +/- 0.0004 | 0.180 | 22% |
| 256 | 51.80 | 0.0464 +/- 0.0002 | 0.090 | 11% |
| 1024 | 222.3 +/- 10.7 | 0.0233 +/- 0.0002 | 0.045 | 5.7% |

The +/- values are standard deviations over 4 render seeds. Mean linear
brightness is 0.198 for the image and 0.80 for the crop. The reference's own
estimated RMSE is 0.0041 for the whole image and 0.008 for the crop, about 6x
below the 1024-spp error. Fitted log-log slopes: error -0.499 (Monte Carlo
predicts -0.5), time 1.02. Efficiency (1 / (MSE x time)) is 8.9, 9.0 and 8.3.
One 1024-spp run took 237 s against 213 to 222 s for the others, which accounts
for most of the dip at 1024.

**Evaluation paragraph (draft for the report):** We benchmarked the backlit
g = 0.8 cloud at 256x256 on one thread of an Apple M2 Pro, with four render
seeds per setting. Render time grew in proportion to the sample count: 13 s,
52 s and 222 s at 64, 256 and 1024 samples per pixel. Error against a
32,768-sample reference, measured in linear RGB, halved with every 4x increase
in samples (RMSE 0.093, 0.046, 0.023; fitted slope -0.50), which is the
1/sqrt(N) rate expected of Monte Carlo rendering. On the bright rim, the error
fell from 22% of the rim's brightness at 64 spp to 11% at 256 and 6% at 1024.
So each extra halving of noise costs 4x the render time, and none of the three
settings gives more error reduction per second than the others. 64 spp shows
visible grain on the silver lining, which makes it fine for previews but not
for final images. 1024 spp is close to the reference at 17x the time of 64 spp.
These are single-machine, single-thread measurements of one scene. The
reference is itself approximate, and its estimated noise is about 6x below the
1024-spp error.

## Provisional run (Cornell cloud on `main`)

From `results/provisional_cornell_cloud/`. This is the procedural cloud in the
Cornell box (`scenes/volume/cornell_cloud.vol`, g = 0.5), run before the
backlit scene existed: 128x128, 4 light samples, one thread. It shows the
same behavior: time slope 1.01, and an error slope of -0.57 with the ceiling light
excluded (-0.50 in the center crop). The light's antialiased edges, 2.2% of
pixels, held 96% of the whole-frame squared error at 64 spp, which is why
`--max-ref` exists.

This run was made before the branch was committed, so its `run_info.txt` says
"uncommitted changes". The renderer code was the same as in commit `647db85`,
which is the commit the backlit run records.

## Limits

- One machine, one thread. Multithreaded timings on the current `main` are
  distorted: the shared atomic BVH counters slow rendering above 2 threads.
  At 256x256 and 64 spp, 8 threads took 13.8 s versus 10.0 s on one thread,
  and 1.4 s with the counters disabled (same image).
- The default crop is the centered quarter of the frame; choose one that frames
  the feature being judged.
- Results describe this scene and these settings only.
