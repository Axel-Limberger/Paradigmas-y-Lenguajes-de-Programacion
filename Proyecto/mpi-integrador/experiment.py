#!/usr/bin/env python3
"""
Experimento de speedup para la compresión paralela de imágenes.

Corre el programa para distintos números de procesos (por defecto 1,2,4,8),
mide el tiempo de la fase de compresión y genera:
    - resultados.csv   (datos crudos)
    - resultados.md    (tabla Markdown lista para pegar en el informe)
    - speedup.png      (speedup vs procesos, con curva ideal)
    - tiempo.png       (tiempo de compresión vs procesos)

Dos modos:

  --mode real     Corre el programa real con MPI: `mpirun -np N python3 main.py`.
                  Requiere OpenMPI/MPICH + mpi4py instalados. Es el modo que
                  hay que usar para el informe (números reales del cluster).

  --mode emulate  Emula la misma fase de compresión con procesos locales de
                  Python (multiprocessing). No requiere MPI. Sirve para medir
                  el speedup de cómputo en esta PC y para probar el flujo.

  --mode auto     Usa 'real' si hay mpirun + mpi4py; si no, 'emulate'.

Uso:
    python3 experiment.py --mode auto --procs 1,2,4,8,16 --reps 3
    python3 experiment.py --mode real --procs 1,2,4,8
"""

import argparse
import csv
import multiprocessing as mp
import os
import re
import shutil
import statistics
import subprocess
import sys
import time
import zlib

from PIL import Image, ImageDraw, ImageFont

import main as app  # reutilizamos split_ranges (sin inicializar MPI)


# ---------------------------------------------------------------------------
# Emulación con procesos locales (multiprocessing)
# ---------------------------------------------------------------------------

def _compress_worker(payload):
    """Comprime una franja y devuelve (bytes_comprimidos, tiempo_zlib)."""
    raw, level = payload
    t0 = time.perf_counter()
    comp = zlib.compress(raw, level)
    return comp, time.perf_counter() - t0


def _load(image_path):
    im = Image.open(image_path).convert("RGB")
    ancho, alto = im.size
    return ancho, alto, im.tobytes()


def _strips(ob, ancho, alto, procs):
    rowbytes = ancho * 3
    rangos = app.split_ranges(alto, procs)
    return rangos, [ob[y1 * rowbytes:(y1 + h) * rowbytes] for (y1, h) in rangos]


def _seq_compress_time(strips, level):
    t0 = time.perf_counter()
    for s in strips:
        zlib.compress(s, level)
    return time.perf_counter() - t0


def _par_compress(strips, procs, level, ctx):
    """Corre `procs` compresiones en paralelo; devuelve (comps, t_max_local)."""
    with ctx.Pool(procs) as pool:
        res = pool.map(_compress_worker, [(s, level) for s in strips])
    return [c for c, _ in res], max(t for _, t in res)


def _total_wall(ancho, alto, ob, rangos, strips, procs, level, ctx):
    t0 = time.perf_counter()
    if procs == 1:
        comps = [zlib.compress(s, level) for s in strips]
    else:
        comps, _ = _par_compress(strips, procs, level, ctx)
    rec = Image.new("RGB", (ancho, alto))
    for (y1, h), c in zip(rangos, comps):
        data = zlib.decompress(c)
        rec.paste(Image.frombytes("RGB", (ancho, h), data), (0, y1))
    ok = rec.tobytes() == ob
    return time.perf_counter() - t0, ok


