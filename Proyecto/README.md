# Compresión paralela de imágenes con MPI

**Paradigmas y Lenguajes de Programación — Trabajo Integrador — Grupo 01**

## 1. Descripción

El proyecto implementa un algoritmo de compresión de imágenes mediante programación paralela con MPI (Message Passing Interface). Permite ejecutar varios procesos en una misma computadora o distribuirlos entre diferentes computadoras conectadas por una red local o por Internet mediante Tailscale.

El proceso principal (`rank 0`) lee la imagen y la convierte a RGB, la divide en franjas horizontales y distribuye los datos mediante `comm.scatter()`. Cada proceso comprime su franja de manera independiente con `zlib`. Posteriormente, `comm.gather()` reúne los resultados en el proceso principal, que reconstruye la imagen, verifica su integridad y genera un archivo PNG.

La compresión es sin pérdida respecto de los píxeles RGB de la imagen decodificada; no implica recuperar los bytes originales de un archivo JPEG ni que el PNG resultante sea más pequeño que el JPEG.

## 2. Tecnologías utilizadas

- Python 3.
- Open MPI (implementación de MPI; los comandos distribuidos de esta guía utilizan Open MPI 5).
- mpi4py: interfaz de MPI para Python.
- Pillow: lectura, manipulación, reconstrucción de imágenes y gráficos del experimento.
- zlib: compresión sin pérdida (biblioteca estándar de Python).
- OpenSSH: inicio de procesos en equipos remotos.
- Tailscale: conexión privada entre equipos a través de Internet.
- Ubuntu, nativo o mediante WSL 2 en Windows.

## 3. Archivos del proyecto

```text
Proyecto Final/
├── main.py              # Algoritmo paralelo y comparación secuencial
├── experiment.py        # Experimentos, medianas, tablas y gráficos
├── run_cluster.sh       # Script auxiliar para ejecutar el clúster
├── hostfile             # Equipos y slots (crear o adaptar según el clúster)
├── imagen.jpg           # Imagen de entrada utilizada en las pruebas
└── README.md            # Guía de instalación y ejecución
```

El programa genera `imagen_reconstruida.png` por defecto. El script de experimentos genera un directorio de resultados.

## 4. Preparación inicial (cada integrante, una sola vez)

### 4.1. Instalar Ubuntu en Windows

Si ya se dispone de Ubuntu nativo o WSL 2 con Ubuntu, omitir este paso.

Abrir PowerShell como administrador y ejecutar:

```powershell
wsl --install -d Ubuntu
```

Reiniciar Windows si se solicita. Abrir Ubuntu y crear el usuario y contraseña de Linux. Verificar desde PowerShell:

```powershell
wsl -l -v
```

Ubuntu debe aparecer con versión 2. Si aparece con versión 1, ejecutar `wsl --set-version Ubuntu 2` (usar el nombre exacto de la distribución que aparece en el listado).

**Todos los comandos siguientes se ejecutan dentro de Ubuntu, no en PowerShell.**

### 4.2. Instalar Python, MPI y las dependencias

En todas las computadoras:

```bash
sudo apt update
sudo apt install -y python3 python3-mpi4py python3-pil \
  openmpi-bin libopenmpi-dev openssh-server openssh-client curl
```

Se utilizan los paquetes de Ubuntu para evitar instalar bibliotecas con `pip` sobre el Python del sistema. Se recomienda la misma versión de Ubuntu, Python y Open MPI en todos los nodos. Si ya se dispone de un entorno funcional, no es necesario reinstalarlo.

Verificar las dependencias en cada equipo:

```bash
python3 --version
mpirun --version
python3 -c 'from mpi4py import MPI; from PIL import Image; import zlib; print(MPI.Get_library_version()); print("Dependencias OK")'
mpirun -np 2 hostname
```

La biblioteca informada por mpi4py debe corresponder a Open MPI, no a MPICH. Si hay diferencias, resolverlas antes de ejecutar en red. No ejecutar `mpirun` con `sudo`.

### 4.3. Instalar Tailscale

Para las pruebas por Internet, instalar Tailscale **dentro de Ubuntu** en todas las computadoras (también cuando se usa WSL):

