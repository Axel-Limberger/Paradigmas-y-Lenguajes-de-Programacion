# Compresión paralela de imágenes con MPI

**Trabajo Práctico Integrador — Paradigmas y Lenguajes de Programación**

- **Integrantes:** _[Nombre y apellido — Legajo]_
- **Cátedra:** Paradigmas y Lenguajes de Programación
- **Año:** 2026

---

## Índice

1. Resumen
2. Objetivos
3. Marco teórico
4. Desarrollo del caso práctico
5. Resultados experimentales (1 PC)
6. Extensión a un cluster de 2–3 PCs _(a completar)_
7. Conclusiones
8. Limitaciones y trabajo futuro
9. Referencias
- Anexo A — Código fuente (`main.py`)
- Anexo B — Herramienta de experimentación (`experiment.py`)
- Anexo C — Resultados en bruto

---

## 1. Resumen

En el presente trabajo se aborda la **programación paralela con memoria distribuida** mediante la interfaz de paso de mensajes **MPI** (Message Passing Interface). Como caso práctico se desarrolló un programa que **comprime una imagen en paralelo**: el proceso maestro divide la imagen en franjas horizontales, las distribuye entre los procesos con `MPI_Scatter`, cada proceso comprime su franja con `zlib`, y el maestro recolecta los resultados con `MPI_Gather`, reconstruye la imagen y verifica que sea idéntica byte a byte a la original.

Se midió el rendimiento para 1, 2, 4, 8 y 16 procesos en una computadora con 8 núcleos físicos (16 hilos lógicos). El *speedup* de la fase de compresión creció casi linealmente hasta 4 procesos (3,44×, 86 % de eficiencia) y se saturó alrededor de **5,8×** a partir de 8 procesos, lo que evidencia el límite impuesto por el **ancho de banda de memoria** y por la fracción serial del algoritmo. El mismo código está preparado para ejecutarse sin cambios en un **cluster de varias PCs**, lo que se propone como extensión del trabajo.

**Palabras clave:** MPI, memoria distribuida, programación paralela, mpi4py, compresión de imágenes, speedup, Ley de Amdahl.

---

## 2. Objetivos

**Objetivo general**

Implementar y analizar un caso práctico de programación paralela con memoria distribuida utilizando MPI, aplicándolo a un problema real y midiendo su rendimiento.

**Objetivos específicos**

- Comprender los conceptos de programación paralela, modelos de memoria (compartida vs. distribuida) y el modelo de programación SPMD de MPI.
- Implementar un algoritmo paralelo de compresión de imágenes usando operaciones colectivas (`Broadcast`, `Scatter`, `Gather`).
- Verificar la correctitud del resultado (reconstrucción exacta de la imagen).
- Medir y analizar el *speedup* y la eficiencia en función del número de procesos.
- Interpretar los límites del paralelismo a la luz de la Ley de Amdahl y del ancho de banda de memoria.
- Dejar preparada la ejecución del mismo experimento en un cluster de 2–3 computadoras.

---

## 3. Marco teórico

### 3.1. Programación paralela y modelos de memoria

La **programación paralela** consiste en resolver una tarea dividiéndola en partes que se ejecutan simultáneamente sobre varios procesadores. Según cómo acceden a la memoria, se distinguen dos modelos fundamentales [1]:

- **Memoria compartida:** todos los procesadores acceden a un espacio de direcciones global. Es el modelo de OpenMP; requiere sincronización para preservar la integridad de los datos compartidos.
- **Memoria distribuida:** cada procesador tiene su propia memoria local y no existe un espacio global. Los procesadores se comunican mediante una red de interconexión intercambiando **mensajes**. Es el modelo de MPI.

El trabajo se centra en el modelo de **memoria distribuida**, donde el programador es responsable de decidir *qué* datos se envían, *cuándo* y *entre qué* procesos.

### 3.2. La interfaz de paso de mensajes (MPI)

