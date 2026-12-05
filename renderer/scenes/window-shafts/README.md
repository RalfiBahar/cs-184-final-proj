# Window light shafts — Diego Jiang

The room uses a warm exterior point light, a four-pane opening in an opaque wall, and a camera looking across the beam. Direct illumination is blocked by the wall and mullions. The bounded homogeneous fog scatters light toward the camera, revealing shafts along the lit paths. The control uses the same volume integrator with density zero and the same scene, camera, light, and rendering settings.

## Reproduce

From the repository root after building the integrated renderer:

```powershell
.\renderer\scenes\window-shafts\render.ps1
```

Use `-Samples 48 -Width 160 -Height 120 -Threads 1` for a quick preview. The defaults render both images at 480 × 360, 384 samples per pixel, depth 4, and four threads. The medium seed is 184. For repeatable comparisons across runs, use `-Threads 1`; multithreaded scheduling can affect the inherited light and BSDF random streams.

## Report paragraph

I built a room with a four-pane window and placed a light outside it. With the camera and lighting fixed, the zero-density render shows where light reaches the surfaces. Adding homogeneous fog makes the beams visible in the room because the fog scatters light toward the camera. The window frame separates the beams by blocking light between the panes.

## Recording script

“I built this window scene to show light shafts. Without fog, light shows up on the surfaces. With fog, scattering makes the beams visible inside the room, and the window frame separates them.”