```bash
curl -fsSL https://tailscale.com/install.sh | sh
sudo service tailscaled start
sudo tailscale up
```

Abrir el enlace de autenticación que devuelve Tailscale. El coordinador debe crear o utilizar una red privada (tailnet) e invitar a los demás integrantes desde la consola de administración: <https://login.tailscale.com/admin/users>. Cada integrante acepta la invitación e inicia sesión en esa misma red con su propia cuenta.

Verificar en cada equipo:

```bash
tailscale status
tailscale ip -4
ip addr show tailscale0
whoami
hostname
```

Anotar la dirección IPv4 de Tailscale, el usuario Linux y el nombre de cada computadora. Los equipos deben estar autorizados a comunicarse entre sí; no se necesita abrir puertos del router hacia Internet.

### 4.4. Iniciar el servidor SSH

En todas las computadoras:

```bash
sudo service ssh start
sudo service ssh status
```

Si se utiliza una instalación con systemd activo, también es posible habilitar los servicios para que arranquen con Ubuntu:

```bash
sudo systemctl enable --now tailscaled ssh
```

Si systemd no está disponible, utilizar los comandos `service` al iniciar Ubuntu. No es necesario activar Tailscale SSH: esta guía utiliza OpenSSH sobre la red de Tailscale. Si existe un firewall, permitir SSH y el tráfico necesario de MPI entre los nodos autorizados por `tailscale0`; no deshabilitar el firewall de forma general.

## 5. Configuración del clúster (coordinador)

Una computadora actúa como coordinadora: desde allí se lanza `mpirun`. Las demás actúan como nodos de procesamiento y no deben ejecutar `mpirun` por separado.

En los ejemplos siguientes se utilizan direcciones y nombres de usuario ficticios. Sustituirlos por los valores obtenidos en el paso 4.3.

| Nodo | IPv4 de Tailscale (ejemplo) | Usuario Linux (ejemplo) | Slots |
| --- | --- | --- | ---: |
| Coordinador | 100.64.0.10 | usuario1 | 2 |
| Nodo 2 | 100.64.0.20 | usuario2 | 2 |
| Nodo 3 (opcional) | 100.64.0.30 | usuario3 | 2 |

### 5.1. Comprobar la conexión

Solo desde la computadora coordinadora:

```bash
tailscale ping 100.64.0.20
```

Si hay un tercer integrante:

```bash
tailscale ping 100.64.0.30
```

Un resultado `pong` indica que existe conectividad. Puede ser directa o mediante un servidor intermediario DERP; esta diferencia puede afectar los tiempos de comunicación.

### 5.2. Configurar SSH sin contraseña

Desde la coordinadora, comprobar si existe una clave pública:

```bash
ls ~/.ssh/id_ed25519.pub
```

Si no existe, generar una:

```bash
ssh-keygen -t ed25519
```

Aceptar la ubicación predeterminada. No sobrescribir claves existentes. Para una clave protegida con frase de paso, cargarla en un agente SSH antes de ejecutar MPI (`eval "$(ssh-agent -s)"` y `ssh-add ~/.ssh/id_ed25519`).

Copiar la clave pública al nodo remoto:

```bash
ssh-copy-id -i ~/.ssh/id_ed25519.pub usuario2@100.64.0.20
```

La primera conexión puede solicitar confirmar la identidad del equipo (verificar su huella) y la contraseña Linux del compañero. Esto se realiza una sola vez por nodo, salvo cambios de claves o usuarios. No compartir la clave privada.

Para que MPI sepa qué usuario utilizar, editar en la coordinadora:

```bash
nano ~/.ssh/config
```

Agregar (sin borrar otras configuraciones existentes):

```sshconfig
Host 100.64.0.20
    User usuario2
    IdentityFile ~/.ssh/id_ed25519
```

Para tres equipos, agregar otro bloque con la IP y el usuario del nodo 3 y repetir `ssh-copy-id` para ese equipo.

```bash
chmod 700 ~/.ssh
chmod 600 ~/.ssh/config
ssh -o BatchMode=yes 100.64.0.20 hostname
```

Debe devolver el nombre del nodo remoto sin pedir contraseña. Repetir para cada nodo adicional.