**MPI** (Message Passing Interface) es un estándar de biblioteca para el paso de mensajes en sistemas de memoria distribuida, con implementaciones para C, Fortran y, mediante *bindings*, otros lenguajes [1][2]. Sus objetivos de diseño son la **portabilidad** y la facilidad de uso; en la práctica basta con un subconjunto reducido de sus más de 120 rutinas.

El modelo de programación básico de MPI es **SPMD** (*Single Program, Multiple Data*): se lanza un número fijo de procesos que ejecutan el mismo programa, y cada uno se identifica por un número entero llamado **rank** (de `0` a `size-1`), donde `size` es la cantidad total de procesos.

Un concepto central es el **comunicador**: una variable que agrupa un conjunto de procesos junto con un **contexto** de comunicación. El comunicador por defecto es `MPI_COMM_WORLD`, que incluye a todos los procesos en ejecución [1]. Un mensaje enviado en un contexto sólo es visible en ese contexto, lo que permite aislar comunicaciones entre distintos módulos.

### 3.3. Funciones básicas

Las funciones fundamentales de MPI utilizadas en este trabajo son [1]:

| Función | Descripción |
|---|---|
| `MPI_Init` / `MPI_Finalize` | Inicializan y finalizan el entorno de ejecución MPI. |
| `MPI_Comm_size` / `MPI_Comm_rank` | Obtienen el número de procesos y el identificador (rank) del proceso actual. |
| `MPI_Send` / `MPI_Recv` | Envío y recepción básicos de mensajes (punto a punto). |
| `MPI_Bcast` | Difunde un dato desde un proceso raíz al resto. |
| `MPI_Scatter` | Reparte partes distintas de los datos del proceso raíz entre todos los procesos. |
| `MPI_Gather` | Recolecta en el proceso raíz los datos de todos los procesos. |
| `MPI_Reduce` | Aplica una operación de reducción (suma, máximo, etc.) sobre datos distribuidos. |
| `MPI_Wtime` | Devuelve un tiempo de reloj de pared, útil para medir rendimiento. |

Las operaciones **colectivas** (`Bcast`, `Scatter`, `Gather`, `Reduce`) involucran a todos los procesos del comunicador y deben ser invocadas por todos ellos con parámetros coherentes [1].

### 3.4. mpi4py

**mpi4py** es el *binding* de MPI para Python [6]. Permite escribir programas MPI en Python de forma sencilla. En particular, mpi4py ofrece dos familias de operaciones colectivas:

- **Basadas en objetos** (minúscula, p. ej. `comm.scatter`, `comm.gather`): serializan objetos Python arbitrarios mediante *pickle*. Son cómodas y portables, a costa de cierta sobrecarga de serialización.
- **Basadas en buffers** (mayúscula, p. ej. `comm.Scatter`, `comm.Gather`): operan sobre arreglos contiguos de tipos MPI, evitando la serialización.

En este trabajo se usan las colectivas basadas en objetos por simplicidad y portabilidad, y `MPI.Wtime()` para medir tiempos.

### 3.5. Compresión con zlib

**zlib** es una biblioteca de compresión sin pérdida basada en el algoritmo **DEFLATE** [8]. Su función `compress` recibe un bloque de bytes y devuelve una versión comprimida; `decompress` invierte la operación de forma exacta. En este trabajo cada proceso comprime su franja de imagen con zlib, y el maestro descomprime y recompone la imagen.

### 3.6. Métricas de rendimiento paralelo

Para evaluar el paralelismo se usan dos métricas clásicas:

- **Speedup** (aceleración): **S(p) = T₁ / Tₚ**, donde T₁ es el tiempo secuencial y Tₚ el tiempo con p procesadores.
- **Eficiencia:** **E(p) = S(p) / p**, que indica qué fracción del potencial paralelo se aprovecha.

La **Ley de Amdahl** [7] establece que, si una fracción *f* del trabajo es inherentemente serial, el speedup máximo está acotado por:

> **S(p) = 1 / ( f + (1 − f) / p )**  →  cuando p → ∞,  **S(p) → 1 / f**

Es decir, la parte serial limita la ganancia, por más procesadores que se agreguen. A esto se suma, en la práctica, el **costo de comunicación** entre procesos, que crece con el número de procesos y con el tamaño de los datos transferidos.

