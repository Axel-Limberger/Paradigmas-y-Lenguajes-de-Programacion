#!/usr/bin/env bash
# Uso: bash run_cluster.sh 4 [hostfile] [argumentos de main.py]
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
NP="${1:?Uso: bash run_cluster.sh <procesos> [hostfile]}"
shift
HOSTFILE="${1:-hostfile}"
if (($#)); then shift; fi

# Open MPI 5.x y Tailscale. Cada nodo resuelve su propio $HOME.
exec mpirun --hostfile "$HOSTFILE" --map-by node \
    --mca btl_tcp_if_include tailscale0 \
    --prtemca oob_tcp_if_include tailscale0 \
    -np "$NP" bash -c 'cd "$HOME/proyectos/PyLP---Integrador---G-01/Proyecto Final/mpi-integrador" && exec /usr/bin/python3 main.py --compare "$@"' _ "$@"