### 5.3. Preparar los archivos en una ubicación permanente

Se utiliza `~/mpi-integrador` en todos los equipos. No se utiliza `/tmp`, ya que su contenido puede desaparecer al reiniciar. Cada integrante puede tener un nombre de usuario Linux diferente.

Desde la carpeta original `Proyecto Final` del repositorio, en la coordinadora:

```bash
mkdir -p ~/mpi-integrador
cp main.py experiment.py run_cluster.sh imagen.jpg ~/mpi-integrador/
ssh 100.64.0.20 'mkdir -p ~/mpi-integrador'
scp main.py imagen.jpg 100.64.0.20:~/mpi-integrador/
```

Si se añade un tercer equipo:

```bash
ssh 100.64.0.30 'mkdir -p ~/mpi-integrador'
scp main.py imagen.jpg 100.64.0.30:~/mpi-integrador/
```

Si se modifica `main.py`, volver a copiarlo a todos los nodos. No es necesario copiar `experiment.py`, `run_cluster.sh` ni `hostfile` a los nodos remotos para las ejecuciones lanzadas desde la coordinadora. Se copia la imagen a todos como medida de preparación, aunque solo `rank 0` la lee.

Comprobar archivos y dependencias remotas:

```bash
cd ~/mpi-integrador
ls
ssh 100.64.0.20 'ls ~/mpi-integrador; python3 -c "from mpi4py import MPI; from PIL import Image; print(MPI.Get_library_version())"'
```

### 5.4. Crear el archivo hostfile

En la coordinadora, dentro de `~/mpi-integrador`:

```bash
nano hostfile
```

Para dos computadoras (reemplazar las IP de ejemplo):

```text
100.64.0.10 slots=2
100.64.0.20 slots=2
```

Para tres computadoras:

```text
100.64.0.10 slots=2
100.64.0.20 slots=2
100.64.0.30 slots=2
```

Guardar con `Ctrl+O`, Enter y salir con `Ctrl+X`.

Un slot es una unidad de asignación de procesos de MPI; no garantiza que exista un núcleo físico exclusivo. En estas pruebas se asignan hasta dos procesos por computadora. Mantener la IP de la coordinadora en la primera línea.

### 5.5. Probar el funcionamiento distribuido

Desde la coordinadora:

```bash
mpirun --hostfile hostfile \
  --map-by node \
  --mca btl_tcp_if_include tailscale0 \
  --prtemca oob_tcp_if_include tailscale0 \
  -np 4 hostname
```

Con dos computadoras y cuatro procesos deben aparecer dos veces el nombre de cada equipo (el orden puede variar). Con tres equipos, probar `-np 6` para obtener dos procesos por equipo.

Los parámetros de red corresponden a Open MPI 5: `btl_tcp_if_include` selecciona la interfaz de comunicación TCP de MPI y `oob_tcp_if_include` la del canal de control de PRRTE. `--map-by node` reparte los procesos entre nodos en lugar de llenar primero uno de ellos.

## 6. Ejecución en una sola computadora

No requiere Tailscale, SSH ni hostfile. Desde la carpeta que contiene `main.py` e `imagen.jpg`:

```bash
# Referencia secuencial
python3 main.py --baseline

# MPI local con 2 procesos
mpirun -np 2 python3 main.py --compare

# MPI local con 4 procesos
mpirun -np 4 python3 main.py --compare
```

Se pueden probar otras cantidades de procesos según el hardware. Si Open MPI informa falta de slots y se desea sobreasignar procesos intencionalmente para el experimento, usar `mpirun --oversubscribe -np 16 python3 main.py --compare`. Esto no agrega núcleos físicos.

## 7. Ejecución distribuida por Internet

Todos los integrantes deben mantener sus computadoras encendidas, conectadas a Internet y Ubuntu en funcionamiento, con Tailscale y SSH activos. Solo la coordinadora ejecuta los siguientes comandos.

```bash
cd ~/mpi-integrador
```

### 7.1. Dos computadoras, dos procesos