def emulate(procs_list, reps, image_path, level):
    ancho, alto, ob = _load(image_path)
    ctx = mp.get_context()
    rows = []
    for P in procs_list:
        rangos, strips = _strips(ob, ancho, alto, P)
        seq_t = [_seq_compress_time(strips, level) for _ in range(reps)]
        if P == 1:
            par_t = list(seq_t)
        else:
            par_t = [_par_compress(strips, P, level, ctx)[1] for _ in range(reps)]
        t_seq = statistics.median(seq_t)
        t_par = statistics.median(par_t)
        wall, ok = _total_wall(ancho, alto, ob, rangos, strips, P, level, ctx)
        rows.append({
            "procs": P,
            "t_seq": t_seq,
            "t_par": t_par,
            "speedup": (t_seq / t_par) if t_par > 0 else 0.0,
            "eff": (t_seq / t_par) / P if t_par > 0 else 0.0,
            "t_total": wall,
            "ok": ok,
        })
    meta = {"ancho": ancho, "alto": alto, "bytes": len(ob)}
    return rows, meta


# ---------------------------------------------------------------------------
# Modo real (MPI)
# ---------------------------------------------------------------------------

def mpi_status():
    if shutil.which("mpirun") is None:
        return False, "mpirun no encontrado en PATH"
    r = subprocess.run([sys.executable, "-c", "import mpi4py"],
                       capture_output=True, text=True)
    if r.returncode != 0:
        return False, "mpi4py no está instalado"
    return True, "ok"


def _parse_real(out):
    def num(pattern):
        m = re.search(pattern, out)
        return float(m.group(1)) if m else None

    t_par = num(r"Compresión \(máx local\):\s*([0-9.]+)\s*s")
    t_seq = num(r"Secuencial, mismas \d+ franjas:\s*([0-9.]+)\s*s")
    t_tot = num(r"Total \(wall clock\):\s*([0-9.]+)\s*s")
    m_ok = re.search(r"Reconstrucción correcta:\s*(True|False)", out)
    ok = (m_ok.group(1) == "True") if m_ok else False
    return t_seq, t_par, t_tot, ok


def run_real(procs_list, reps, project_dir, level, hostfile=None):
    rows = []
    for P in procs_list:
        seq, par, tot, oks = [], [], [], []
        for _ in range(reps):
            if hostfile:
                # Reutilizar el lanzador distribuido (Tailscale y rutas por nodo).
                cmd = ["bash", "run_cluster.sh", str(P), hostfile,
                       "--level", str(level)]
            else:
                cmd = ["mpirun", "--oversubscribe", "-np", str(P),
                       sys.executable, "main.py", "--compare", "--level", str(level)]
            r = subprocess.run(cmd, cwd=project_dir, capture_output=True, text=True)
            if r.returncode != 0:
                raise RuntimeError(
                    f"mpirun -np {P} falló:\n{r.stderr.strip()}"
                )
            t_seq, t_par, t_tot, ok = _parse_real(r.stdout)
            if t_seq is None or t_par is None:
                raise RuntimeError(
                    f"No pude parsear la salida de -np {P}:\n{r.stdout}"
                )
            seq.append(t_seq)
            par.append(t_par)
            if t_tot is not None:
                tot.append(t_tot)
            oks.append(ok)
        t_seq = statistics.median(seq)
        t_par = statistics.median(par)
        rows.append({
            "procs": P,
            "t_seq": t_seq,
            "t_par": t_par,
            "speedup": (t_seq / t_par) if t_par > 0 else 0.0,
            "eff": (t_seq / t_par) / P if t_par > 0 else 0.0,
            "t_total": statistics.median(tot) if tot else float("nan"),
            "ok": all(oks),
        })
    return rows, {}


# ---------------------------------------------------------------------------
# Salidas: CSV, Markdown y gráficos (Pillow, sin dependencias extra)
# ---------------------------------------------------------------------------

def write_csv(rows, path):
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["procesos", "t_compresion_secuencial_s",
                    "t_compresion_paralela_s", "speedup", "eficiencia",
                    "t_total_wall_s", "reconstruccion_ok"])
        for r in rows:
            w.writerow([r["procs"], f"{r['t_seq']:.6f}", f"{r['t_par']:.6f}",
                        f"{r['speedup']:.3f}", f"{r['eff']:.3f}",
                        f"{r['t_total']:.6f}", r["ok"]])


