#!/usr/bin/env bash
# Keep the GPU producing fresh networks for tools/destroy_repair.py --refill-dir.
#
# The CPU side is 99% linear programming and the GPU side is annealing; they
# share nothing, so running both saturates the machine instead of alternating
# between a busy card and busy cores. Before this pairing the card sat at 0%
# while 32 threads did LPs.
#
# Each round writes ONE pool file at a fresh seed. The consumer picks up files
# it has not seen, penalty-ranks the networks that are new to it, and queues the
# best few as additional starts - which is the cure for destroy-repair stalling
# out on a fixed set of entry points.
#
#   tools/generate_loop.sh <config.toml> <out-dir> [steps] [rounds] [first-seed]
set -euo pipefail

REPO=/home/bear/GitHub/Factorio-Solar-Panel-Optimization
CONFIG=${1:?usage: generate_loop.sh <config.toml> <out-dir> [steps] [rounds] [seed]}
OUT_DIR=${2:?}
STEPS=${3:-15000}
ROUNDS=${4:-40}
SEED=${5:-1000}

cd "$REPO"
mkdir -p "$OUT_DIR"

for round in $(seq 1 "$ROUNDS"); do
    seed=$((SEED + round))
    target="$OUT_DIR/pool_seed${seed}.json"
    partial="$OUT_DIR/.pool_seed${seed}.partial"
    echo "=== round $round/$ROUNDS, seed $seed, $(date -Is) ==="
    # Write to a hidden name first: the consumer globs *.json, and a half-written
    # file would be read as truncated JSON.
    .venv-gpu/bin/python tools/gpu_stage_a.py "$CONFIG" \
        --batch 12288 --steps "$STEPS" --standalone --report 5000 \
        --seed "$seed" --out "$partial" || echo "  (seed $seed produced nothing)"
    [ -f "$partial" ] && mv "$partial" "$target" && echo "  -> $target"
done
echo "=== producer finished $(date -Is) ==="