---

## 4. Desarrollo del caso práctico

### 4.1. Descripción del problema

Se desea **comprimir una imagen** de forma paralela. Dado que la compresión de una imagen es una tarea que puede dividirse en bloques independientes, es un buen candidato para paralelizarse con memoria distribuida: cada proceso comprime una porción de la imagen y luego las porciones comprimidas se reúnen para reconstruir el resultado.

La imagen de prueba es una fotografía de **3840 × 2160 píxeles** (4K) en formato JPEG, que convertida a RGB ocupa **24.883.200 bytes**.

### 4.2. Arquitectura maestro–esclavo

Se utiliza el patrón **maestro–esclavo** (*master–worker*):

- El **proceso 0 (maestro)** es el único que accede a archivos: lee la imagen de entrada, la divide en franjas y, al final, reconstruye y guarda la imagen de salida.
- Los **procesos esclavos** reciben una franja, la comprimen y devuelven el resultado.

Esta decisión es clave para la portabilidad: como sólo el proceso 0 toca el disco, **el mismo programa funciona en una sola PC o en varias PCs** sin cambios, porque los datos de las franjas viajan por las operaciones colectivas de MPI y no por un sistema de archivos compartido.

### 4.3. Algoritmo

1. **Lectura y división (maestro):** se abre la imagen, se obtiene su ancho y alto, y se calculan `size` franjas horizontales. La franja `i` va de la fila `y1 = i*alto//size` a `y2 = (i+1)*alto//size`. Esta fórmula cubre todas las filas exactamente, aunque `size` no divida a `alto`.
2. **Distribución (`Scatter`):** el maestro reparte una franja a cada proceso con `comm.scatter`.
3. **Compresión (paralela):** cada proceso comprime su franja con `zlib.compress`.
4. **Recolección (`Gather`):** el maestro reúne las franjas comprimidas con `comm.gather`.
5. **Reconstrucción y verificación (maestro):** descomprime cada franja, las pega en una imagen nueva, la guarda y compara los bytes con la imagen original para verificar la integridad.

Además, se miden tiempos por fase (`MPI.Wtime`) y se calcula el porcentaje de reducción de tamaño.

### 4.4. Estructura del código

El programa `main.py` se organiza en funciones:

- `split_ranges(alto, size)`: calcula las franjas horizontales (función pura, sin MPI).
- `sequential_baseline(...)`: comprime secuencialmente las mismas franjas, para comparar.
- `run_parallel(comm, rank, size, args)`: implementa el algoritmo paralelo con las colectivas.
- `run_baseline(args)`: modo secuencial puro (1 proceso).
- `main()`: parsea argumentos, inicializa MPI y despacha al modo elegido, garantizando `MPI.Finalize()`.

Parámetros de línea de comandos: `--input`, `--output`, `--level` (nivel zlib 0–9), `--baseline` y `--compare` (calcula baseline secuencial y speedup en la misma corrida).

### 4.5. Verificación de integridad y métricas

El programa comprueba que la imagen reconstruida sea **byte a byte idéntica** a la original (`imagen.tobytes() == reconstruida.tobytes()`). Además reporta, por proceso: host, cantidad de filas, bytes originales, bytes comprimidos y tiempo local de compresión. El maestro calcula el porcentaje de reducción de tamaño y los tiempos de cada fase.

### 4.6. Entorno experimental

- **Hardware:** 1 computadora con procesador de **8 núcleos físicos / 16 hilos lógicos** (SMT, 1 socket), Linux Mint 22.3.
- **Software:** Python 3.12.3, OpenMPI 4.1.6, mpi4py 3.1.5, Pillow 10.2.0, zlib (biblioteca estándar).

### 4.7. Ejecución

```bash
# Modo paralelo en esta PC (N procesos locales)
mpirun -np 4 python3 main.py --compare

# Baseline secuencial (1 proceso)
python3 main.py --baseline
```

### 4.8. Herramienta de experimentación