def write_markdown(rows, meta, mode, path, level):
    machine = "emulado con procesos locales (multiprocessing)"
    if mode == "real":
        machine = "MPI real (mpirun)"
    lines = []
    lines.append("# Resultados del experimento de speedup\n")
    lines.append(f"- Modo de medición: **{machine}**")
    if meta:
        lines.append(f"- Imagen: {meta['ancho']} x {meta['alto']} "
                     f"({meta['bytes']} bytes RGB)")
    lines.append(f"- Nivel zlib: {level}")
    lines.append("- Métrica: `speedup = t_compresión_secuencial / t_compresión_paralela`")
    lines.append("  (la compresión paralela es el máximo tiempo local entre procesos)\n")
    lines.append("| Procesos | T. comp. secuencial (s) | T. comp. paralela (s) "
                 "| Speedup | Eficiencia | T. total wall (s) | OK |")
    lines.append("|---:|---:|---:|---:|---:|---:|:---:|")
    for r in rows:
        lines.append(
            f"| {r['procs']} | {r['t_seq']:.4f} | {r['t_par']:.4f} | "
            f"{r['speedup']:.2f}x | {r['eff']:.2f} | {r['t_total']:.4f} | "
            f"{'sí' if r['ok'] else 'no'} |"
        )
    lines.append("")
    with open(path, "w") as f:
        f.write("\n".join(lines))


def _font(size):
    for name in [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "DejaVuSans.ttf",
    ]:
        try:
            return ImageFont.truetype(name, size)
        except Exception:
            continue
    return ImageFont.load_default()


def _chart(path, xs, ys, title, xlabel, ylabel, ideal=False,
           color=(30, 110, 200)):
    W, H = 1000, 650
    L, R, T, B = 100, 50, 70, 90
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    f_title, f_lab, f_tick = _font(24), _font(17), _font(14)

    plot_w, plot_h = W - L - R, H - T - B
    xmin, xmax = min(xs), max(xs)
    ymax = max(list(ys) + ([xmax] if ideal else [])) * 1.12
    ymax = ymax if ymax > 0 else 1.0

    def px(x):
        return L + (x - xmin) / (xmax - xmin) * plot_w if xmax > xmin else L + plot_w / 2

    def py(y):
        return T + plot_h - (y / ymax) * plot_h

    # grilla horizontal + marcas Y
    for i in range(6):
        yv = ymax * i / 5
        yy = py(yv)
        d.line([(L, yy), (L + plot_w, yy)], fill=(225, 225, 225))
        d.text((L - 10, yy), f"{yv:.1f}", font=f_tick, fill=(90, 90, 90), anchor="rm")
    # ejes
    d.line([(L, T), (L, T + plot_h), (L + plot_w, T + plot_h)], fill=(0, 0, 0), width=2)
    # marcas X
    for x in xs:
        xx = px(x)
        d.line([(xx, T + plot_h), (xx, T + plot_h + 6)], fill=(0, 0, 0), width=2)
        d.text((xx, T + plot_h + 12), str(x), font=f_tick, fill=(0, 0, 0), anchor="ma")

    # curva ideal (speedup = procesos)
    if ideal:
        d.line([(px(xmin), py(xmin)), (px(xmax), py(xmax))],
               fill=(210, 130, 0), width=2)
        d.text((px(xmax) - 5, py(xmax) + 5), "ideal", font=f_tick,
               fill=(210, 130, 0), anchor="ra")

    # serie medida
    pts = [(px(x), py(y)) for x, y in zip(xs, ys)]
    d.line(pts, fill=color, width=3)
    for (xx, yy), y in zip(pts, ys):
        d.ellipse([xx - 6, yy - 6, xx + 6, yy + 6], fill=color)
        d.text((xx + 8, yy - 8), f"{y:.2f}", font=f_tick, fill=color)

    # títulos
    d.text((W / 2, 22), title, font=f_title, fill=(0, 0, 0), anchor="ma")
    d.text((W / 2, H - 30), xlabel, font=f_lab, fill=(0, 0, 0), anchor="ma")
    d.text((12, T - 34), ylabel, font=f_lab, fill=(0, 0, 0))
    img.save(path)


