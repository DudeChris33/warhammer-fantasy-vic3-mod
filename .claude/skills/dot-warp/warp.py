"""Dot warp: project a source map's layers onto the canvas through paired dots (thin-plate spline).

Built from the accepted Cathay warp (2026-11-26) and the Lustria/Naggaroth warp (2026-11-04);
see SKILL.md for when to use what. Run from the repo root with the mapgen venv. One work folder per
job (default scratchpad/dotwarp/<name>/), never inside sources/. Subcommands:

  extract  --parch ORA --canvas ORA [--name N] [--canvas-offset X Y] [--dots-match dot]
           every layer by NAME (Chris reorders and adds layers between exports), placed at its own
           x/y offset; dots = exact-colour components of the VISIBLE layers whose name contains
           --dots-match; specks under 4 px dropped, blobs over --max-dot-px reported as strays.
           Prints what moved since the last pairs.json.
  pair     colour first; a repeated colour is assigned one-to-one (Hungarian) against an affine fit,
           iterated until stable. Prints count mismatches, unpaired dots and per-pair residuals.
  from-dots WORKDIR   pairs.json from an anchor-dots work folder's dots.json (Claude-proposed dots).
  fit      [--drop NAMES]  affine and thin-plate leave-one-out, folds, worst pairs -> report.json
  project  [--lines L,..] [--flat L,..] [--images L,..] [--drop NAMES] [--out SUB] [--src-image P]
           warp parchment layers into the canvas frame: lines keep unbroken at full alpha, flat fills
           by nearest, images bilinear. Writes warped_<layer>.png, <name>_on_canvas.ora, review.png,
           report.json (with per-layer component counts and share outside the dot hull).
  compare  --drop NAME     the line layers with and without one dot, side by side, plus the numbers
  homography BEFORE AFTER  fit the projective transform between two outline layers (a GIMP handle
           transform Chris drew) from their polygon vertices -> homography.json
  ht-dots  --H FILE        canvas dots placed where a parchment->canvas homography puts each
           parchment dot: a dots layer Chris can paste in and then edit dot by dot

--work DIR picks the folder (default: the last one extract set up, scratchpad/dotwarp/.current).
"""
import argparse, io, json, os, sys, zipfile, xml.etree.ElementTree as ET
import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage as nd
from scipy.interpolate import RBFInterpolator
from scipy.optimize import linear_sum_assignment
from scipy.spatial import Delaunay

Image.MAX_IMAGE_PIXELS = None
ROOT = os.path.join('scratchpad', 'dotwarp')
SPECK_PX = 4


# ---------------------------------------------------------------- io
def work_dir(a):
    if getattr(a, 'work', None):
        return a.work
    cur = os.path.join(ROOT, '.current')
    if not os.path.exists(cur):
        sys.exit('no work folder: run extract first or pass --work')
    return open(cur).read().strip()


def safe(name):
    return ''.join(c if c.isalnum() or c in '-_' else '_' for c in name)


def read_ora(path):
    """[(name, visible, rgba frame-sized array)] top to bottom; RGB zeroed under alpha 0 (erased strokes keep hidden RGB)."""
    z = zipfile.ZipFile(path); st = ET.fromstring(z.read('stack.xml'))
    W, H = int(st.get('w')), int(st.get('h')); out = []
    for L in st.iter('layer'):
        im = np.array(Image.open(io.BytesIO(z.read(L.get('src')))).convert('RGBA'))
        x, y = int(float(L.get('x', 0))), int(float(L.get('y', 0)))
        a = np.zeros((H, W, 4), np.uint8)
        ys, xs = slice(max(y, 0), min(y + im.shape[0], H)), slice(max(x, 0), min(x + im.shape[1], W))
        a[ys, xs] = im[ys.start - y:ys.stop - y, xs.start - x:xs.stop - x]
        a[a[..., 3] == 0, :3] = 0
        out.append((L.get('name'), L.get('visibility', 'visible') == 'visible', a))
    return out, (W, H)


