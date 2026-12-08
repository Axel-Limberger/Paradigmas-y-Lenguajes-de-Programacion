# Compresión paralela de imágenes con MPI

**Trabajo práctico integrador — Paradigmas y Lenguajes de Programación**

Guía para ejecutar el proyecto en una computadora o de forma distribuida entre dos computadoras conectadas por Internet mediante Tailscale, sin necesidad de compartir una red LAN.

El programa divide una imagen en franjas horizontales, distribuye los datos mediante MPI, comprime cada franja con `zlib` y reconstruye la imagen en el proceso maestro, verificando su integridad.

## Elegir el modo de ejecución

| Modalidad | Requisitos | Procedimiento |
| --- | --- | --- |
| Secuencial | Una computadora con Python y las dependencias | Inicio rápido local |
| Paralela local | Una computadora con OpenMPI | Inicio rápido local |
| Distribuida por Internet | Dos computadoras con OpenMPI, SSH y Tailscale | Secciones 1 a 9 |

El modo local no requiere configurar Tailscale, SSH, firewall ni un `hostfile`.

## Inicio rápido: ejecución en una sola computadora

Instalar las dependencias y clonar el repositorio (omitir la clonación si ya existe una copia local):

```bash
sudo apt update
sudo apt install -y git python3 openmpi-bin libopenmpi-dev python3-mpi4py python3-pil
mkdir -p ~/proyectos
cd ~/proyectos
git clone https://github.com/jorgefk28/PyLP---Integrador---G-01.git
cd "PyLP---Integrador---G-01/Proyecto Final"
```

Verificar el entorno, los archivos y los argumentos disponibles:

```bash
/usr/bin/python3 -c 'from mpi4py import MPI; import PIL, zlib; print(MPI.Get_library_version())'
ls -lh main.py experiment.py imagen.jpg
/usr/bin/python3 main.py --help
/usr/bin/python3 experiment.py --help
```

Si falta `imagen.jpg`, copiar una imagen de prueba con ese nombre en el directorio actual. Ejecutar como usuario normal, no con `sudo mpirun`.

```bash
# Ejecución secuencial
/usr/bin/python3 main.py --baseline

# Ejecución paralela local con dos y cuatro procesos
mpirun -np 2 /usr/bin/python3 main.py --compare
mpirun -np 4 /usr/bin/python3 main.py --compare

# Mediciones repetidas (ajustar los procesos al hardware disponible)
/usr/bin/python3 experiment.py --mode real --procs 1,2,4 --reps 3 --outdir experimento_local
```

Comprobar la reconstrucción y consultar los resultados:

```bash
ls -lh imagen_reconstruida.png
cat experimento_local/resultados.md
```

Para ejecutar en dos computadoras, continuar con la configuración distribuida descrita a continuación.

---

## 1. Equipos y requisitos para la ejecución distribuida

| Dato | PC 1 (maestro y trabajador) | PC 2 (trabajador) |
| --- | --- | --- |
| Host (ejemplo) | `nodo1` | `nodo2` |
| Usuario (ejemplo) | `usuario_nodo1` | `usuario_nodo2` |
| IP Tailscale (ejemplo) | `100.64.0.10` | `100.64.0.20` |
| Ruta común de ejecución | `/opt/pylp-mpi` | `/opt/pylp-mpi` |

**Importante:** los nombres de host, usuarios y direcciones IP de la tabla son ficticios y se utilizan únicamente como ejemplos. Sustituir `100.64.0.10`, `100.64.0.20` y `usuario_nodo2` en todos los comandos y archivos de configuración por los valores reales obtenidos con `tailscale ip -4`, `whoami` y `hostname`. No es necesario renombrar los equipos ni crear usuarios con estos nombres. La guía utiliza Bash y está orientada a Ubuntu, Linux Mint y distribuciones compatibles con APT y systemd.

