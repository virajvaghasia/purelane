#!/usr/bin/env bash
# Build one Apptainer image on a CPU node (login nodes kill long builds, and NFS home cannot be
# fakeroot's temp directory). PL_TARGET is the definition's name in infra/apptainer/ (core,
# core-gpu, gen, piarena); the image goes to $PL_IMAGES/<target>.sif.
#   sbatch --account="$PL_ACCOUNT" --export=ALL,PL_TARGET=piarena infra/slurm/build_image.sbatch
#SBATCH --job-name=pl-build
#SBATCH --partition=main
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --mem=96G
#SBATCH --time=02:00:00
#SBATCH --output=pl-build-%j.out

source "$SLURM_SUBMIT_DIR/infra/slurm/common.sh"
: "${PL_TARGET:?set PL_TARGET to core, core-gpu, gen or piarena}"
: "${PL_PURPOSE:=build ${PL_TARGET}.sif}"
cd "$SLURM_SUBMIT_DIR"
tmp="${SLURM_TMPDIR:-/tmp}/pl-build-${SLURM_JOB_ID}"
mkdir -p "$tmp"
export APPTAINER_TMPDIR="$tmp"
# common.sh binds scratch for jobs; a build's %post container has no such directory (job
# 13422497 failed on it).
unset APPTAINER_BIND
apptainer build --notest --fakeroot --force --mksquashfs-args "-processors 4 -mem 4G" \
  "$PL_IMAGES/$PL_TARGET.sif" "infra/apptainer/$PL_TARGET.def"
rm -rf "$tmp"
ls -la "$PL_IMAGES/$PL_TARGET.sif"