def find_dots(a, max_px):
    """Exact-colour components of the opaque pixels -> (dots [(rgb, (x, y))], specks, strays)."""
    op = a[..., 3] > 0; dots, specks, strays = [], [], []
    if not op.any():
        return dots, specks, strays
    for c in np.unique(a[op][:, :3], axis=0):
        m = op & np.all(a[..., :3] == c, -1)
        lab, n = nd.label(m, structure=np.ones((3, 3)))
        if not n:
            continue
        sizes = nd.sum(m, lab, range(1, n + 1)); cms = nd.center_of_mass(m, lab, range(1, n + 1))
        for s, (cy, cx) in zip(sizes, cms):
            rec = (tuple(int(v) for v in c), (float(cx), float(cy)))
            (specks if s < SPECK_PX else strays if s > max_px else dots).append(rec + (int(s),) if s > max_px or s < SPECK_PX else rec)
    return dots, specks, strays


def hexc(c):
    return '%02x%02x%02x' % tuple(c)


def load_pairs(W, drop=()):
    P = json.load(open(os.path.join(W, 'pairs.json')))
    drop = set(drop or ())
    return [p for p in P if p['name'] not in drop and hexc(p['colour']) not in drop]


def tps(src, dst):
    return RBFInterpolator(src, dst, kernel='thin_plate_spline', degree=1)


def affine_fit(src, dst):
    A = np.c_[src, np.ones(len(src))]; M, *_ = np.linalg.lstsq(A, dst, rcond=None)
    return lambda q: np.c_[q, np.ones(len(q))] @ M


def png_bytes(im):
    b = io.BytesIO(); im.save(b, 'PNG'); return b.getvalue()


def write_ora(path, layers, size):
    """layers: [(name, PIL RGBA, opacity, visible)] top to bottom."""
    W, H = size; stack = '<?xml version="1.0" encoding="UTF-8"?><image w="%d" h="%d"><stack>' % (W, H)
    merged = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    for nm, im, op, vis in reversed(layers):
        if vis:
            a = np.array(im.convert('RGBA')); a[..., 3] = (a[..., 3] * op).astype(np.uint8); merged.alpha_composite(Image.fromarray(a))
    with zipfile.ZipFile(path, 'w') as z:
        z.writestr('mimetype', 'image/openraster', compress_type=zipfile.ZIP_STORED)
        for i, (nm, im, op, vis) in enumerate(layers):
            z.writestr(f'data/{i:03d}.png', png_bytes(im))
            stack += (f'<layer src="data/{i:03d}.png" name="{nm}" x="0" y="0" opacity="{op}" '
                      f'visibility="{"visible" if vis else "hidden"}" composite-op="svg:src-over" />')
        z.writestr('stack.xml', stack + '</stack></image>')
        z.writestr('mergedimage.png', png_bytes(merged.convert('RGB')))
        th = merged.convert('RGB'); th.thumbnail((256, 256)); z.writestr('Thumbnails/thumbnail.png', png_bytes(th))


# ---------------------------------------------------------------- extract / pair
def cmd_extract(a):
    name = a.name or safe(os.path.splitext(os.path.basename(a.parch))[0])
    W = a.work or os.path.join(ROOT, name); os.makedirs(W, exist_ok=True)
    os.makedirs(ROOT, exist_ok=True); open(os.path.join(ROOT, '.current'), 'w').write(W)
    cfg = dict(parch=a.parch, canvas=a.canvas, canvas_offset=a.canvas_offset, dots_match=a.dots_match, name=name)
    side = {}
    for key, path in (('P', a.parch), ('C', a.canvas)):
        layers, size = read_ora(path); cfg[f'{key}_size'] = size; cfg[f'{key}_layers'] = [n for n, _, _ in layers]
        merged = np.zeros(layers[0][2].shape, np.uint8)
        for li, (nm, vis, arr) in enumerate(layers):
            Image.fromarray(arr).save(os.path.join(W, f'L_{key}_{safe(nm)}.png'))
            cover = float((arr[..., 3] > 0).mean())
            if a.dots_match.lower() in nm.lower() and (li == len(layers) - 1 or cover > 0.02):
                # the base image often carries "dots" in its file name (cathay-dots-parchment.png)
                print(f'{key} layer {nm!r} matches {a.dots_match!r} but is the base or {cover:.0%} opaque: not a dots layer')
            elif a.dots_match.lower() in nm.lower() and vis:
                m = arr[..., 3] > 0; merged[m] = arr[m]
                print(f'{key} dots layer {nm!r}: {int(m.sum())} px')
            elif a.dots_match.lower() in nm.lower():
                print(f'{key} dots layer {nm!r} is hidden: ignored')
        Image.fromarray(merged).save(os.path.join(W, f'L_{key}_DOTS.png'))
        dots, specks, strays = find_dots(merged, a.max_dot_px)
        print(f'{key}: {len(dots)} dots, {len(specks)} specks dropped, {len(strays)} strays (> {a.max_dot_px} px) ignored')
        for s in specks: print('   speck', s)
        for s in strays: print('   STRAY', s)
        side[key] = dots
    cfg['canvas_base'] = cfg['C_layers'][-1]
    json.dump(cfg, open(os.path.join(W, 'config.json'), 'w'), indent=1)
    json.dump({k: [(list(c), list(xy)) for c, xy in v] for k, v in side.items()}, open(os.path.join(W, 'dots_raw.json'), 'w'))
    prev = os.path.join(W, 'pairs.json')
    if os.path.exists(prev):
        old = json.load(open(prev)); ox, oy = cfg['canvas_offset']
        for key, k2, off in (('P', 'parch', (0, 0)), ('C', 'canvas', (ox, oy))):
            new = [(c, (xy[0] + off[0], xy[1] + off[1])) for c, xy in side[key]]
            for o in old:
                d = [np.hypot(xy[0] - o[k2][0], xy[1] - o[k2][1]) for c, xy in new if list(c) == o['colour']]
                if not d or min(d) > 2:
                    print(f'  since last pairs.json: {k2} {o["name"]} moved or removed (nearest same colour {min(d) if d else "none"} px)')
    print('work folder', W, '| next: pair')