```bash
mpirun --hostfile hostfile \
  --map-by node \
  --mca btl_tcp_if_include tailscale0 \
  --prtemca oob_tcp_if_include tailscale0 \
  -np 2 bash -c 'cd "$HOME/mpi-integrador" && exec python3 main.py --compare'
```

Distribución esperada: un proceso por computadora.

### 7.2. Dos computadoras, cuatro procesos

```bash
mpirun --hostfile hostfile \
  --map-by node \
  --mca btl_tcp_if_include tailscale0 \
  --prtemca oob_tcp_if_include tailscale0 \
  -np 4 bash -c 'cd "$HOME/mpi-integrador" && exec python3 main.py --compare'
```

Distribución esperada: dos procesos por computadora.

### 7.3. Tres computadoras

Con los tres nodos incluidos en el hostfile, ejecutar el mismo comando anterior reemplazando `-np 4` por `-np 3` (un proceso por nodo) o `-np 6` (dos procesos por nodo). Verificar los nombres de host en la salida. Estos escenarios deben comprobarse cuando se incorpore el tercer equipo.

El comando `bash -c` permite que cada proceso entre en la carpeta personal de su propio usuario antes de ejecutar Python; evita el error de intentar abrir `main.py` desde una ruta que no existe en la computadora remota.

### 7.4. Parámetros de main.py

| Parámetro | Descripción |
| --- | --- |
| `--input archivo.jpg` | Imagen de entrada. Por defecto: `imagen.jpg`. |
| `--output archivo.png` | Imagen reconstruida. Por defecto: `imagen_reconstruida.png`. |
| `--level 6` | Nivel de compresión zlib de 0 a 9. Por defecto: 6. |
| `--compare` | Ejecuta las referencias secuenciales y calcula el speedup de compresión. |
| `--baseline` | Ejecuta solo la referencia secuencial (usar un único proceso). |

Para utilizar estos argumentos en red, añadirlos dentro de las comillas del comando `bash -c`.

## 8. Ejecución mediante run_cluster.sh (opcional)

La versión original de `run_cluster.sh` no incluye los parámetros de Tailscale ni el cambio de directorio en cada nodo. Para utilizarlo con esta configuración, sustituir su contenido por el siguiente (en la copia de trabajo):

```bash
#!/usr/bin/env bash
set -euo pipefail

NP="${1:?Uso: ./run_cluster.sh <n_procesos> [hostfile]}"
cd "$(dirname "$0")"
HOSTFILE="${2:-hostfile}"

mpirun --hostfile "$HOSTFILE" \
  --map-by node \
  --mca btl_tcp_if_include tailscale0 \
  --prtemca oob_tcp_if_include tailscale0 \
  -np "$NP" bash -c 'cd "$HOME/mpi-integrador" && exec python3 main.py --compare'
```

Dar permisos y ejecutar:

```bash
cd ~/mpi-integrador
chmod +x run_cluster.sh
./run_cluster.sh 2
./run_cluster.sh 4
```

## 9. Experimentos y generación de resultados

Se recomienda realizar tres repeticiones por escenario, manteniendo la misma imagen, el nivel de compresión, la cantidad de equipos y la configuración de red. Se utiliza la mediana de los tiempos para resumir las mediciones.

### 9.1. Experimento local (sin modificar experiment.py)

```bash
cd ~/mpi-integrador
python3 experiment.py --mode real --procs 1,2,4,8,16 \
  --reps 3 --level 6 --outdir experimento_local
```

El modo `real` utiliza MPI. El modo `emulate` utiliza procesos locales con `multiprocessing` y no debe presentarse como un experimento distribuido con MPI. El modo `auto` selecciona automáticamente entre los dos; para el informe conviene especificar `real`.

### 9.2. Experimento distribuido (adaptación de experiment.py)

La versión original admite `--hostfile`, pero no contiene las opciones de Tailscale y utiliza una ruta de Python y del script que pueden no existir en el equipo remoto. Para adaptar el script manteniendo el comportamiento local, abrir:

```bash
nano ~/mpi-integrador/experiment.py
```

En la función `run_real()`, sustituir únicamente el bloque que construye `cmd` (desde `cmd = ["mpirun", "--oversubscribe"]` hasta la línea inmediatamente anterior a `r = subprocess.run(...)`) por:

