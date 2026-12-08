#!/usr/bin/env python3
"""
Compresión paralela de imágenes con MPI (mpi4py).

El proceso 0 (maestro) lee la imagen, la divide en franjas horizontales y las
distribuye con MPI_Scatter. Cada proceso comprime su franja con zlib en
paralelo y el resultado se recolecta en el proceso 0 con MPI_Gather, que
reconstruye la imagen, verifica la integridad y la guarda.

El mismo código corre sin cambios en una sola PC (varios procesos locales) o
en varias PCs (cluster), porque solo el proceso 0 toca archivos y todos los
datos viajan por operaciones colectivas de MPI.

Ejemplos:
    # Paralelo en esta PC con 4 procesos
    mpirun -np 4 python3 main.py --input imagen.jpg --output salida.png

    # Paralelo en un cluster (varias PCs)
    mpirun --hostfile hostfile -np 8 python3 main.py

    # Baseline secuencial (referencia para el speedup)
    python3 main.py --baseline

    # Paralelo + baseline secuencial y speedup en una sola corrida
    mpirun -np 4 python3 main.py --compare
"""

import argparse
import sys
import time
import zlib

from PIL import Image


# ---------------------------------------------------------------------------
# Funciones puras (no dependen de MPI, se pueden probar por separado)
# ---------------------------------------------------------------------------

def split_ranges(alto, size):
    """Devuelve [(y1, altura_franja), ...] que cubre [0, alto) sin huecos.

    La franja i va de y1 = i*alto//size a (i+1)*alto//size. Con esto la
    cobertura es exacta aunque `size` no divida a `alto`.
    """
    if size <= 0:
        raise ValueError("size debe ser > 0")
    rangos = []
    for i in range(size):
        y1 = i * alto // size
        y2 = (i + 1) * alto // size
        rangos.append((y1, y2 - y1))
    return rangos


def sequential_baseline(original_bytes, ancho, alto, size, level):
    """Comprime secuencialmente (1 proceso) para comparar contra el paralelo.

    Devuelve (t_franjas, t_entera, bytes_franjas, bytes_entera):
    - t_franjas: tiempo de comprimir las mismas `size` franjas, una tras otra.
    - t_entera:  tiempo de comprimir la imagen entera de una sola vez.

    Usar la misma descomposición en franjas permite un speedup justo: el
    paralelo comprime esas `size` franjas repartidas entre procesos.
    """
    rowbytes = ancho * 3
    rangos = split_ranges(alto, size)

    t0 = time.perf_counter()
    comps = []
    for (y1, h) in rangos:
        comps.append(zlib.compress(original_bytes[y1 * rowbytes:(y1 + h) * rowbytes], level))
    t_franjas = time.perf_counter() - t0

    t0 = time.perf_counter()
    entera = zlib.compress(original_bytes, level)
    t_entera = time.perf_counter() - t0

    return t_franjas, t_entera, sum(len(c) for c in comps), len(entera)


# ---------------------------------------------------------------------------
# Baseline secuencial puro (sin paralelismo)
# ---------------------------------------------------------------------------

def run_baseline(args):
    from mpi4py import MPI

    t0 = MPI.Wtime()
    imagen = Image.open(args.input).convert("RGB")
    ancho, alto = imagen.size
    original = imagen.tobytes()
    total = len(original)
    t_read = MPI.Wtime() - t0

    t0 = MPI.Wtime()
    comp = zlib.compress(original, args.level)
    t_comp = MPI.Wtime() - t0

    iguales = zlib.decompress(comp) == original
    reduccion = (1 - len(comp) / total) * 100

    print("=" * 64)
    print("BASELINE SECUENCIAL (1 proceso, sin paralelismo)")
    print("=" * 64)
    print(f"Imagen:                  {ancho} x {alto}  ({total} bytes RGB)")
    print(f"Nivel zlib:              {args.level}")
    print(f"Bytes comprimidos:       {len(comp)}")
    print(f"Reducción de tamaño:     {reduccion:.2f}%")
    print(f"Reconstrucción correcta: {iguales}")
    print(f"Tiempo lectura:          {t_read:.6f} s")
    print(f"Tiempo compresión:       {t_comp:.6f} s")
    print(f"Tiempo total:            {t_read + t_comp:.6f} s")


# ---------------------------------------------------------------------------
# Modo paralelo (MPI)
# ---------------------------------------------------------------------------