Para automatizar la batería de mediciones se desarrolló `experiment.py`, que corre el programa para distintos números de procesos, toma la mediana de varias repeticiones y genera la tabla de resultados (`resultados.csv`, `resultados.md`) y los gráficos (`speedup.png`, `tiempo.png`). Soporta un modo `real` (con `mpirun`) y un modo `emulate` (sin MPI, usando procesos locales), y acepta un `--hostfile` para ejecutar en un cluster.

---

## 5. Resultados experimentales (1 PC)

### 5.1. Metodología

Se ejecutó el programa con `mpirun -np p` para `p ∈ {1, 2, 4, 8, 16}`, con **3 repeticiones** por valor y tomando la **mediana**. La métrica de speedup es:

> **S(p) = T(compresión secuencial) / T(compresión paralela)**

donde T(compresión paralela) es el **máximo tiempo local de compresión** entre los procesos (es decir, el tiempo que tarda el proceso más lento en comprimir su franja). Se aísla así la fase paralelizable del resto (lectura, comunicación y guardado), que es serial en el maestro.

### 5.2. Resultados

| Procesos | T. comp. secuencial (s) | T. comp. paralela (s) | Speedup | Eficiencia | Reconstrucción |
|---:|---:|---:|---:|---:|:---:|
| 1 | 1,1246 | 1,2744 | **0,88×** | 0,88 | correcta |
| 2 | 1,1006 | 0,6073 | **1,81×** | 0,91 | correcta |
| 4 | 1,2452 | 0,3623 | **3,44×** | 0,86 | correcta |
| 8 | 1,1576 | 0,2097 | **5,52×** | 0,69 | correcta |
| 16 | 1,1141 | 0,1909 | **5,84×** | 0,36 | correcta |

**Figura 1.** Speedup de la compresión vs. cantidad de procesos, comparado con la curva ideal lineal.

![Speedup vs procesos](experimento/speedup.png)

**Figura 2.** Tiempo de compresión paralela vs. cantidad de procesos.

![Tiempo vs procesos](experimento/tiempo.png)

Adicionalmente, la compresión redujo el tamaño de **24.883.200 bytes** a **≈17.481.012 bytes**, es decir un **29,75 %**. El sobrecosto de comprimir por franjas en lugar de la imagen entera es mínimo (del orden de cientos a pocos miles de bytes, menos del 0,01 %), porque zlib reinicia su ventana en cada franja.

### 5.3. Análisis

- **Hasta 4 procesos** el speedup crece casi linealmente (3,44× con 86 % de eficiencia), lo que muestra que la compresión de franjas independientes se paraleliza muy bien.
- **A 8 procesos** (los núcleos físicos) el speedup llega a 5,52× (69 %). La eficiencia cae porque, al comprimir simultáneamente varias franjas grandes, los procesos **compiten por el ancho de banda de memoria**: zlib es una operación intensiva en memoria y no escala linealmente cuando todos los núcleos saturan la RAM.
- **A 16 procesos** (hilos lógicos por SMT) casi no hay mejora (5,84×, 36 %): los hilos lógicos comparten los recursos del núcleo físico y el cuello de botella sigue siendo la memoria. Es un resultado coherente y esperable.
- **Con 1 proceso** el speedup es 0,88×: el "paralelo" con un solo proceso no aporta ganancia y aparece el overhead propio del entorno.
- **La reconstrucción fue exacta en todos los casos**, lo que valida la correctitud del algoritmo.
- **El tiempo total de pared** (columna no incluida en la tabla principal) ronda los 4–5 s y casi no baja al aumentar procesos, porque está dominado por el **guardado del PNG de 4K**, que es serial en el maestro. Esto ilustra la **Ley de Amdahl**: por más que se paralelice la compresión, las partes seriales (I/O y guardado) limitan la ganancia total.

En síntesis, el experimento muestra dos cosas: (a) el algoritmo paraleliza bien la fase de cómputo hasta el límite de núcleos físicos, y (b) el rendimiento global está acotado por componentes seriales y por el ancho de banda de memoria, tal como predice la teoría.

---

## 6. Extensión a un cluster de 2–3 PCs _(a completar)_