def assign(P, C, M):
    """Per colour, one-to-one assignment of parchment dots to canvas dots minimising distance to M(parch)."""
    pairs = []
    for c in sorted(P):
        if c not in C:
            continue
        pred = M(np.array(P[c])); cand = np.array(C[c])
        D = np.hypot(*(pred[:, None] - cand[None]).transpose(2, 0, 1))
        ri, ci = linear_sum_assignment(D)
        pairs += [(c, P[c][i], C[c][j]) for i, j in zip(ri, ci)]
    return pairs


def cmd_pair(a):
    W = work_dir(a); cfg = json.load(open(os.path.join(W, 'config.json'))); raw = json.load(open(os.path.join(W, 'dots_raw.json')))
    ox, oy = cfg['canvas_offset']
    from collections import defaultdict
    P, C = defaultdict(list), defaultdict(list)
    for c, xy in raw['P']: P[tuple(c)].append(tuple(xy))
    for c, xy in raw['C']: C[tuple(c)].append((xy[0] + ox, xy[1] + oy))
    for c in P:
        if c not in C: print('parchment colour with no canvas dot:', hexc(c), [tuple(np.round(x)) for x in P[c]])
        elif len(P[c]) != len(C[c]): print(f'COUNT MISMATCH {hexc(c)}: parchment {len(P[c])}, canvas {len(C[c])}')
    for c in C:
        if c not in P: print('canvas colour with no parchment dot:', hexc(c), [tuple(np.round(x)) for x in C[c]])
    uniq = [c for c in P if len(P[c]) == 1 and len(C.get(c, [])) == 1]
    if len(uniq) >= 3:
        M = affine_fit(np.array([P[c][0] for c in uniq]), np.array([C[c][0] for c in uniq]))
    else:  # every colour repeats (Lustria): start from y order within each colour
        start = []
        for c in P:
            if c in C:
                n = min(len(P[c]), len(C[c]))
                start += list(zip(sorted(P[c], key=lambda p: p[1])[:n], sorted(C[c], key=lambda p: p[1])[:n]))
        M = affine_fit(np.array([s for s, _ in start]), np.array([d for _, d in start]))
    prev = None
    for it in range(30):
        pairs = assign(P, C, M)
        key = sorted((hexc(c), tuple(np.round(s, 1)), tuple(np.round(d, 1))) for c, s, d in pairs)
        if key == prev:
            break
        prev = key; M = affine_fit(np.array([s for _, s, _ in pairs]), np.array([d for _, _, d in pairs]))
    res = np.hypot(*(M(np.array([s for _, s, _ in pairs])) - np.array([d for _, _, d in pairs])).T)
    out, count = [], defaultdict(int)
    for (c, s, d), r in sorted(zip(pairs, res), key=lambda t: (hexc(t[0][0]), t[0][1][1])):
        nm = f'{hexc(c)}_{count[c]}' if len(P[c]) > 1 else hexc(c); count[c] += 1
        out.append(dict(name=nm, colour=list(c), parch=[float(s[0]), float(s[1])], canvas=[float(d[0]), float(d[1])], affine_res=round(float(r), 1)))
    used = {(round(o['canvas'][0], 1), round(o['canvas'][1], 1)) for o in out}
    for c in C:
        for xy in C[c]:
            if (round(xy[0], 1), round(xy[1], 1)) not in used and c in P:
                print('UNPAIRED canvas dot', hexc(c), tuple(np.round(xy)))
    json.dump(out, open(os.path.join(W, 'pairs.json'), 'w'), indent=1)
    med = np.median(res)
    print(f'{len(out)} pairs, affine residual median {med:.1f} px (after {it + 1} assignment passes)')
    for o in sorted(out, key=lambda o: -o['affine_res'])[:8]:
        flag = '  <- check this pair' if o['affine_res'] > 3 * med and o['affine_res'] > 40 else ''
        print(f'  {o["name"]:12s} parch {np.round(o["parch"])} canvas {np.round(o["canvas"])} affine res {o["affine_res"]}{flag}')