def run_parallel(comm, rank, size, args):
    from mpi4py import MPI

    # 1) El maestro lee la imagen; los errores se difunden a todos.
    error = None
    if rank == 0:
        try:
            imagen = Image.open(args.input).convert("RGB")
            ancho, alto = imagen.size
            if size > alto:
                raise ValueError(
                    f"Demasiados procesos ({size}) para una imagen de {alto} filas; "
                    f"usá -np <= {alto}"
                )
        except Exception as e:
            error = f"{type(e).__name__}: {e}"

    error = comm.bcast(error, root=0)
    if error:
        if rank == 0:
            print(f"ERROR: {error}", file=sys.stderr)
        return 1

    # 2) El maestro divide la imagen en franjas.
    t_start = MPI.Wtime() if rank == 0 else 0.0
    if rank == 0:
        rangos = split_ranges(alto, size)
        fragmentos = []
        for (y1, h) in rangos:
            raw = imagen.crop((0, y1, ancho, y1 + h)).tobytes()
            fragmentos.append((y1, h, raw))
        original_bytes = imagen.tobytes()
        total_original = len(original_bytes)
        del imagen  # liberamos la imagen PIL; ya tenemos los bytes crudos
        t_read = MPI.Wtime() - t_start
    else:
        fragmentos = None

    # 3) Distribuir las franjas.
    t0 = MPI.Wtime()
    posicion, altura, datos = comm.scatter(fragmentos, root=0)
    t_scatter = MPI.Wtime() - t0
    if rank == 0:
        fragmentos = None  # liberamos la lista de franjas crudas

    # 4) Comprimir la franja propia (trabajo paralelo real).
    t0 = MPI.Wtime()
    comprimido = zlib.compress(datos, args.level)
    t_local = MPI.Wtime() - t0

    host = MPI.Get_processor_name()

    # 5) Recolectar resultados (incluye métricas por proceso).
    t0 = MPI.Wtime()
    resultados = comm.gather(
        (posicion, altura, comprimido, rank, host, len(datos), t_local),
        root=0,
    )
    t_gather = MPI.Wtime() - t0

    if rank != 0:
        return 0

    # 6) Reconstruir, verificar y guardar.
    t0 = MPI.Wtime()
    reconstruida = Image.new("RGB", (ancho, alto))
    total_comprimido = 0
    for pos, h, comp, r, hst, norig, tloc in resultados:
        total_comprimido += len(comp)
        data = zlib.decompress(comp)
        reconstruida.paste(Image.frombytes("RGB", (ancho, h), data), (0, pos))
    reconstruida.save(args.output)
    iguales = original_bytes == reconstruida.tobytes()
    t_rec = MPI.Wtime() - t0

    t_total = MPI.Wtime() - t_start
    t_compress_max = max(r[6] for r in resultados)
    reduccion = (1 - total_comprimido / total_original) * 100

    # 7) Reporte.
    print("=" * 64)
    print("COMPRESIÓN PARALELA DE IMAGEN CON MPI")
    print("=" * 64)
    print(f"Procesos:   {size}")
    print(f"Imagen:     {ancho} x {alto}  ({total_original} bytes RGB)")
    print(f"Nivel zlib: {args.level}")
    print()
    print("--- Distribución por proceso ---")
    for pos, h, comp, r, hst, norig, tloc in sorted(resultados, key=lambda x: x[3]):
        print(
            f"  [rank {r:>2}] host={hst:<22} filas={h:>5}  "
            f"orig={norig:>9} B  comp={len(comp):>9} B  t={tloc * 1000:>7.2f} ms"
        )
    print()
    print("--- Resultados ---")
    print(f"Bytes originales:        {total_original}")
    print(f"Bytes comprimidos:       {total_comprimido}")
    print(f"Reducción de tamaño:     {reduccion:.2f}%")
    print(f"Reconstrucción correcta: {iguales}")
    print()
    print("--- Tiempos (medidos en rank 0) ---")
    print(f"Lectura + split:          {t_read:.6f} s")
    print(f"Scatter (distribución):   {t_scatter:.6f} s")
    print(f"Compresión (máx local):   {t_compress_max:.6f} s")
    print(f"Gather (recolección):     {t_gather:.6f} s")
    print(f"Reconstrucción + guardar: {t_rec:.6f} s")
    print(f"Total (wall clock):       {t_total:.6f} s")

    if args.compare:
        t_fr, t_en, b_fr, b_en = sequential_baseline(
            original_bytes, ancho, alto, size, args.level
        )
        speedup = t_fr / t_compress_max if t_compress_max > 0 else float("inf")
        print()
        print("--- Comparación con baseline secuencial (--compare) ---")
        print(f"Secuencial, mismas {size} franjas: {t_fr:.6f} s  ({b_fr} bytes)")
        print(f"Secuencial, imagen entera:        {t_en:.6f} s  ({b_en} bytes)")
        print(f"Speedup de la compresión:         {speedup:.2f}x")
        print(
            f"Sobrecosto por comprimir en franjas: "
            f"{b_fr - b_en:+d} bytes ({(b_fr / b_en - 1) * 100:+.2f}%)"
        )

    print(f"\nArchivo generado: {args.output}")
    return 0


# ---------------------------------------------------------------------------

def parse_args():
    p = argparse.ArgumentParser(
        description="Compresión paralela de imágenes con MPI (mpi4py)."
    )
    p.add_argument("--input", default="imagen.jpg",
                   help="imagen de entrada (la lee rank 0)")
    p.add_argument("--output", default="imagen_reconstruida.png",
                   help="imagen de salida (la escribe rank 0)")
    p.add_argument("--level", type=int, default=6,
                   help="nivel de compresión zlib 0-9 (default 6)")
    p.add_argument("--baseline", action="store_true",
                   help="solo baseline secuencial (usar con -np 1)")
    p.add_argument("--compare", action="store_true",
                   help="en modo paralelo, calcula baseline secuencial y speedup")
    return p.parse_args()


def main():
    args = parse_args()
    from mpi4py import MPI

    comm = MPI.COMM_WORLD
    rank = comm.Get_rank()
    size = comm.Get_size()

    code = 0
    try:
        if args.baseline:
            if rank == 0:
                run_baseline(args)
        else:
            code = run_parallel(comm, rank, size, args)
    except Exception as e:
        if rank == 0:
            print(f"ERROR: {type(e).__name__}: {e}", file=sys.stderr)
        code = 1
    finally:
        if not MPI.Is_finalized():
            MPI.Finalize()

    sys.exit(code)


if __name__ == "__main__":
    main()