# ---------------------------------------------------------------------------

def parse_procs(s):
    return [int(x) for x in s.split(",") if x.strip()]


def main():
    ap = argparse.ArgumentParser(description="Experimento de speedup (MPI o emulado).")
    ap.add_argument("--mode", choices=["auto", "real", "emulate"], default="auto")
    ap.add_argument("--procs", default="1,2,4,8", help="lista de procesos, ej: 1,2,4,8,16")
    ap.add_argument("--reps", type=int, default=3, help="repeticiones por medición (mediana)")
    ap.add_argument("--level", type=int, default=6, help="nivel zlib 0-9")
    ap.add_argument("--input", default="imagen.jpg", help="imagen de entrada")
    ap.add_argument("--outdir", default="experimento", help="carpeta de salida")
    ap.add_argument("--hostfile", default=None,
                    help="hostfile de MPI para correr en varias PCs (modo real)")
    args = ap.parse_args()

    procs = parse_procs(args.procs)
    project_dir = os.path.dirname(os.path.abspath(__file__))
    os.chdir(project_dir)

    mode = args.mode
    if mode == "auto":
        ok, why = mpi_status()
        if ok:
            mode = "real"
            print("[auto] MPI disponible -> modo real.")
        else:
            mode = "emulate"
            print(f"[auto] MPI no disponible ({why}) -> modo emulado.")
            print("       Para números reales, instalá OpenMPI + mpi4py y usá --mode real.")

    if mode == "real":
        ok, why = mpi_status()
        if not ok:
            print(f"ERROR: modo real no disponible: {why}", file=sys.stderr)
            sys.exit(1)
        print(f"Corriendo modo REAL con mpirun para procesos={procs}, reps={args.reps}")
        rows, meta = run_real(procs, args.reps, project_dir, args.level, args.hostfile)
    else:
        print(f"Corriendo modo EMULADO para procesos={procs}, reps={args.reps}")
        rows, meta = emulate(procs, args.reps, args.input, args.level)

    os.makedirs(args.outdir, exist_ok=True)
    csv_path = os.path.join(args.outdir, "resultados.csv")
    md_path = os.path.join(args.outdir, "resultados.md")
    sp_path = os.path.join(args.outdir, "speedup.png")
    ti_path = os.path.join(args.outdir, "tiempo.png")

    write_csv(rows, csv_path)
    write_markdown(rows, meta, mode, md_path, args.level)

    xs = [r["procs"] for r in rows]
    tag = "emulado" if mode == "emulate" else "MPI real"
    _chart(sp_path, xs, [r["speedup"] for r in rows],
           f"Speedup de la compresión ({tag})",
           "Procesos", "Speedup (x)", ideal=True)
    _chart(ti_path, xs, [r["t_par"] for r in rows],
           f"Tiempo de compresión paralela ({tag})",
           "Procesos", "Tiempo (s)", ideal=False, color=(0, 140, 90))

    # tabla en consola
    print()
    print(f"{'Procesos':>9} {'T_seq(s)':>10} {'T_par(s)':>10} {'Speedup':>9} {'Efic.':>7} {'Total(s)':>10}")
    for r in rows:
        print(f"{r['procs']:>9} {r['t_seq']:>10.4f} {r['t_par']:>10.4f} "
              f"{r['speedup']:>8.2f}x {r['eff']:>7.2f} {r['t_total']:>10.4f}")
    print()
    print(f"Archivos generados en '{args.outdir}/':")
    for p in [csv_path, md_path, sp_path, ti_path]:
        print(f"  - {p}")


if __name__ == "__main__":
    main()
