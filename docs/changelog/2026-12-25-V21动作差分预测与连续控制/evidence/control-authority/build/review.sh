#!/usr/bin/env bash
# Rebuild the caller-specific reads and their independent review without launching a new game.
set -euo pipefail
W=$(realpath "$1")
D=$(realpath "$2")
P95=$(realpath "$3")
OUT=$(realpath -m "$4")
DATA=$(realpath "${5:-$W}")
P96=$(realpath "$6")
P98=$(realpath "$7")
P99=$(realpath "$8")
E="$DATA/docs/changelog/2026-12-25-V21动作差分预测与连续控制/evidence"
I="$OUT/review"
mkdir "$OUT"
mkdir "$I"
(cd "$D" && sha256sum --quiet -c SIGNED.sha256)
(cd "$P99" && sha256sum --quiet -c SIGNED.sha256)
(cd "$P95" && sha256sum --quiet -c FIRST.sha256)
git -C "$W" archive e8c1cf67c9aeeee36bce575315c181c8175a2185 \
    scripts tests config python | tar -xf - -C "$I"
git -C "$W" archive 0085f83eb4ef29d58ea266b8a78108a5815da3bc \
    julia/TddESCat third_party/symbolic-planners | tar -xf - -C "$I"
cd "$I"
for archive in "$P95" "$P96" "$P98" "$P99" "$D"; do
    tar -xzf "$archive/build/overlay.tar.gz"
    sha256sum --quiet -c "$archive/build/overlay.sha256"
done
export PYTHONPATH="$I:$I/scripts:$I/python/src"
export V21_HISTORY_GAP="$GAPP" V21_HISTORY_ROOTS="$GROOT"
export TDDE_ACTION_CAP_GAP="$GAPP" TDDE_ACTION_CAP_ROOTS="$GROOT"
export OPENBLAS_NUM_THREADS=1 JULIA_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
export V21_FACTOR_KERNEL="${V21_FACTOR_KERNEL:-$W/target/release/factor-kernel}"
ln -s "$DATA/docs" docs
"$P" -B -m unittest tests.python.test_v21_cross_control tests.python.test_v21_control_trials tests.python.test_v21_control_preimages tests.python.test_v21_competing_control tests.python.test_v21_control_cap tests.python.test_v21_target_control tests.python.test_v21_control_residual tests.python.test_v21_control_extensions tests.python.test_v21_control_authority
if [[ ${RUN_JULIA:-1} == 1 ]]; then
    sha256sum "$V21_FACTOR_KERNEL"
    "$J" --history-file=no --startup-file=no --threads=1 --compiled-modules=existing -O1 \
        --project="$I/julia/TddESCat" tests/julia/v21_control_authority.jl
fi
(
    cd "$E/control-41"
    printf '%s\n' 'd4f564c7313d9dc31574c4da604630e49eea2ddca754460aab35bbb6e99e1a6f  physical.tar.xz' |
        sha256sum --quiet -c -
    tar -xf physical.tar.xz -C "$OUT"
)
HISTORY="$P95/public/public.jsonl.gz"
run_check() {
    local command="$1"
    shift
    "$P" -B -m "tests.bench.v21_control_authority_$command" "$@"
}
views="$D"
if [[ ${RECOMPUTE_READERS:-0} == 1 ]]; then
    views="$OUT"
    for mode in level segment; do
        run_check segment "$E/joint" "$HISTORY" "$P99/points" "$OUT/$mode" "$J" --mode "$mode" --order reverse
        cmp "$D/$mode/signed.json" "$OUT/$mode/signed.json"
        cmp "$D/$mode/models.jsonl.gz" "$OUT/$mode/models.jsonl.gz"
    done
fi
orders="$D"
if [[ ${RUN_JULIA:-1} == 1 ]]; then
    orders="$OUT"
    for order in direct reverse; do
        run_check issue "$HISTORY" "$P96/frozen" "$P99/points" "$views" "$OUT/$order" "$J" --order "$order"
        cmp "$D/$order/signed.json" "$OUT/$order/signed.json"
        cmp "$D/$order/requests.jsonl.gz" "$OUT/$order/requests.jsonl.gz"
    done
fi
run_check check "$HISTORY" "$P96/frozen" "$P99/points" "$views" "$P99/direct" \
    "$orders/direct" "$orders/reverse" "$OUT/verified.json"
cmp "$D/verified.json" "$OUT/verified.json"
run_check grade "$E/joint" "$OUT/control-41-all-b" "$P96" "$P98" "$P99" "$orders/direct" \
    "$OUT/verified.json" "$OUT/audit" "$GAPP" "$GROOT" --pin 09a260f009004d36630fde383fd65d8a6c5f5c641f17e1e3af3970a76c81d8a8
for name in outcomes.jsonl.gz observed.json audit.json; do
    cmp "$D/audit/$name" "$OUT/audit/$name"
done
echo "fixed contact authority review passed"
