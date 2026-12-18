#!/usr/bin/env bash
# Optional: text-to-motion (MoMask). Follows the MoMask README; weights come from its own download script.
# Check MoMask's licence and the HumanML3D/SMPL data terms before commercial use.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p third_party
if [ ! -d third_party/momask-codes ]; then
  git clone --depth 1 https://github.com/EricGuo5513/momask-codes third_party/momask-codes
fi
cd third_party/momask-codes
# Do NOT install their pinned torch on top of the notebook's torch: filter it out.
if [ -f requirements.txt ]; then
  grep -viE '^(torch|torchvision|torchaudio)' requirements.txt > /tmp/momask_req.txt || true
  pip install --quiet -r /tmp/momask_req.txt || echo "warning: some MoMask requirements failed"
fi
pip install --quiet gdown ftfy regex "git+https://github.com/openai/CLIP.git" || echo "warning: CLIP install failed"
if [ ! -d checkpoints ]; then
  bash prepare/download_models.sh
fi
test -d checkpoints && echo "OK: MoMask ready (run: python -m tms run ... with motion.backends including 'momask')"