> **Estado:** sección pendiente. Se completará cuando se reproduzca el experimento en un cluster de 2–3 computadoras. A continuación se deja la estructura, el procedimiento y la tabla a completar.

### 6.1. Objetivo

Verificar el comportamiento del **mismo programa** en un entorno de **memoria distribuida real** (varias PCs conectadas por red) y compararlo con el caso de una sola PC (memoria compartida).

### 6.2. Procedimiento

1. Instalar en **todas** las PCs: OpenMPI/MPICH, `mpi4py` y Pillow, con versiones compatibles.
2. Configurar nombres/IPs en `/etc/hosts` y **SSH sin contraseña** desde la PC lanzadora hacia las demás.
3. Copiar `main.py` (y `experiment.py`) en la **misma ruta** de todos los nodos.
4. Editar el `hostfile` con los nodos y sus `slots`.
5. Ejecutar:

   ```bash
   python3 experiment.py --mode real --procs 2,4,6 --reps 3 --hostfile hostfile
   ```

   (o directamente `mpirun --hostfile hostfile -np N python3 main.py --compare`).

6. Verificar en la salida que los `rank` corran en **hosts distintos** (ejecución efectivamente distribuida).

### 6.3. Tabla de resultados (completar)

| Nodos | Procesos totales | T. comp. secuencial (s) | T. comp. paralela (s) | Speedup | Eficiencia |
|:---:|---:|---:|---:|---:|---:|
| 2 PCs | 2 |  |  |  |  |
| 2 PCs | 4 |  |  |  |  |
| 3 PCs | 3 |  |  |  |  |
| 3 PCs | 6 |  |  |  |  |

### 6.4. Guía de análisis (completar)

- Comparar el speedup del cluster con el de 1 PC: ¿es mayor o menor? ¿Por qué?
- Analizar el **costo de comunicación** de `Scatter`/`Gather` sobre la red (los datos crudos de cada franja viajan por la LAN).
- Discutir el efecto del **tamaño de las franjas**: franjas más grandes → más datos por red; franjas más chicas → más mensajes y overhead.
- Relacionar con la **Ley de Amdahl** y con el ancho de banda de la red (vs. el de la memoria en 1 PC).
- Incluir capturas de la salida mostrando los hosts por `rank`.

---

## 7. Conclusiones

- Se implementó con éxito un caso práctico de **programación paralela con memoria distribuida** usando MPI, aplicado a la compresión de imágenes.
- El algoritmo basado en **maestro–esclavo** con operaciones colectivas (`Scatter`/`Gather`) es correcto (reconstrucción byte a byte) y paraleliza eficazmente la fase de compresión.
- En una PC con 8 núcleos físicos, el speedup de la compresión llegó a **3,44×** con 4 procesos (86 % de eficiencia) y se saturó en **≈5,8×**, evidenciando límites por **ancho de banda de memoria** y por la fracción serial del procesamiento.
- El **mismo código** está preparado para ejecutarse sin cambios en un cluster de varias PCs, lo que permite estudiar en la práctica la diferencia entre memoria compartida y memoria distribuida.

---

## 8. Limitaciones y trabajo futuro

- El experimento principal se realizó en **una sola PC** (memoria compartida). La comparación con un cluster real (memoria distribuida) queda como extensión (sección 6).
- El **guardado de la imagen** en formato PNG es serial en el maestro y domina el tiempo total; una mejora sería guardar las franjas en paralelo o medir solo el pipeline de compresión.
- Se usaron colectivas basadas en objetos (con *pickle*); para imágenes muy grandes convendría migrar a `Scatterv`/`Gatherv` con NumPy para reducir copias y memoria.
- Se podría incorporar **balanceo de carga** (franjas de tamaño variable según la carga de cada nodo) y **compresión 2D** (dividir también por columnas) para más procesos.
- Se podría medir el **escalado débil** (aumentar el tamaño del problema con los procesos) además del escalado fuerte aquí analizado.

---

## 9. Referencias

