# Source this file in conference/B before running D.
export PYTHONDONTWRITEBYTECODE=1 PYTHONHASHSEED=0 PYTHONPATH=experiment_d/runtime:harvest/src:study:experiment_d
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 RAYON_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
export MPLCONFIGDIR=/tmp/harvest_d_mpl XDG_CACHE_HOME=/tmp/harvest_d_cache MPLBACKEND=Agg
