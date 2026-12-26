#!/usr/bin/env bash
# Verify the historical and the additional public measurements. Never starts a new game.
set -euo pipefail
W=$(realpath "$1")
D=$(realpath "$2")
P95=$(realpath "$3")
OUT=$(realpath -m "$4")
P96=$(realpath "$6")
P98=$(realpath "$7")
DATA=$(realpath "${5:-$W}")
C=docs/changelog/2026-12-25-V21动作差分预测与连续控制
E="$DATA/$C/evidence"
I="$OUT/review"
mkdir "$OUT"
mkdir "$I"
(cd "$D" && sha256sum --quiet -c SIGNED.sha256)
(cd "$P95" && sha256sum --quiet -c FIRST.sha256)
git -C "$W" archive e8c1cf67c9aeeee36bce575315c181c8175a2185 \
    julia/TddESCat third_party/symbolic-planners scripts tests config python | tar -xf - -C "$I"
cd "$I"
for archive in "$P95" "$P96" "$P98" "$D"; do
    tar -xzf "$archive/build/overlay.tar.gz"
    sha256sum --quiet -c "$archive/build/overlay.sha256"
done
export PYTHONPATH="$I:$I/scripts:$I/python/src"
export V21_HISTORY_GAP="$GAPP" V21_HISTORY_ROOTS="$GROOT"
export PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 JULIA_NUM_THREADS=1
ln -s "$DATA/docs" docs
"$P" -B -m unittest tests.python.test_v21_cross_control tests.python.test_v21_control_trials tests.python.test_v21_control_preimages tests.python.test_v21_competing_control tests.python.test_v21_control_cap tests.python.test_v21_target_control tests.python.test_v21_control_residual tests.python.test_v21_control_extensions
(
    cd "$E/control-41"
    printf '%s\n' 'd4f564c7313d9dc31574c4da604630e49eea2ddca754460aab35bbb6e99e1a6f  physical.tar.xz' |
        sha256sum --quiet -c -
    tar -xf physical.tar.xz -C "$OUT"
)
HISTORY="$P95/public/public.jsonl.gz"
run_variant() {
    local module="$1"
    shift
    "$P" -B -m "tests.bench.v21_control_extensions_$module" "$@"
}
run_variant compile "$HISTORY" "$P96/frozen" "$OUT/points"
cmp "$OUT/points/registered.json" "$D/points/registered.json"
cmp "$OUT/points/points.jsonl.gz" "$D/points/points.jsonl.gz"
signs="$D"
if [[ ${RECOMPUTE_READERS:-0} == 1 ]]; then
    mkdir "$OUT/source"
    git -C "$W" archive 74850b2fed4fbc076edf3d6dc5dae4e1c483eabf \
        julia/TddESCat third_party/symbolic-planners config | tar -xf - -C "$OUT/source"
    signs="$OUT"
    for order in direct reverse; do
        run_variant issue "$E/joint" "$HISTORY" "$OUT/points" "$OUT/source" "$OUT/$order" \
            "$J" "$GAPP" "$GROOT" --order "$order"
        cmp "$OUT/$order/models.jsonl.gz" "$D/$order/models.jsonl.gz"
        cmp "$OUT/$order/signed.json" "$D/$order/signed.json"
    done
fi
run_variant freeze "$HISTORY" "$P96/frozen" "$OUT/points" "$signs/direct" "$signs/reverse" \
    "$OUT/frozen" "$GAPP" "$GROOT"
run_variant check "$HISTORY" "$P96/frozen" "$OUT/points" "$signs/direct" "$signs/reverse" \
    "$OUT/frozen" "$OUT/verified.json"
for name in frozen/frozen.json frozen/agenda.jsonl.gz frozen/readings.jsonl.gz frozen/proof.json verified.json; do
    cmp "$D/$name" "$OUT/$name"
done
run_variant scope "$HISTORY" "$P96/frozen" "$OUT/frozen" "$OUT/verified.json" "$OUT/scope.json" \
    --pin ebceb54315020699b95a33d5938398ea9d4da7760cceab93827d38fe1a2560d1
cmp "$D/scope.json" "$OUT/scope.json"
run_variant grade "$E/joint" "$OUT/control-41-all-b" "$P96" "$P98" "$OUT/frozen" "$OUT/verified.json" \
    "$D/sdk" "$OUT/audit" "$GAPP" "$GROOT" --pin ebceb54315020699b95a33d5938398ea9d4da7760cceab93827d38fe1a2560d1
for name in outcomes.jsonl.gz observed.json audit.json; do
    cmp "$D/audit/$name" "$OUT/audit/$name"
done
echo "common source intervention review passed"