**PC 1** es el equipo lanzador y se espera que aloje el rank 0. Inicia todas las ejecuciones MPI. **PC 2** solamente debe mantener activos los servicios necesarios y disponer del código y sus dependencias. No se ejecuta `mpirun` simultáneamente en los dos equipos.

## 2. Configuración inicial (una sola vez)

Si los nodos ya están configurados, pasar directamente a la sección 3.

### 2.1. Instalar dependencias — ambas computadoras

```bash
sudo apt update
sudo apt install -y git python3 openmpi-bin libopenmpi-dev \
  python3-mpi4py python3-pil openssh-server openssh-client curl
```

Verificar:

```bash
python3 --version
mpirun --version
/usr/bin/python3 -c 'from mpi4py import MPI; import PIL, zlib; print(MPI.Get_library_version()); print("Pillow:", PIL.__version__); print("zlib:", zlib.ZLIB_VERSION)'
lscpu
```

Utilizar preferentemente la misma versión de OpenMPI en ambas computadoras. `zlib` forma parte de la biblioteca estándar de Python. No se requiere Matplotlib: `experiment.py` genera gráficos con Pillow.

### 2.2. Instalar y configurar Tailscale — ambas computadoras

Si todavía no está instalado:

```bash
curl -fsSL https://tailscale.com/install.sh | sh
sudo systemctl start tailscaled
sudo tailscale up
```

Autenticarse e incorporar ambos equipos a la misma red privada de Tailscale (tailnet). Se puede invitar al usuario del segundo nodo desde <https://login.tailscale.com/admin/users> sin compartir credenciales.

```bash
tailscale status
tailscale ip -4
```

Verificar que ambos dispositivos estén autorizados para comunicarse. Si aparece `no matching peer`, comprobar la tailnet, las IP y los permisos antes de continuar.

### 2.3. Configurar SSH — ambas computadoras y PC 1

**En ambas computadoras:**

```bash
sudo systemctl start ssh.socket ssh.service
whoami
hostname
```

Si la distribución no dispone de `ssh.socket`, utilizar solamente `sudo systemctl start ssh.service`.

**En PC 1:** reemplazar `usuario_nodo2` por el usuario real de PC 2 en los siguientes comandos.

```bash
ssh usuario_nodo2@100.64.0.20
```

La primera vez, verificar la huella del host remoto antes de aceptarla. Puede consultarse en PC 2 con `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub` si SSH presenta una clave Ed25519. Una vez conectado, comprobar `hostname` y regresar a la terminal local con `exit`.

Comprobar si ya existe una clave pública:

```bash
ls -la ~/.ssh/
```

Si no existe una clave Ed25519 que puedan utilizar, generarla (no sobrescribir claves existentes):

```bash
ssh-keygen -t ed25519
```

Copiar únicamente la clave pública a PC 2:

```bash
ssh-copy-id -i ~/.ssh/id_ed25519.pub usuario_nodo2@100.64.0.20
```

Si la clave tiene frase de paso, cargarla en `ssh-agent` antes de las pruebas no interactivas:

```bash
eval "$(ssh-agent -s)"
ssh-add ~/.ssh/id_ed25519
```

Si los usuarios de ambas computadoras son distintos, configurar el usuario remoto que debe utilizar MPI. En PC 1:

```bash
nano ~/.ssh/config
```

Agregar o actualizar este bloque, conservando las demás entradas del archivo:

```sshconfig
Host 100.64.0.20
    User usuario_nodo2
    IdentityFile ~/.ssh/id_ed25519
```

```bash
chmod 600 ~/.ssh/config
ssh -o BatchMode=yes 100.64.0.20 hostname
```

Debe aparecer el nombre de PC 2 sin solicitar contraseña. Si los usuarios son iguales, el bloque de configuración puede omitirse siempre que SSH funcione sin indicar el usuario. Para un clúster de dos nodos lanzado desde PC 1, empezar probando PC 1 → PC 2; si el entorno de ejecución exige SSH entre nodos en sentido inverso, repetir la configuración correspondiente desde PC 2 con su propia clave pública (nunca copiar claves privadas).