[1] J. M. Mantas Ruiz. *Introducción a la Interfaz de paso de mensajes (MPI)*. Depto. de Lenguajes y Sistemas Informáticos, Universidad de Granada (material de cátedra, `PDP_MPI`).

[2] MPI Forum. *MPI: A Message-Passing Interface Standard*. https://www.mpi-forum.org/

[3] M. Snir, S. Otto, S. Huss-Lederman, D. Walker, J. Dongarra. *MPI: The Complete Reference*. MIT Press.

[4] P. S. Pacheco. *Parallel Programming with MPI*. Morgan Kaufmann.

[5] W. Gropp, E. Lusk, A. Skjellum. *Using MPI: Portable Parallel Programming with the Message Passing Interface*. MIT Press.

[6] L. Dalcin. *mpi4py: MPI for Python* (documentación). https://mpi4py.readthedocs.io/

[7] G. M. Amdahl. *Validity of the single processor approach to achieving large scale computing capabilities*. AFIPS Conference Proceedings, 1967.

[8] J.-l. Gailly, M. Adler. *zlib Compression Library* (documentación). https://zlib.net/

[9] *Pillow (PIL Fork) Documentation*. https://pillow.readthedocs.io/

---

## Anexo A — Código fuente (`main.py`)

```python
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
"""

import argparse
import sys
import time
import zlib

from PIL import Image


def split_ranges(alto, size):
    """Devuelve [(y1, altura_franja), ...] que cubre [0, alto) sin huecos."""
    if size <= 0:
        raise ValueError("size debe ser > 0")
    rangos = []
    for i in range(size):
        y1 = i * alto // size
        y2 = (i + 1) * alto // size
        rangos.append((y1, y2 - y1))
    return rangos


def sequential_baseline(original_bytes, ancho, alto, size, level):
    """Comprime secuencialmente (1 proceso) para comparar contra el paralelo."""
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
        del imagen
        t_read = MPI.Wtime() - t_start
    else:
        fragmentos = None

    # 3) Distribuir las franjas.
    t0 = MPI.Wtime()
    posicion, altura, datos = comm.scatter(fragmentos, root=0)
    t_scatter = MPI.Wtime() - t0
    if rank == 0:
        fragmentos = None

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
```

---

## Anexo B — Herramienta de experimentación (`experiment.py`)

`experiment.py` automatiza la medición y la generación de resultados. Sus características principales:

- Corre el programa para una lista de cantidades de procesos (`--procs 1,2,4,8,16`).
- Repite cada medición (`--reps`) y toma la mediana para reducir ruido.
- Modos: `real` (usa `mpirun`), `emulate` (sin MPI, con procesos locales) y `auto`.
- Acepta `--hostfile` para ejecutar en un cluster de varias PCs.
- Genera `experimento/resultados.csv`, `experimento/resultados.md`, `experimento/speedup.png` y `experimento/tiempo.png`.

Uso:

```bash
# 1 PC
python3 experiment.py --mode real --procs 1,2,4,8,16 --reps 3

# Cluster (2-3 PCs)
python3 experiment.py --mode real --procs 2,4,6 --reps 3 --hostfile hostfile
```

---

## Anexo C — Resultados en bruto

| Procesos | t_comp_secuencial (s) | t_comp_paralela (s) | speedup | eficiencia | t_total_wall (s) | reconstrucción |
|---:|---:|---:|---:|---:|---:|:---:|
| 1 | 1,124596 | 1,274394 | 0,882 | 0,882 | 5,562046 | OK |
| 2 | 1,100630 | 0,607282 | 1,812 | 0,906 | 4,733215 | OK |
| 4 | 1,245235 | 0,362270 | 3,437 | 0,859 | 5,010456 | OK |
| 8 | 1,157623 | 0,209718 | 5,520 | 0,690 | 4,169513 | OK |
| 16 | 1,114079 | 0,190882 | 5,836 | 0,365 | 4,077364 | OK |

_Mediciones reales con OpenMPI 4.1.6 + mpi4py 3.1.5, imagen 3840×2160 RGB, nivel zlib 6, 3 repeticiones (mediana)._