```python
            cmd = ["mpirun", "--oversubscribe"]
            if hostfile:
                cmd += [
                    "--hostfile", hostfile,
                    "--map-by", "node",
                    "--mca", "btl_tcp_if_include", "tailscale0",
                    "--prtemca", "oob_tcp_if_include", "tailscale0",
                    "-np", str(P),
                    "bash", "-c",
                    'cd "$HOME/mpi-integrador" && exec python3 main.py "$@"',
                    "_", "--compare", "--level", str(level),
                ]
            else:
                cmd += ["-np", str(P), sys.executable, "main.py",
                        "--compare", "--level", str(level)]
```

No modificar la línea `r = subprocess.run(...)` ni las operaciones posteriores. Validar la sintaxis:

```bash
python3 -m py_compile experiment.py
```

Con el hostfile de dos equipos:

```bash
python3 experiment.py --mode real --procs 2,4 --reps 3 \
  --hostfile hostfile --outdir experimento_cluster_2pc
```

Con el hostfile de tres equipos:

```bash
python3 experiment.py --mode real --procs 3,6 --reps 3 \
  --hostfile hostfile --outdir experimento_cluster_3pc
```

El modo real de la versión original usa `imagen.jpg` por defecto y no transmite el argumento `--input` al programa principal. Para usar otra imagen en los experimentos, preparar un archivo llamado `imagen.jpg` o adaptar el script adicionalmente.

### 9.3. Alternativa sin modificar experiment.py

Una vez adaptado `run_cluster.sh` según la sección 8, guardar la salida de cada ejecución individual:

```bash
mkdir -p mediciones_2pc
set -o pipefail
for p in 2 4; do
  for r in 1 2 3; do
    ./run_cluster.sh "$p" | tee "mediciones_2pc/p${p}_rep${r}.txt" || break 2
  done
done
```

Esta alternativa conserva los tiempos de Scatter/Gather y los nombres de host de cada repetición. Calcular luego las medianas para el informe. Es útil incluso cuando se usa `experiment.py`, dado que este último no guarda esas métricas específicas.

### 9.4. Archivos generados por experiment.py

```text
experimento_cluster_2pc/
├── resultados.csv  # Métricas resumidas por cantidad de procesos
├── resultados.md   # Tabla para el informe
├── speedup.png     # Gráfico del speedup
└── tiempo.png      # Gráfico del tiempo de compresión paralela
```

Los tiempos secuencial, paralelo y total son medianas de sus respectivas repeticiones; el speedup se calcula como el cociente de las medianas de compresión y la eficiencia como speedup dividido por el número de procesos. El CSV no conserva las mediciones individuales ni los tiempos de Scatter/Gather.

## 10. Interpretación de los resultados

| Métrica | Significado |
| --- | --- |
| Distribución por proceso | Identificador (rank), computadora, filas, bytes y tiempo de compresión de cada franja. |
| Scatter | Tiempo de distribución de datos a los procesos, medido en rank 0. |
| Compresión (máx local) | Mayor tiempo local de compresión entre todos los procesos. |
| Gather | Tiempo de recolección de resultados, medido en rank 0. |
| Total (wall clock) | Tiempo global medido por el programa, desde antes de dividir la imagen hasta reconstruirla y guardarla; no incluye el arranque de MPI, la apertura/conversión inicial de la imagen ni la comparación secuencial posterior. |
| Reconstrucción correcta | `True` si los bytes RGB reconstruidos coinciden con los de entrada. |
| Reducción de tamaño | Reducción de los bytes RGB originales respecto de las franjas comprimidas con zlib. No compara el tamaño de los archivos JPEG y PNG. |

Fórmulas:

- **Speedup de compresión** = tiempo secuencial de las mismas franjas / mayor tiempo local de compresión.
- **Eficiencia** = speedup / cantidad de procesos (multiplicar por 100 para expresarla en porcentaje).

Estos indicadores evalúan la fase de compresión y no representan necesariamente una mejora del tiempo global. Scatter y Gather incluyen transferencias y posibles esperas entre procesos. La conexión a Internet puede afectar el rendimiento global sin producir una reducción equivalente del tiempo de compresión local.