def cmd_from_dots(a):
    W = work_dir(a); D = json.load(open(os.path.join(a.workdir, 'dots.json')))
    out = [dict(name=o['name'], colour=o['rgb'], parch=o['src'], canvas=o['canvas'], confidence=o.get('confidence')) for o in D]
    json.dump(out, open(os.path.join(W, 'pairs.json'), 'w'), indent=1); print(len(out), 'pairs from', a.workdir)


# ---------------------------------------------------------------- fit
def fit_stats(pairs, frame=None):
    P = np.array([p['parch'] for p in pairs], float); C = np.array([p['canvas'] for p in pairs], float)
    lt, la = [], []
    for i in range(len(P)):
        m = np.arange(len(P)) != i
        lt.append(float(np.hypot(*(tps(P[m], C[m])(P[i:i + 1])[0] - C[i]))))
        la.append(float(np.hypot(*(affine_fit(P[m], C[m])(P[i:i + 1])[0] - C[i]))))
    inv = tps(C, P); lo, hi = C.min(0), C.max(0)
    gy, gx = np.mgrid[lo[1]:hi[1]:10, lo[0]:hi[0]:10]
    q = np.c_[gx.ravel(), gy.ravel()].astype(float); q = q[Delaunay(C).find_simplex(q) >= 0]
    p = inv(q); J = np.stack([inv(q + [1, 0]) - p, inv(q + [0, 1]) - p], 2)
    folds = int(((J[:, 0, 0] * J[:, 1, 1] - J[:, 0, 1] * J[:, 1, 0]) <= 0).sum())
    rms = float(np.sqrt(((affine_fit(P, C)(P) - C) ** 2).sum(1).mean()))
    return dict(pairs=len(P), affine_rms=round(rms, 1), loo_tps_median=round(float(np.median(lt)), 1),
                loo_tps_p95=round(float(np.percentile(lt, 95)), 1), loo_affine_median=round(float(np.median(la)), 1),
                folds=folds, fold_grid_points=len(q),
                loo=sorted([[p_['name'], round(t, 1), round(f, 1)] for p_, t, f in zip(pairs, lt, la)], key=lambda r: -r[1]))


def cmd_fit(a):
    W = work_dir(a); pairs = load_pairs(W, a.drop); s = fit_stats(pairs)
    print(json.dumps({k: v for k, v in s.items() if k != 'loo'}))
    print('worst (name, thin-plate LOO, affine LOO):')
    for r in s['loo'][:10]: print('  ', r)
    print('thin-plate should beat affine clearly; if it does not, the source projection or one wrong pair is the problem')
    json.dump(s, open(os.path.join(W, 'fit.json'), 'w'), indent=1)


