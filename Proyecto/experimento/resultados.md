# Resultados del experimento de speedup

- Modo de medición: **MPI real (mpirun)**
- Nivel zlib: 6
- Métrica: `speedup = t_compresión_secuencial / t_compresión_paralela`
  (la compresión paralela es el máximo tiempo local entre procesos)

| Procesos | T. comp. secuencial (s) | T. comp. paralela (s) | Speedup | Eficiencia | T. total wall (s) | OK |
|---:|---:|---:|---:|---:|---:|:---:|
| 1 | 1.1246 | 1.2744 | 0.88x | 0.88 | 5.5620 | sí |
| 2 | 1.1006 | 0.6073 | 1.81x | 0.91 | 4.7332 | sí |
| 4 | 1.2452 | 0.3623 | 3.44x | 0.86 | 5.0105 | sí |
| 8 | 1.1576 | 0.2097 | 5.52x | 0.69 | 4.1695 | sí |
| 16 | 1.1141 | 0.1909 | 5.84x | 0.36 | 4.0774 | sí |
