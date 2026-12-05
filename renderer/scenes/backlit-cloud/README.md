# Backlit cloud — Yuheng Wang

This is the final-project scene for Part B's HG scattering comparison. It uses
Vargas's existing procedural cloud density, the integrated A–D renderer, and a
fixed backlight. No changes to teammates' density or tracking algorithms are
required.

## Handoff for Ralfi

Use **backlit.dae + backlit.cam + backlit_g08.vol** for the silver-lining benchmark.
The other sidecars change only `phase_g`: `backlit_g0.vol` (0),
`backlit_g05.vol` (0.5), and `backlit_g08.vol` (0.8).
`backlit_vacuum.vol` is a zero-density control of the g=0.8 scene.
All required scene assets are in this directory; no textures or external models
are needed. These are usable benchmark inputs now, without waiting for slides.

## Fixed setup

- Camera: (0,0,5), looking along -Z, square 40-degree field of view.
- White point backlight: (0,0,-20), radiance (4,4,4).
- Cloud bounds: (-1.5,-1.1,-1) to (1.5,1.1,1); 64³ procedural grid.
- Density multiplier 1, extinction scale 45, albedo 0.95, seed 184.
- Default comparisons: 256×256, 256 samples/pixel, depth 6, one thread,
  one direct-light sample, adaptive sampling disabled.
- A radius-0.1 sphere at (100,100,100) supplies valid surface geometry for the
  existing application loader. It is outside the view and cloud; it is not the
  visible cloud. The background is black and there is no environment light.

The stock renderer's point light has constant radiance (no inverse-square
falloff). The scene follows that existing convention. Higher g concentrates
scattering forward; backlighting and the longer optical path through the dense
center produce the bright outer region. This is an intentionally simple,
ellipsoidal procedural cloud. Vargas can refine the cloud shape later; rerun all
three g settings and benchmarks together if density changes.

## Standard team renderer (Windows)

From repository root:

```powershell
.\renderer\scenes\backlit-cloud\render.ps1
# Fast preview:
.\renderer\scenes\backlit-cloud\render.ps1 -Samples 32 -Size 96
# Supply your build path if different:
.\renderer\scenes\backlit-cloud\render.ps1 -Executable C:\path\to\pathtracer.exe
```

The script renders all three HG settings and the vacuum control. On macOS/Linux,
use `bash renderer/scenes/backlit-cloud/render.sh /absolute/path/to/pathtracer`.
For a single benchmark, the equivalent command is:

```text
pathtracer -s 256 -l 1 -t 1 -m 6 -a 0 0 -r 256 256 -c renderer/scenes/backlit-cloud/backlit.cam -v renderer/scenes/backlit-cloud/backlit_g08.vol -f backlit_g08.png renderer/scenes/backlit-cloud/backlit.dae
```

## Verified headless macOS runner

The additional runner loads these same `.dae`, `.cam`, and `.vol` files through
the production COLLADA parser, camera and volume loader, then calls the production
`PathTracer::est_radiance_volume`. It avoids the window/UI build dependencies.
It deliberately supports this fixture's point lights and spheres only; unsupported
geometry is rejected instead of silently omitted.

```bash
bash renderer/scripts/build_backlit_macos.sh
bash renderer/scenes/backlit-cloud/render_headless.sh
python3 renderer/tests/backlit_scene_tests.py renderer/out/verify-integration/render_backlit
```

Optional headless script arguments: output directory, samples/pixel, square size.
It writes a PNG, per-pixel linear RGB CSV, and settings/timing JSON per image.
The PNG transform is fixed for every g: Reinhard `L/(1+L)`, gamma 2.2, exposure 1.
No per-image normalization is used. Its per-pixel RNG is seeded with
`184 + y*width + x` and repeat runs are exact on the tested build. The application
has a different sampling loop/display transform, so its images need not be
pixel-identical. Compare all variants using the same executable. Headless timing
includes linear CSV output and is a smoke-test measurement, not Ralfi's final
performance benchmark. Use linear output for numerical comparisons.

## Checks

`backlit_scene_tests.py` checks that only g changes between the three sidecars,
repeated runs reproduce identical pixels and linear values, the vacuum is black,
and this backlit preset has increasing mean radiance across the chosen g values
and a brighter outer region than center. Every sample is checked for finite,
nonnegative RGB by the runner. The existing phase/light and A/B integration
regression suites also pass on the tested macOS build.

Depth 6 is a fixed comparison budget, not a claim of fully converged multiple
scattering. Increase depth/sample count together for final-quality convergence
studies; keep camera, density, lighting and image transform fixed across g.

## Verified renders

The `previews/` folder contains the actual 256×256, 256-sample outputs and their
settings/timing JSON. Mean linear red-channel radiance (equal RGB illumination):

| g | Mean radiance |
|---|---:|
| g0 | 0.01704097 |
| g05 | 0.06408514 |
| g08 | 0.19791470 |
| vacuum | 0.00000000 |

These are fixed-budget comparison renders, not noise-free references.