# ---------------------------------------------------------------- project
def warp_maps(pairs, psize, csize, step=8):
    P = np.array([p['parch'] for p in pairs], float); C = np.array([p['canvas'] for p in pairs], float)
    fwd, inv = tps(P, C), tps(C, P); pw, ph = psize; W, H = csize
    t = np.linspace(0, 1, 200)
    edge = np.concatenate([np.c_[t * (pw - 1), 0 * t], np.c_[t * (pw - 1), 0 * t + ph - 1], np.c_[0 * t, t * (ph - 1)], np.c_[0 * t + pw - 1, t * (ph - 1)]])
    fe = fwd(edge); x0, y0 = np.floor(fe.min(0)).astype(int) - 2; x1, y1 = np.ceil(fe.max(0)).astype(int) + 2
    x0, y0, x1, y1 = max(x0, 0), max(y0, 0), min(x1, W), min(y1, H)
    gx, gy = np.arange(x0, x1 + step, step), np.arange(y0, y1 + step, step); GX, GY = np.meshgrid(gx, gy)
    src = inv(np.c_[GX.ravel(), GY.ravel()]).reshape(len(gy), len(gx), 2)
    yy, xx = np.mgrid[y0:y1, x0:x1]; fy, fx = (yy - y0) / step, (xx - x0) / step
    sx = nd.map_coordinates(src[..., 0], [fy, fx], order=1); sy = nd.map_coordinates(src[..., 1], [fy, fx], order=1)
    return (x0, y0, x1, y1), sx, sy, fwd


def warp_layer(arr, kind, box, sx, sy, csize):
    x0, y0, x1, y1 = box; W, H = csize; lh, lw = arr.shape[:2]; a = arr.astype(np.float32)
    ins = (sx >= 0) & (sx <= lw - 1) & (sy >= 0) & (sy <= lh - 1); out = np.zeros((y1 - y0, x1 - x0, 4), np.uint8)
    iy = np.clip(np.round(sy), 0, lh - 1).astype(int); ix = np.clip(np.round(sx), 0, lw - 1).astype(int)
    if kind == 'lines':  # bilinear alpha >= 0.3 at full alpha: a stretched 1-2 px line stays unbroken
        al = nd.map_coordinates(a[..., 3], [sy, sx], order=1, cval=0) / 255; keep = (al >= 0.3) & ins
        col = a[iy, ix, :3]; opq = a[..., 3] > 0
        if opq.any():
            col[a[iy, ix, 3] == 0] = a[opq][:, :3].mean(0)
        out[..., :3] = col.astype(np.uint8); out[..., 3] = np.where(keep, 255, 0)
    elif kind == 'flat':  # nearest: flat fills keep their exact colours
        out[:] = arr[iy, ix]; out[~ins] = 0
    else:
        for k in range(4):
            out[..., k] = nd.map_coordinates(a[..., k], [sy, sx], order=1, mode='nearest').clip(0, 255).astype(np.uint8)
        out[~ins, 3] = 0
    f = np.zeros((H, W, 4), np.uint8); f[y0:y1, x0:x1] = out
    return f


def components(arr):
    m = arr[..., 3] > 0
    return int(nd.label(m, structure=np.ones((3, 3)))[1]) if m.any() else 0


def canvas_base(W, cfg, override=None):
    if override:
        return np.array(Image.open(override).convert('RGBA'))
    b = np.array(Image.open(os.path.join(W, f'L_C_{safe(cfg["canvas_base"])}.png')))
    ox, oy = cfg['canvas_offset']
    if ox or oy:
        sys.exit('canvas .ora is offset into the full canvas: pass --canvas-image (the full canvas) to project')
    return b