El hardware de cada nodo realiza efectivamente su parte del trabajo: los procesos remotos utilizan la CPU y la RAM de su propia computadora. Verificar los nombres de host en la salida para confirmar la distribución. Opcionalmente, instalar `htop` (`sudo apt install htop`) y observar los procesos de Python durante la ejecución; la compresión puede ser demasiado breve para detectarla visualmente.

## 11. Procedimiento después de apagar o reiniciar las computadoras

No se necesita reinstalar las dependencias ni regenerar las claves SSH en cada sesión.

**Cada integrante** abre Ubuntu y ejecuta:

```bash
sudo service tailscaled start
sudo tailscale up
sudo service ssh start
tailscale ip -4
```

**La coordinadora** verifica que la IP de cada integrante coincida con la del `hostfile` y `~/.ssh/config`. Si cambió, actualizarlos y comprobar SSH con la nueva IP.

```bash
tailscale ping 100.64.0.20
ssh -o BatchMode=yes 100.64.0.20 hostname
ssh 100.64.0.20 'ls ~/mpi-integrador'
cd ~/mpi-integrador
```

Repetir las comprobaciones para los demás nodos y ejecutar MPI según la sección 7 o los experimentos según la sección 9. Mantener las computadoras activas durante las pruebas; suspenderlas, apagar Ubuntu o desconectar Internet puede interrumpir una ejecución.

## 12. Solución de problemas

| Problema | Posible causa y solución |
| --- | --- |
| `python3: can't open file '/home/usuario/main.py'` | MPI no encuentra el script en el directorio remoto. Copiar los archivos a `~/mpi-integrador` en cada equipo y utilizar el comando con `bash -c` de la sección 7. |
| `Permission denied (publickey)` o solicitud de contraseña | Verificar usuario remoto, clave pública, `ssh-copy-id` y `~/.ssh/config`. Probar SSH con `BatchMode=yes`. |
| `Connection refused` | Comprobar que el servicio SSH esté activo en el nodo remoto. |
| `Connection timed out` o ausencia de respuesta | Comprobar Tailscale, IP, conectividad y reglas de acceso/firewall. Verificar la interfaz `tailscale0` en Ubuntu. |
| `ModuleNotFoundError: No module named 'mpi4py'` o `PIL` | Instalar `python3-mpi4py` o `python3-pil` en el equipo donde falla y comprobar qué Python se ejecuta. |
| MPI no reconoce `--prtemca` | Revisar la versión e implementación de MPI. Los parámetros distribuidos de esta guía corresponden a Open MPI 5 con PRRTE. |
| MPI informa que no hay slots suficientes | Comprobar que el número de procesos no supere los slots del hostfile; evitar sobreasignar salvo que sea parte del experimento. |
| `help-prun.txt` no encontrado (PMIx/PRRTE) | Puede ocultar el diagnóstico de MPI. Revisar primero el error de aplicación que aparece antes del aviso y verificar los paquetes/versiones de MPI si persiste. |
| Solo aparece un nombre de host | Revisar hostfile, cantidad de procesos, IP y `--map-by node`. |
| Scatter/Gather muy lentos | Revisar ancho de banda, latencia, conexión DERP y carga de red. No confundir con un fallo del algoritmo. |
| `Reconstrucción correcta: False` | La prueba de integridad no se superó; no considerar válida la medición hasta revisar la ejecución. |

## 13. Documentación de referencia

- [Open MPI — configuración de red TCP](https://docs.open-mpi.org/en/v5.0.x/tuning-apps/networking/tcp.html)
- [mpi4py — instalación](https://mpi4py.github.io/mpi4py/stable/html/install.html)
- [Tailscale — instalación en Linux](https://tailscale.com/docs/install/linux)
- [Tailscale — invitación de usuarios](https://tailscale.com/docs/features/sharing/how-to/invite-any-user)
- [WSL — instalación](https://learn.microsoft.com/es-es/windows/wsl/install)

**Nota de seguridad:** no publicar claves privadas, contraseñas ni enlaces de invitación de Tailscale en el repositorio. El hostfile debe adaptarse a cada red y puede mantenerse fuera del repositorio público.