### 2.4. Preparar el proyecto — ambas computadoras

Si todavía no clonaron el repositorio:

```bash
mkdir -p ~/proyectos
cd ~/proyectos
git clone https://github.com/jorgefk28/PyLP---Integrador---G-01.git
```

Entrar al directorio del código y crear una ruta común para los dos nodos:

```bash
cd ~/proyectos/PyLP---Integrador---G-01/"Proyecto Final"
sudo mkdir -p /opt/pylp-mpi
sudo chown "$(id -un):$(id -gn)" /opt/pylp-mpi
cp main.py experiment.py /opt/pylp-mpi/
```

**Solo en PC 1**, desde el mismo directorio, copiar la imagen de prueba:

```bash
cp imagen.jpg /opt/pylp-mpi/
```

Si no está presente, colocar la imagen elegida con el nombre `imagen.jpg`. Para reproducir el informe, utilizar la misma imagen 4K de 3840 × 2160 píxeles.

**En ambas computadoras:**

```bash
cd /opt/pylp-mpi
sha256sum main.py experiment.py
```

Los hashes deben coincidir. Repetir la copia en ambos equipos si se modifica el código original. No hace falta un sistema de archivos compartido: solamente el rank 0 lee y guarda las imágenes. Mantener actualizada la copia de ejecución en ambos nodos cuando cambie el repositorio.

### 2.5. Crear el hostfile — solo PC 1

```bash
cd /opt/pylp-mpi
nano hostfile
```

Contenido (actualizar las IP si cambiaron):

```text
100.64.0.10 slots=2
100.64.0.20 slots=2
```

Guardar con `Ctrl+O`, Enter y `Ctrl+X`. Se asignan dos slots por computadora para ejecutar hasta cuatro procesos en total. Comprobar que cada equipo tenga recursos suficientes.

### 2.6. Revisar el firewall — ambas computadoras

Si utilizan UFW:

```bash
sudo ufw status
```

Si UFW está activo y bloquea la comunicación necesaria, autorizar únicamente al otro nodo por la interfaz de Tailscale. Estas reglas permiten el tráfico entrante de ese nodo, incluidos los puertos dinámicos de MPI; aplicarlas solo entre equipos de confianza y con autorización de sus usuarios.

**PC 1:**

```bash
sudo ufw allow in on tailscale0 from 100.64.0.20
```

**PC 2:**

```bash
sudo ufw allow in on tailscale0 from 100.64.0.10
```

No desactivar el firewall ni abrir puertos en los routers. Las políticas de acceso de la tailnet también deben permitir SSH y las comunicaciones TCP necesarias entre ambos nodos. Tailscale puede utilizar sus propias reglas de filtrado; estas reglas UFW solo son pertinentes si UFW está efectivamente bloqueando el tráfico. Si UFW no bloquea el tráfico, no es necesario agregar reglas.

## 3. Iniciar los servicios (cada jornada)

**En ambas computadoras:**

```bash
sudo systemctl start tailscaled
sudo tailscale up
sudo systemctl start ssh.socket ssh.service
```

Verificar:

```bash
systemctl is-active tailscaled ssh.socket ssh.service
tailscale status
tailscale ip -4
```

Si no existe `ssh.socket`, iniciar y comprobar únicamente `ssh.service` junto con `tailscaled`.

**PC 1:**

```bash
tailscale ping 100.64.0.20
ssh -o BatchMode=yes 100.64.0.20 hostname
```

**PC 2:**

```bash
tailscale ping 100.64.0.10
```

Un `pong` confirma comunicación mediante Tailscale; el comando SSH comprueba adicionalmente que es posible iniciar comandos remotos sin intervención manual. Si Tailscale usa un relay DERP, registrar ese dato, ya que puede afectar el rendimiento.

## 4. Comprobar MPI — solo PC 1

```bash
cd /opt/pylp-mpi
ls -lh main.py experiment.py imagen.jpg hostfile
mpirun -np 2 hostname
mpirun -np 2 /usr/bin/python3 -c 'from mpi4py import MPI; c=MPI.COMM_WORLD; print(c.Get_rank(), c.allgather(c.Get_rank()))'
```