def cmd_project(a):
    W = work_dir(a); cfg = json.load(open(os.path.join(W, 'config.json'))); pairs = load_pairs(W, a.drop)
    OUT = os.path.join(W, a.out) if a.out else W; os.makedirs(OUT, exist_ok=True)
    base = canvas_base(W, cfg, a.canvas_image); csize = (base.shape[1], base.shape[0])
    layers = []
    for kind, lst in (('lines', a.lines), ('flat', a.flat), ('image', a.images)):
        for nm in [s for s in (lst or '').split(',') if s]:
            p = os.path.join(W, f'L_P_{safe(nm)}.png')
            if not os.path.exists(p):
                sys.exit(f'no parchment layer {nm!r}; have: {cfg["P_layers"]}')
            layers.append((nm, kind, np.array(Image.open(p))))
    if a.src_image:
        layers.append((os.path.basename(a.src_image), 'image', np.array(Image.open(a.src_image).convert('RGBA'))))
    if not layers:
        sys.exit('nothing to project: pass --lines / --flat / --images (parchment layer names) or --src-image')
    psize = (layers[0][2].shape[1], layers[0][2].shape[0])
    box, sx, sy, fwd = warp_maps(pairs, psize, csize)
    C = np.array([p['canvas'] for p in pairs], float); hull = Delaunay(C)
    stats = fit_stats(pairs); rep = {k: v for k, v in stats.items()}; rep['layers'] = {}; rep['canvas_bbox'] = list(map(int, box))
    out_layers, first_image = [], True
    for nm, kind, arr in layers:
        w = warp_layer(arr, kind, box, sx, sy, csize); Image.fromarray(w).save(os.path.join(OUT, f'warped_{safe(nm)}.png'))
        ys, xs = np.nonzero(w[..., 3] > 0)
        outside = float((hull.find_simplex(np.c_[xs, ys][::7]) < 0).mean()) if len(xs) else 0.0
        rep['layers'][nm] = dict(kind=kind, source_components=components(arr), warped_components=components(w),
                                 source_px=int((arr[..., 3] > 0).sum()), warped_px=int(len(xs)), share_outside_dot_hull=round(outside, 3))
        vis = kind != 'image' or first_image  # only the first image layer starts visible
        first_image = first_image and kind != 'image'
        out_layers.append((f'{nm} (warped)', Image.fromarray(w), 1.0 if kind != 'image' else 0.5, vis))
    # dots: canvas as drawn, parchment dots carried through the warp (hidden, for checking)
    cd = np.zeros((csize[1], csize[0], 4), np.uint8); pdw = np.zeros_like(cd)
    for p in pairs:
        for arr_, xy in ((cd, p['canvas']), (pdw, fwd(np.array([p['parch']]))[0])):
            x, y = int(round(xy[0])), int(round(xy[1]))
            if 1 <= x < csize[0] - 1 and 1 <= y < csize[1] - 1:
                arr_[y - 1:y + 2, x - 1:x + 2] = list(p['colour']) + [255]
    ora_layers = [('canvas dots', Image.fromarray(cd), 1.0, True), ('parchment dots (warped)', Image.fromarray(pdw), 1.0, False)]
    ora_layers += [l for l in out_layers if l[2] == 1.0] + [l for l in out_layers if l[2] != 1.0]
    ora_layers.append(('canvas', Image.fromarray(base), 1.0, True))
    write_ora(os.path.join(OUT, f'{cfg["name"]}_on_canvas.ora'), ora_layers, csize)
    review(OUT, base, out_layers, pairs, stats, box, a.mask)
    json.dump(rep, open(os.path.join(OUT, 'report.json'), 'w'), indent=1)
    print(json.dumps({k: v for k, v in rep.items() if k not in ('loo', 'layers')}))
    for nm, s in rep['layers'].items(): print('  layer', nm, s)
    for r in stats['loo'][:6]: print('  worst LOO', r)
    print('wrote', OUT)


def review(OUT, base, out_layers, pairs, stats, box, mask, name='review.png', mark=None):
    x0, y0, x1, y1 = box; pad = 40; H, W = base.shape[:2]
    cx0, cy0, cx1, cy1 = max(x0 - pad, 0), max(y0 - pad, 0), min(x1 + pad, W), min(y1 + pad, H)
    m = base[cy0:cy1, cx0:cx1, :3].astype(np.float32)  # crop first: full-canvas float frames are 340 MB each
    for nm, im, op, vis in reversed(out_layers):
        if vis:
            a = np.asarray(im)[cy0:cy1, cx0:cx1].astype(np.float32); al = a[..., 3:4] / 255 * (0.5 if op != 1.0 else 1.0)
            m = m * (1 - al) + a[..., :3] * al
    rv = m.clip(0, 255).astype(np.uint8)
    if mask and os.path.exists(mask):
        mk = Image.open(mask)
        if mk.size == (W, H):
            sea = nd.binary_opening(np.array(mk.convert('L').crop((cx0, cy0, cx1, cy1))) < 128, iterations=6)
            rv[sea ^ nd.binary_erosion(sea)] = (0, 255, 255)
    im = Image.fromarray(rv); d = ImageDraw.Draw(im); loo = {r[0]: r[1] for r in stats['loo']}
    for p in pairs:
        x, y = p['canvas'][0] - cx0, p['canvas'][1] - cy0
        d.ellipse([x - 9, y - 9, x + 9, y + 9], outline=(0, 0, 0), width=3)
        d.text((x + 11, y - 8), f'{p["name"]} {loo.get(p["name"], 0):.0f}', fill=(255, 255, 255), stroke_width=2, stroke_fill=(0, 0, 0))
    if mark is not None:
        (ax, ay), (bx, by) = mark; ax -= cx0; ay -= cy0; bx -= cx0; by -= cy0
        d.line([(bx - 12, by), (bx + 12, by)], fill=(255, 0, 0), width=3); d.line([(bx, by - 12), (bx, by + 12)], fill=(255, 0, 0), width=3)
        d.line([(ax, ay), (bx, by)], fill=(255, 0, 0), width=1)
    k = min(1.0, 2400 / im.width); im = im.resize((int(im.width * k), int(im.height * k)), Image.LANCZOS) if k < 1 else im
    im.save(os.path.join(OUT, name)); return im


