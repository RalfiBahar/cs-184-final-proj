"""End-to-end scene handoff checks. Run with the compiled render_backlit path."""
import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[1]
scene = root / 'scenes/backlit-cloud'
exe = Path(sys.argv[1]).resolve()
configs = {}
for tag in ('g0', 'g05', 'g08'):
    rows = [line.split() for line in (scene / f'backlit_{tag}.vol').read_text().splitlines()]
    configs[tag] = {row[0]: row[1:] for row in rows if row}
base = {k: v for k, v in configs['g0'].items() if k != 'phase_g'}
assert all({k: v for k, v in c.items() if k != 'phase_g'} == base for c in configs.values())
assert [float(configs[t]['phase_g'][0]) for t in configs] == [0, .5, .8]
with tempfile.TemporaryDirectory() as tmp:
    def render(tag, name):
        out = Path(tmp) / f'{name}.png'
        subprocess.run([str(exe), str(scene/'backlit.dae'), str(scene/'backlit.cam'),
                        str(scene/f'backlit_{tag}.vol'), str(out), '48', '48', '64', '6'], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return out, json.loads(Path(str(out)+'.json').read_text())
    outputs = {tag: render(tag, tag) for tag in ('g0', 'g05', 'g08', 'vacuum')}
    duplicate, _ = render('g08', 'repeat')
    assert duplicate.read_bytes() == outputs['g08'][0].read_bytes(), 'Repeated render differs'
    assert Path(str(duplicate)+'.linear.csv').read_bytes() == Path(str(outputs['g08'][0])+'.linear.csv').read_bytes()
    assert outputs['vacuum'][1]['mean_linear_radiance'] == 0, 'Vacuum must have no visible cloud'
    means = [outputs[t][1]['mean_linear_radiance'] for t in ('g0','g05','g08')]
    assert 0 < means[0] < means[1] < means[2], f'Backlight ordering failed: {means}'
    # Dense core should be darker than the outer region of this fixed preset.
    center, rim = [], []
    with Path(str(outputs['g08'][0])+'.linear.csv').open() as f:
        for row in csv.DictReader(f):
            x, y = (float(row['x'])+.5-24)/24, (float(row['y'])+.5-24)/24
            radius = (x/.8)**2 + (y/.6)**2
            if radius < .12: center.append(float(row['r']))
            if .4 < radius < .7: rim.append(float(row['r']))
    assert sum(rim)/len(rim) > sum(center)/len(center), 'Expected bright rim is absent'
    bad_camera = Path(tmp) / 'bad.cam'
    bad_camera.write_text('1 2 3')
    invalid = subprocess.run([str(exe), str(scene/'backlit.dae'), str(bad_camera),
                              str(scene/'backlit_g08.vol'), str(Path(tmp)/'invalid.png'),
                              '48','48','1','6'], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    assert invalid.returncode != 0 and b'30 finite settings' in invalid.stderr
print('PASS: identical comparison settings, exact repeatability, vacuum control, HG ordering, bright rim')