### 4.1. Seleccionar la configuración de red según la versión de OpenMPI

Los comandos siguientes utilizan arrays de Bash y seleccionan la interfaz `tailscale0` para las comunicaciones de control y datos. Ejecutar **solo uno** de los bloques, en la terminal de PC 1.

**OpenMPI 5.x (PRRTE):**

```bash
MPI_RED=(--prtemca oob_tcp_if_include tailscale0 \
  --mca pml ob1 --mca btl_tcp_if_include tailscale0)
```

**OpenMPI 4.x (ORTE):**

```bash
MPI_RED=(--mca oob_tcp_if_include tailscale0 \
  --mca pml ob1 --mca btl_tcp_if_include tailscale0)
```

Estos ajustes dependen de la versión instalada y deben validarse en los equipos donde se realice la ejecución. No mezclar OpenMPI 4 y 5 entre nodos. Si se abre otra terminal, volver a definir `MPI_RED`.

### 4.2. Probar el lanzamiento remoto y el intercambio de datos

```bash
mpirun --hostfile hostfile --map-by node "${MPI_RED[@]}" -np 2 hostname
```

Deben aparecer dos nombres de host diferentes.

```bash
mpirun --hostfile hostfile --map-by node "${MPI_RED[@]}" \
  -np 2 /usr/bin/python3 -c 'from mpi4py import MPI; c=MPI.COMM_WORLD; print("Rank:", c.Get_rank(), "Host:", MPI.Get_processor_name(), "Datos:", c.allgather(c.Get_rank()), flush=True)'
```

Salida ilustrativa (el orden de las líneas puede variar):

```text
Rank: 0 Host: nodo1 Datos: [0, 1]
Rank: 1 Host: nodo2 Datos: [0, 1]
```

Confirmar que rank 0 esté en PC 1, donde está la imagen, y rank 1 en PC 2. Esta comprobación es necesaria porque `hostname` por sí solo demuestra el lanzamiento remoto, no el intercambio de datos MPI.

## 5. Ejecutar el programa — solo PC 1

Desde `/opt/pylp-mpi` y con `MPI_RED` definido para las ejecuciones distribuidas.

### 5.1. Ejecución secuencial

```bash
/usr/bin/python3 main.py --baseline --level 6
```

### 5.2. Ejecución paralela local

```bash
mpirun -np 2 /usr/bin/python3 main.py --compare --level 6
mpirun -np 4 /usr/bin/python3 main.py --compare --level 6
```

Opcionalmente, para evaluar ocho o dieciséis procesos si los recursos lo permiten:

```bash
mpirun --oversubscribe -np 8 /usr/bin/python3 main.py --compare --level 6
mpirun --oversubscribe -np 16 /usr/bin/python3 main.py --compare --level 6
```

`--oversubscribe` permite superar los slots disponibles, pero no añade núcleos físicos. Registrar si se utiliza.

### 5.3. Ejecución distribuida: dos computadoras y dos procesos

```bash
mpirun --hostfile hostfile --map-by node "${MPI_RED[@]}" \
  -np 2 /usr/bin/python3 main.py --compare --level 6
```

### 5.4. Ejecución distribuida: dos computadoras y cuatro procesos

```bash
mpirun --hostfile hostfile --map-by node "${MPI_RED[@]}" \
  -np 4 /usr/bin/python3 main.py --compare --level 6
```

| Prueba | Procesos PC 1 | Procesos PC 2 | Total |
| --- | ---: | ---: | ---: |
| Secuencial | 1 | 0 | 1 |
| Paralela local | 2 | 0 | 2 |
| Paralela local | 4 | 0 | 4 |
| Distribuida | 1 | 1 | 2 |
| Distribuida | 2 | 2 | 4 |

En la salida comprobar los nombres de ambos hosts, la distribución de ranks y `Reconstrucción correcta: True`.