def cmd_compare(a):
    W = work_dir(a); cfg = json.load(open(os.path.join(W, 'config.json'))); allp = load_pairs(W); drop = load_pairs(W, a.drop)
    if len(drop) == len(allp):
        sys.exit(f'{a.drop} matches no pair')
    base = canvas_base(W, cfg, a.canvas_image); csize = (base.shape[1], base.shape[0])
    names = [s for s in (a.lines or '').split(',') if s]
    arrs = [(nm, np.array(Image.open(os.path.join(W, f'L_P_{safe(nm)}.png')))) for nm in names]
    psize = (arrs[0][1].shape[1], arrs[0][1].shape[0]); panels, rows = [], []
    gone = [p for p in allp if p not in drop]
    boxes = [warp_maps(p, psize, csize, step=64)[0] for p in (allp, drop)]
    union = (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))
    for tag, pairs in (('with', allp), ('without', drop)):
        box, sx, sy, fwd = warp_maps(pairs, psize, csize); st = fit_stats(pairs)
        ol = [(nm, Image.fromarray(warp_layer(ar, 'lines', box, sx, sy, csize)), 1.0, True) for nm, ar in arrs]
        mark = None
        if tag == 'without':
            g = gone[0]; mark = (g['canvas'], fwd(np.array([g['parch']]))[0])
            print(f'without {g["name"]}: the other pairs put it at {np.round(mark[1])}, '
                  f'{np.hypot(*(np.array(mark[1]) - g["canvas"])):.0f} px from its canvas dot {np.round(g["canvas"])}')
        panels.append(review(W, base, ol, pairs, st, union, a.mask, name=f'compare_{tag}.png', mark=mark))  # same crop both sides
        rows.append((tag, st))
    h = max(p.height for p in panels); o = Image.new('RGB', (sum(p.width for p in panels) + 10, h), (30, 30, 30))
    o.paste(panels[0], (0, 0)); o.paste(panels[1], (panels[0].width + 10, 0)); o.save(os.path.join(W, 'compare.png'))
    print('| | with | without |\n|---|---|---|')
    for k in ('pairs', 'affine_rms', 'loo_tps_median', 'loo_tps_p95', 'folds'):
        print(f'| {k} | {rows[0][1][k]} | {rows[1][1][k]} |')
    print('wrote', os.path.join(W, 'compare.png'))


# ---------------------------------------------------------------- handle transform
def homog(src, dst):
    A = []
    for (x, y), (u, v) in zip(src, dst):
        A += [[-x, -y, -1, 0, 0, 0, u * x, u * y, u], [0, 0, 0, -x, -y, -1, v * x, v * y, v]]
    _, _, Vt = np.linalg.svd(np.array(A, float)); H = Vt[-1].reshape(3, 3); return H / H[2, 2]


def happly(H, p):
    q = np.c_[p, np.ones(len(p))] @ H.T; return q[:, :2] / q[:, 2:]


def outline_poly(path, tol):
    from skimage import measure
    m = np.array(Image.open(path).convert('RGBA'))[..., 3] > 0
    filled = nd.binary_fill_holes(nd.binary_closing(m, iterations=3))
    inner = filled & ~nd.binary_dilation(m, iterations=1)  # interior only, so the two line widths drop out
    lab, n = nd.label(inner); inner = lab == 1 + int(np.argmax(nd.sum(inner, lab, range(1, n + 1))))
    ys, xs = np.nonzero(inner); y0, x0 = ys.min() - 2, xs.min() - 2
    crop = np.pad(inner[ys.min():ys.max() + 1, xs.min():xs.max() + 1], 2)
    c = max(measure.find_contours(crop.astype(float), 0.5), key=len)
    ap = measure.approximate_polygon(c, tolerance=tol)[:-1]
    return np.c_[ap[:, 1] + x0, ap[:, 0] + y0]


