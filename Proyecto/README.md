# Compresión paralela de imágenes con MPI

**Trabajo práctico integrador — Paradigmas y Lenguajes de Programación**

El programa divide una imagen en franjas horizontales, las distribuye mediante MPI, las comprime con `zlib` y reconstruye la imagen sin pérdida de los píxeles RGB. Puede ejecutarse en una sola computadora o en varias conectadas por Internet mediante Tailscale.

## 1. Instalación (una sola vez)

En cada computadora, utilizar Ubuntu. Si se utiliza Windows y aún no se dispone de Ubuntu, instalar WSL desde PowerShell como administrador con `wsl --install -d Ubuntu` y completar la configuración de usuario.

En Ubuntu, instalar las dependencias:

```bash
sudo apt update
sudo apt install -y git python3 openmpi-bin libopenmpi-dev python3-mpi4py python3-pil
```

Para la ejecución distribuida, utilizar Open MPI 5.x en todos los equipos (preferentemente la misma versión). Verificar con `ompi_info --version` y `/usr/bin/python3 -c 'from mpi4py import MPI; import PIL; print(MPI.Get_library_version())'`.

En la computadora principal, clonar el repositorio si aún no existe:

```bash
mkdir -p ~/proyectos
cd ~/proyectos
git clone https://github.com/jorgefk28/PyLP---Integrador---G-01.git
```

Entrar a la carpeta del programa (en una copia actualizada del repositorio):

```bash
cd ~/proyectos/PyLP---Integrador---G-01/"Proyecto Final"/mpi-integrador
```

Estructura:

```text
Proyecto Final/
├── README.md
└── mpi-integrador/
    ├── main.py
    ├── experiment.py
    ├── run_cluster.sh
    ├── imagen.jpg
    └── hostfile
```

No se necesitan copias adicionales de estos archivos en `Proyecto Final`. Esta guía utiliza las versiones adaptadas de `run_cluster.sh` y `experiment.py`.

## 2. Ejecutar en una sola computadora

Desde `mpi-integrador`:

```bash
# Secuencial
/usr/bin/python3 main.py --baseline

# Paralela local
mpirun -np 2 /usr/bin/python3 main.py --compare
mpirun -np 4 /usr/bin/python3 main.py --compare
```

Para el modo local no se necesita SSH, Tailscale ni el hostfile.

## 3. Preparar dos computadoras (una sola vez)

**PC 1:** inicia las ejecuciones y también procesa una parte de la imagen.
**PC 2:** ejecuta automáticamente los procesos remotos; no debe iniciar `mpirun`.

### En ambas PC

Instalar las dependencias de la sección 1 y luego SSH y Tailscale (omitir la instalación si ya se realizó):

```bash
sudo apt install -y openssh-server openssh-client curl
curl -fsSL https://tailscale.com/install.sh | sh
sudo service tailscaled start
sudo tailscale up
sudo service ssh start
```