### 5.5. Verificar la imagen reconstruida

```bash
xdg-open imagen.jpg
xdg-open imagen_reconstruida.png
```

Verificación independiente de los píxeles RGB:

```bash
/usr/bin/python3 -c 'from PIL import Image; a=Image.open("imagen.jpg").convert("RGB"); b=Image.open("imagen_reconstruida.png").convert("RGB"); print("Imagen idéntica:", a.size == b.size and a.tobytes() == b.tobytes())'
```

El programa sobrescribe `imagen_reconstruida.png` por defecto en cada ejecución paralela. Usar `--output nombre.png` en pruebas manuales si se desea conservar cada salida.

## 6. Realizar los experimentos automatizados — solo PC 1

El script `experiment.py` realiza varias repeticiones, calcula la mediana y genera tablas y gráficos. Usar `--mode real` para obtener mediciones MPI reales, no emuladas.

### 6.1. Experimento local (una computadora)

Desde `/opt/pylp-mpi`, sin variables MCA de Tailscale heredadas de pruebas anteriores:

```bash
/usr/bin/python3 experiment.py --mode real \
  --procs 1,2,4,8,16 --reps 3 --level 6 \
  --outdir experimento_local
```

Ajustar la lista de procesos a los recursos del equipo. El script incluye `--oversubscribe` en sus llamadas a `mpirun`.

### 6.2. Experimento distribuido (dos computadoras)

El script original no incorpora directamente los parámetros de Tailscale ni `--map-by node`. Se pueden pasar mediante variables de entorno MCA. Ejecutar el bloque que corresponda a la versión de OpenMPI en PC 1. Los paréntesis crean una subshell: las variables quedan limitadas al experimento y no afectan posteriores ejecuciones locales.

**OpenMPI 5.x:**

```bash
(
  export PRTE_MCA_oob_tcp_if_include=tailscale0
  export PRTE_MCA_rmaps_default_mapping_policy=node
  export OMPI_MCA_pml=ob1
  export OMPI_MCA_btl_tcp_if_include=tailscale0
  /usr/bin/python3 experiment.py --mode real \
    --procs 2,4 --reps 3 --level 6 \
    --hostfile hostfile --outdir experimento_distribuido
)
```

**OpenMPI 4.x:**

```bash
(
  export OMPI_MCA_oob_tcp_if_include=tailscale0
  export OMPI_MCA_rmaps_base_mapping_policy=node
  export OMPI_MCA_pml=ob1
  export OMPI_MCA_btl_tcp_if_include=tailscale0
  /usr/bin/python3 experiment.py --mode real \
    --procs 2,4 --reps 3 --level 6 \
    --hostfile hostfile --outdir experimento_distribuido
)
```

Si las pruebas muestran que el mapeo por nodo no se aplica, no considerar válida la medición distribuida. Revisar la configuración MCA y repetir las pruebas manuales antes de continuar.

**Importante:** usar `imagen.jpg` en el directorio de ejecución, porque la versión revisada de `experiment.py` no transmite `--input` a `main.py` en modo real. Verificar la distribución con las pruebas manuales de la sección 5, ya que el script no guarda los hosts de los ranks ni los tiempos individuales de Scatter y Gather en el CSV. Para mayor rigor, conservar las salidas de las pruebas distribuidas manuales.

### 6.3. Consultar resultados

```bash
cat experimento_local/resultados.md
cat experimento_distribuido/resultados.md
ls -lh experimento_local/ experimento_distribuido/
```

En cada directorio de resultados se generan:

- `resultados.csv`: tiempos y métricas en formato CSV.
- `resultados.md`: tabla para incorporar al informe.
- `speedup.png`: aceleración real frente a la ideal.
- `tiempo.png`: tiempo de compresión paralela.

```bash
xdg-open experimento_distribuido/speedup.png
xdg-open experimento_distribuido/tiempo.png
```

