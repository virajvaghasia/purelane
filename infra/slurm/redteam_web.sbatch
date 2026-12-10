#!/usr/bin/env bash
# The red-team web app (E13) on a CPU node, scoring with an fp32 ONNX checkpoint, so no model runs
# on a laptop. The app listens on the node's loopback only; reach it with an SSH tunnel through
# the login node (the job log prints the command). Attempts are logged under PL_RT_DATA.
#   cp -r <local apps/web/src/purelane_web/dist> ~/purelane/apps/web/src/purelane_web/  # UI build
#   sbatch --account="$PL_ACCOUNT" --export=ALL,PL_CHECKPOINT=$HOME/pl/ckpt/onnx/aug0-parity,\
#     PL_RT_DATA=$HOME/pl/runs/e13 infra/slurm/redteam_web.sbatch
# PL_REDTEAM=0 serves the app as visitors would see it: Explore, Compare and About, no red team.
#SBATCH --job-name=pl-redteam-web
#SBATCH --partition=main
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --mem=16G
#SBATCH --time=04:00:00
#SBATCH --output=pl-redteam-web-%j.out

source "$SLURM_SUBMIT_DIR/infra/slurm/common.sh"
: "${PL_CHECKPOINT:?set PL_CHECKPOINT to an fp32 ONNX checkpoint directory}"
: "${PL_RT_DATA:?set PL_RT_DATA to the attempt log directory}"
if [[ -e "$PL_CHECKPOINT/model.int8.onnx" ]]; then
  echo "refusing: $PL_CHECKPOINT holds an int8 export (ADR-0035)" >&2
  exit 1
fi
if [[ ! -f "$SLURM_SUBMIT_DIR/apps/web/src/purelane_web/dist/index.html" ]]; then
  echo "no UI build in apps/web/src/purelane_web/dist: copy it from a machine with npm" >&2
  exit 1
fi
port="${PL_PORT:-8765}"
redteam=(--redteam)
page=/redteam
if [[ "${PL_REDTEAM:-1}" == 0 ]]; then
  redteam=()
  page=/
fi
image="$PL_IMAGES/${PL_CORE_IMAGE:-core.sif}"
check_core_image "$image"
mkdir -p "$PL_RT_DATA"
echo "On your laptop: ssh -N -L ${port}:127.0.0.1:${port} -J discovery $(hostname)"
echo "Then open http://127.0.0.1:${port}${page}"
apptainer exec --cleanenv "${core_bind[@]}" \
  --bind "$SLURM_SUBMIT_DIR/apps/web/src:/opt/purelane-web:ro" \
  --env HF_HUB_OFFLINE=1 --env TRANSFORMERS_OFFLINE=1 --env ORT_DISABLE_TELEMETRY=1 \
  --env "OMP_NUM_THREADS=${SLURM_CPUS_PER_TASK:-8}" --env PYTHONPATH=/opt/purelane-web \
  --env "PURELANE_WEB_CHECKPOINT=$PL_CHECKPOINT" --env PURELANE_WEB_SCORER=onnx \
  --env "PURELANE_WEB_DATA=$PL_RT_DATA" \
  "$image" python -m purelane_web.cli serve "${redteam[@]}" --host 127.0.0.1 --port "$port"