def cmd_homography(a):
    W = work_dir(a)
    for tol in (3, 5, 8, 12):
        b, af = outline_poly(a.before, tol), outline_poly(a.after, tol)
        if len(b) == len(af): break
    else:
        sys.exit(f'vertex counts never matched ({len(b)} vs {len(af)}): simplify the outlines')
    best = None
    for flip in (False, True):
        aa = af[::-1] if flip else af
        for k in range(len(aa)):
            d = np.roll(aa, k, axis=0); H = homog(b, d); r = np.hypot(*(happly(H, b) - d).T)
            if best is None or r.max() < best[0]: best = (r.max(), H, r)
    rmax, H, r = best
    print(f'{len(b)} vertices, residual max {rmax:.1f} px, mean {r.mean():.2f} px')
    json.dump(dict(H_before_to_after=H.tolist(), before=a.before, after=a.after, vertex_residual_max=round(float(rmax), 2)),
              open(os.path.join(W, 'homography.json'), 'w'), indent=1)
    print('wrote homography.json (before -> after, in the frame the two outlines share)')


def cmd_ht_dots(a):
    W = work_dir(a); cfg = json.load(open(os.path.join(W, 'config.json'))); pairs = load_pairs(W)
    Hm = np.array(json.load(open(a.H))[a.key]); Wc, Hc = cfg['C_size']; ox, oy = cfg['canvas_offset']
    lay = np.zeros((Hc, Wc, 4), np.uint8); moved, out = [], []
    for p in pairs:
        q = happly(Hm, np.array([p['parch']]))[0]; moved.append(np.hypot(*(q - p['canvas'])))
        x, y = int(round(q[0] - ox)), int(round(q[1] - oy))
        if 1 <= x < Wc - 1 and 1 <= y < Hc - 1: lay[y - 1:y + 2, x - 1:x + 2] = list(p['colour']) + [255]
        out.append(dict(p, canvas=[float(q[0]), float(q[1])]))
    Image.fromarray(lay).save(os.path.join(W, 'ht_dots_layer.png')); json.dump(out, open(os.path.join(W, 'ht_pairs.json'), 'w'), indent=1)
    print(f'{len(out)} dots placed by the transform; they move a median {np.median(moved):.0f} px from the current canvas dots')
    print('ht_dots_layer.png is a full canvas-frame dots layer (3x3, same colours): Chris pastes it in place of his dots layer')


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--work'); sp = ap.add_subparsers(dest='cmd', required=True)
    p = sp.add_parser('extract'); p.add_argument('--parch', required=True); p.add_argument('--canvas', required=True)
    p.add_argument('--name'); p.add_argument('--canvas-offset', type=int, nargs=2, default=[0, 0])
    p.add_argument('--dots-match', default='dot'); p.add_argument('--max-dot-px', type=int, default=64); p.set_defaults(f=cmd_extract)
    sp.add_parser('pair').set_defaults(f=cmd_pair)
    p = sp.add_parser('from-dots'); p.add_argument('workdir'); p.set_defaults(f=cmd_from_dots)
    p = sp.add_parser('fit'); p.add_argument('--drop', type=lambda s: s.split(','), default=[]); p.set_defaults(f=cmd_fit)
    p = sp.add_parser('project')
    for o in ('--lines', '--flat', '--images', '--out', '--src-image', '--canvas-image'): p.add_argument(o)
    p.add_argument('--drop', type=lambda s: s.split(','), default=[]); p.add_argument('--mask', default='mapgen/derived/land_sea_mask.png')
    p.set_defaults(f=cmd_project)
    p = sp.add_parser('compare'); p.add_argument('--drop', type=lambda s: s.split(','), required=True); p.add_argument('--lines', required=True)
    p.add_argument('--canvas-image'); p.add_argument('--mask', default='mapgen/derived/land_sea_mask.png'); p.set_defaults(f=cmd_compare)
    p = sp.add_parser('homography'); p.add_argument('before'); p.add_argument('after'); p.set_defaults(f=cmd_homography)
    p = sp.add_parser('ht-dots'); p.add_argument('--H', required=True); p.add_argument('--key', default='parch_to_canvas_homography'); p.set_defaults(f=cmd_ht_dots)
    a = ap.parse_args(); a.f(a)


if __name__ == '__main__':
    main()