Los archivos de resultados se sobrescriben si se reutiliza el mismo directorio de salida. Elegir otro `--outdir` para conservar nuevas mediciones por separado.

## 7. Evidencias para el informe

Registrar o capturar:

- Versiones de OpenMPI, Python, mpi4py y Pillow, CPU y cantidad de núcleos/hilos de cada nodo.
- Conectividad por Tailscale (directa o mediante DERP).
- Salida MPI mostrando ranks en ambos hosts.
- Resultado de la verificación de integridad.
- Tiempos de compresión secuencial y paralela, Scatter, Gather y tiempo total medido.
- Archivos CSV, tablas y gráficos generados por los experimentos.

El speedup reportado corresponde a la fase de compresión de las mismas franjas: `S = T_secuencial / T_paralelo`. La eficiencia es `E = S / p` (multiplicar por 100 para expresarla en porcentaje). El tiempo total medido no incluye la apertura/conversión inicial de la imagen ni la comparación secuencial posterior. Una ejecución distribuida puede ser más lenta globalmente que una local debido a la comunicación por Internet; eso también constituye un resultado válido del trabajo.

## 8. Cerrar los servicios (ambas computadoras)

Esperar a que termine MPI o cancelar la ejecución desde la terminal lanzadora con `Ctrl+C` si está bloqueada. Si se abrió una sesión SSH, salir con `exit`. Desde la terminal local de cada equipo:

```bash
sudo systemctl stop ssh.socket ssh.service
sudo tailscale down
sudo systemctl stop tailscaled
```

Verificar:

```bash
systemctl is-active tailscaled ssh.socket ssh.service
```

Resultado esperado si existen las tres unidades:

```text
inactive
inactive
inactive
```

Si `ssh.socket` no existe, detener únicamente `ssh.service`. Si se agregaron reglas UFW temporales, se pueden retirar al terminar el trabajo (volver a agregarlas al iniciar la próxima jornada si son necesarias):

**PC 1:**

```bash
sudo ufw delete allow in on tailscale0 from 100.64.0.20
```

**PC 2:**

```bash
sudo ufw delete allow in on tailscale0 from 100.64.0.10
```

No utilizar `tailscale logout` ni eliminar las claves SSH si se pretende volver a trabajar con la misma configuración. Detener los servicios no modifica su inicio automático al reiniciar el sistema. Si se desea impedir que se inicien al arrancar, revisar y deshabilitar las unidades correspondientes con `systemctl disable` (sin desinstalarlas).

## 9. Resumen rápido de una jornada

Una vez realizada la configuración inicial:

**Ambas computadoras — activar:**

```bash
sudo systemctl start tailscaled
sudo tailscale up
sudo systemctl start ssh.socket ssh.service
```

**PC 2 — verificar y dejar encendida:**

```bash
tailscale ping 100.64.0.10
```

**PC 1 — comprobar y ejecutar (OpenMPI 5.x):**

```bash
tailscale ping 100.64.0.20
ssh -o BatchMode=yes 100.64.0.20 hostname
cd /opt/pylp-mpi
mpirun --hostfile hostfile --map-by node \
  --prtemca oob_tcp_if_include tailscale0 \
  --mca pml ob1 --mca btl_tcp_if_include tailscale0 \
  -np 4 /usr/bin/python3 main.py --compare --level 6
```

Para OpenMPI 4.x, sustituir `--prtemca oob_tcp_if_include` por `--mca oob_tcp_if_include`. Para ejecutar con dos procesos, cambiar `-np 4` por `-np 2`.

**Ambas computadoras — cerrar:**

```bash
sudo systemctl stop ssh.socket ssh.service
sudo tailscale down
sudo systemctl stop tailscaled
```

## 10. Solución de problemas frecuentes

