#!/bin/bash
# Overnight split for the standalone 25 000 kW question.
#
# Six independent arms, five workers each: 30 of 32 cores, two left for the box.
#
# Why this shape, from the 2026-08-24 calibration sweep:
#
#   * Diversity comes from SEEDS AND WITNESSES, never from dropping the hint.
#     Measured head to head at 900 s: HINT_MODE=full gave seven incumbents and
#     reached 317 in six seconds; HINT_MODE=poles and HINT_MODE=none each gave
#     ZERO incumbents, burning the whole budget in feasibility_pump without ever
#     finding a first 239-panel packing. The witness is load bearing.
#
#   * Two basins, not one. hint_25000 sits two buildings short and frozen - it
#     produced the only 318 ever seen, at 1 858 s, and then nothing across seven
#     hours. relax_239 is a genuinely different 239/80 packing that is still
#     climbing (233 at 90 s), so it explores where the other cannot.
#
#   * Four arms on the near-miss basin, two on the explorer. The 318 escape is a
#     rare LNS event, so basin A gets more independent tickets; basin B gets
#     enough time to matter.
#
# Every arm writes its own live incumbent (TAG) and its own CP-SAT search log,
# so a silent arm can be told apart from a stuck one.

set -u
cd "$(dirname "$0")/.." || exit 1

SECONDS_PER_ARM=${SECONDS_PER_ARM:-28800}   # 8 h
WORKERS=${WORKERS:-5}
BASIN_A=results/hint_25000.json
BASIN_B=results/archive/overnight/relax_239.json

mkdir -p results/overnight_arms

launch() {                   # launch <tag> <seed> <witness>
  local tag=$1 seed=$2 witness=$3
  TAG="$tag" SEED="$seed" HINT_MODE=full \
  SEARCH_LOG="results/overnight_arms/search_$tag.log" \
    nohup uv run python -u tools/soft_coverage.py \
        13 "$SECONDS_PER_ARM" "$WORKERS" "$witness" \
    > "results/overnight_arms/arm_$tag.log" 2>&1 &
  echo "  $tag  seed $seed  $(basename "$witness")  pid $!"
}

echo "launching 6 arms x $WORKERS workers, ${SECONDS_PER_ARM}s each"
for s in 1 2 3 4; do launch "a$s" "$s" "$BASIN_A"; done
for s in 5 6;     do launch "b$s" "$s" "$BASIN_B"; done

echo
echo "watch:   tail -f results/overnight_arms/arm_*.log"
echo "results: results/soft/live_legendary_50_temp_robo_13poles_{a1..a4,b5,b6}.json"
echo
echo "A finished arm reporting 318 OPTIMAL is a PROOF that no standalone"
echo "25 000 kW tile exists. A 319 is the tile itself - verify it with:"
echo "  uv run python tools/standalone_check.py \\"
echo "      config/runs/legendary_50_temp_robo.toml <solution.json> /tmp/check.png"
echo "It must report 'dark when placed alone: 0'."