Incorporar los equipos a la misma red privada de Tailscale. La persona administradora puede invitar al compañero desde [el panel de Tailscale](https://login.tailscale.com/admin/users), sin compartir contraseñas. Autorizar las comunicaciones entre los nodos.

Consultar los datos de cada equipo:

```bash
tailscale ip -4
whoami
```

En lo que sigue, `100.64.0.10`, `100.64.0.20` y `usuario_pc2` son ejemplos: reemplazarlos por la IP de PC 1, la IP de PC 2 y el usuario Linux de PC 2, respectivamente.

### Solo en PC 1: configurar SSH

```bash
# Generar una clave solo si no existe (no sobrescribir una existente).
ssh-keygen -t ed25519
ssh-copy-id usuario_pc2@100.64.0.20
nano ~/.ssh/config
```

Al conectar por primera vez, verificar la huella del equipo remoto antes de aceptarla. Agregar a `~/.ssh/config` (sin borrar otras entradas):

```sshconfig
Host 100.64.0.20
    User usuario_pc2
    IdentityFile ~/.ssh/id_ed25519
```

```bash
chmod 600 ~/.ssh/config
ssh -o BatchMode=yes 100.64.0.20 hostname
```

Debe mostrar el nombre de PC 2 sin pedir contraseña. Si la clave tiene frase de paso, cargarla con `ssh-agent` y `ssh-add ~/.ssh/id_ed25519`.

### Solo en PC 1: preparar el código remoto

Desde `mpi-integrador`:

```bash
ssh 100.64.0.20 'mkdir -p "$HOME/proyectos/PyLP---Integrador---G-01/Proyecto Final/mpi-integrador"'
scp main.py imagen.jpg '100.64.0.20:proyectos/PyLP---Integrador---G-01/Proyecto Final/mpi-integrador/'
```

No es necesario clonar el repositorio en PC 2 si se usa esta copia. Repetir `scp` cuando cambie `main.py` o la imagen. Los archivos permanecen dentro del proyecto de cada usuario, incluso después de apagar las PC.

### Solo en PC 1: configurar `hostfile`

Editar `hostfile` dentro de `mpi-integrador` con las IP reales:

```text
100.64.0.10 slots=2
100.64.0.20 slots=2
```

Esto permite asignar dos procesos por equipo, cuatro en total. Mantener primero la IP del coordinador. No publicar IP ni usuarios reales innecesariamente en el repositorio.

## 4. Ejecutar en dos computadoras (cada jornada)

**En ambas PC**, abrir Ubuntu y activar los servicios si no están activos:

```bash
sudo service tailscaled start
sudo tailscale up
sudo service ssh start
```

**En PC 2**, dejar Ubuntu abierto y la conexión activa. No es necesario ejecutar el programa manualmente.

**En PC 1**, desde `mpi-integrador`:

```bash
tailscale ping 100.64.0.20
ssh -o BatchMode=yes 100.64.0.20 hostname
bash run_cluster.sh 2
bash run_cluster.sh 4
```

Comprobar que aparezcan los nombres de ambas computadoras, que el rank 0 esté en PC 1 y que el resultado sea `Reconstrucción correcta: True`. La imagen reconstruida queda en PC 1 como `imagen_reconstruida.png`.

| Procesos | PC 1 | PC 2 |
| --- | --- | --- |
| 2 | 1 | 1 |
| 4 | 2 | 2 |

El script contiene los parámetros de Open MPI 5 para utilizar la interfaz `tailscale0` y resuelve la ruta a partir del `$HOME` de cada usuario. Si cambia la ubicación del proyecto, actualizar esa ruta en `run_cluster.sh`.

## 5. Experimentos y resultados

Ejecutar únicamente en PC 1, desde `mpi-integrador`:

```bash
# Una computadora
/usr/bin/python3 experiment.py --mode real --procs 1,2,4 --reps 3 --outdir experimento_local

# Dos computadoras
/usr/bin/python3 experiment.py --mode real --procs 2,4 --reps 3 --hostfile hostfile --outdir experimento_distribuido
```

Para el experimento local del informe, ampliar `--procs` a `1,2,4,8,16` si el equipo dispone de recursos suficientes; el lanzador local permite sobreasignación de procesos.

Cada experimento genera `resultados.csv`, `resultados.md`, `speedup.png` y `tiempo.png` con las medianas de las repeticiones. Guardar también la salida de las pruebas manuales como evidencia de los hosts y los tiempos de Scatter/Gather, que no se exportan en el CSV original.

El speedup corresponde a la fase de compresión, no al tiempo total. La comunicación entre equipos por Internet puede hacer que el tiempo total distribuido sea mayor que el local. Las mediciones utilizan `imagen.jpg` y nivel de compresión 6 por defecto.

## 6. Problemas frecuentes

| Problema | Solución |
| --- | --- |
| No hay conexión | Revisar `tailscale status`, las IP y los permisos de la red privada. |
| SSH pide contraseña | Revisar la clave pública, el usuario y `~/.ssh/config`. |
| No encuentra `main.py` | Comprobar que exista en `mpi-integrador` en ambos equipos. |
| MPI se bloquea | Revisar versiones de MPI, Tailscale, SSH y que el firewall permita el tráfico necesario entre los nodos autorizados. No desactivar el firewall. |
| Las IP cambiaron | Actualizar el `hostfile`, `~/.ssh/config` y los comandos con las nuevas IP. |

Para comprobar el intercambio MPI entre nodos (PC 1):

```bash
mpirun --hostfile hostfile --map-by node --mca btl_tcp_if_include tailscale0 --prtemca oob_tcp_if_include tailscale0 -np 2 /usr/bin/python3 -c 'from mpi4py import MPI; c=MPI.COMM_WORLD; print(c.Get_rank(), MPI.Get_processor_name(), c.allgather(c.Get_rank()))'
```

Al terminar, esperar a que MPI finalice. Si se desea cerrar los servicios, en cada PC ejecutar `sudo service ssh stop`, `sudo tailscale down` y `sudo service tailscaled stop`. No eliminar las claves ni cerrar la sesión de la cuenta de Tailscale: se reutilizan en la próxima jornada.

**Alcance:** los comandos de red están basados en la ejecución distribuida realizada por el grupo con Ubuntu/WSL y Open MPI 5. La nueva ruta permanente y los scripts adaptados deben verificarse en ambos equipos antes de registrar las mediciones definitivas.
