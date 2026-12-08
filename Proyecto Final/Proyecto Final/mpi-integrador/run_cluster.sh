#!/usr/bin/env bash
# Ejecuta la compresión paralela en un cluster definido en ./hostfile.
#
# Uso:   ./run_cluster.sh <n_procesos> [hostfile]
# Ej.:   ./run_cluster.sh 6 hostfile
#
# Antes de usarlo:
#   - Editá ./hostfile con los nombres/IPs de las PCs y sus slots.
#   - Configurá SSH sin contraseña hacia cada PC (ver README.md).
set -euo pipefail

NP="${1:?Uso: ./run_cluster.sh <n_procesos> [hostfile]}"
HOSTFILE="${2:-hostfile}"

# OpenMPI (por defecto). Con MPICH sería: mpiexec -f "${HOSTFILE}" -n "${NP}" ...
echo ">> mpirun --hostfile ${HOSTFILE} -np ${NP} python3 main.py --compare"
mpirun --hostfile "${HOSTFILE}" -np "${NP}" \
    python3 main.py \
        --input imagen.jpg \
        --output imagen_reconstruida.png \
        --compare