| Problema | Qué comprobar |
| --- | --- |
| `no matching peer` | Misma tailnet, IP actual, dispositivos autorizados y políticas de acceso. |
| `Connection refused` en SSH | Servicio/socket activo en PC 2, puerto de SSH y firewall. |
| `Permission denied` en SSH | Usuario remoto, clave pública autorizada, permisos y `ssh -o BatchMode=yes`. |
| Error `help-schizo-ompi.txt` al consultar la versión | Consultar `ompi_info --version` y `dpkg -l \| grep openmpi`. Puede tratarse de un problema de empaquetado; verificar también `mpirun -np 2 hostname`. |
| `main.py` no encontrado | Código en la misma ruta `/opt/pylp-mpi` en ambos nodos. |
| No se encuentra `imagen.jpg` | Imagen presente en el directorio de trabajo del rank 0; comprobar que sea PC 1. |
| MPI se bloquea o no intercambia datos | Probar SSH y `allgather`, comprobar versiones MPI, políticas de red, interfaz `tailscale0` y firewall en ambos sentidos. |
| Todos los ranks aparecen en la misma PC | Revisar `hostfile`, IP y `--map-by node`. |
| Error de slots disponibles | Comprobar los slots y los recursos reales; no confundir sobreasignación con disponer de más núcleos. |
| `ssh.socket` sigue activo al detener SSH | Ejecutar `sudo systemctl stop ssh.socket ssh.service`. |

## 11. Alternativa: dos computadoras en la misma LAN

Si ambos nodos comparten una red local y pueden comunicarse directamente, no es necesario utilizar Tailscale. Utilizar las direcciones IP de la LAN (consultarlas con `ip -br addr`), mantener la configuración SSH y la ruta común del proyecto, y reemplazar las IP de ejemplo del `hostfile` por las IP reales de la LAN.

Probar primero `ssh -o BatchMode=yes IP_DEL_NODO_2 hostname` (reemplazar `IP_DEL_NODO_2` por la dirección real). Si existe un firewall, permitir las comunicaciones necesarias exclusivamente entre los nodos autorizados por la interfaz local correspondiente. No aplicar las reglas de `tailscale0` para esta modalidad.

Desde PC 1, en una terminal sin variables MCA de Tailscale y desde `/opt/pylp-mpi`:

```bash
mpirun --hostfile hostfile --map-by node -np 2 hostname
mpirun --hostfile hostfile --map-by node -np 2 /usr/bin/python3 -c 'from mpi4py import MPI; c=MPI.COMM_WORLD; print(c.Get_rank(), MPI.Get_processor_name(), c.allgather(c.Get_rank()))'
mpirun --hostfile hostfile --map-by node -np 2 /usr/bin/python3 main.py --compare
mpirun --hostfile hostfile --map-by node -np 4 /usr/bin/python3 main.py --compare
```

Verificar que el rank 0 corresponda al equipo que contiene la imagen y que los otros procesos se distribuyan según la configuración esperada. Si hay varias interfaces de red y MPI no selecciona la correcta, adaptar los parámetros de la sección 4.1 a la interfaz o subred LAN correspondiente.

## Referencias y alcance

- [Repositorio del proyecto](https://github.com/jorgefk28/PyLP---Integrador---G-01).
- [OpenMPI 5 — configuración de redes TCP](https://docs.open-mpi.org/en/v5.0.x/tuning-apps/networking/tcp.html).
- [OpenMPI 5 — parámetros MCA](https://docs.open-mpi.org/en/v5.0.9/mca.html).
- [OpenMPI — preguntas frecuentes sobre TCP (versiones anteriores)](https://www.open-mpi.org/faq/?category=tcp).
- [Tailscale — documentación](https://tailscale.com/kb).
- Informe del grupo: *Compresión paralela de imágenes con MPI*, 2026, secciones 4–6 y anexos A–C.

La guía está basada en el informe y en la versión del código público revisada al prepararla. Los comandos de configuración distribuida son una propuesta que debe validarse en cada entorno: no constituyen una certificación de compatibilidad con todas las distribuciones o versiones de MPI. Completar las pruebas de conectividad, SSH y `allgather` antes de iniciar las mediciones. Consultar `main.py --help` y `experiment.py --help` si se utiliza una revisión diferente del repositorio.
