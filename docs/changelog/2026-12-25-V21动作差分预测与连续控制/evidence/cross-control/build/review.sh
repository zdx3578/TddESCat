#!/usr/bin/env bash
# Rebuild only from public archives and frozen signatures. No SDK dispatch.
set -euo pipefail
W=$(realpath "$1")
D=$(realpath "$2")
OUT=$(realpath -m "$3")
DATA=$(realpath "${4:-$W}")
C=docs/changelog/2026-12-25-V21动作差分预测与连续控制
E="$DATA/$C/evidence"
I="$OUT/review"
B41="$E/control-41"
mkdir "$OUT"
mkdir "$I"
(
    cd "$D"
    sha256sum --quiet -c FIRST.sha256
)
git -C "$W" archive e8c1cf67c9aeeee36bce575315c181c8175a2185 \
    julia/TddESCat third_party/symbolic-planners scripts tests config python | tar -xf - -C "$I"
cd "$I"
tar -xzf "$D/build/overlay.tar.gz"
sha256sum --quiet -c "$D/build/overlay.sha256"
ln -s "$DATA/docs" docs
export PYTHONPATH="$I:$I/scripts:$I/python/src"
export V21_HISTORY_GAP="$GAPP" V21_HISTORY_ROOTS="$GROOT"
export PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 JULIA_NUM_THREADS=1
"$P" -B -m unittest tests.python.test_v21_cross_control tests.python.test_v21_control_trials tests.python.test_v21_control_preimages tests.python.test_v21_competing_control tests.python.test_v21_control_cap
(
    cd "$B41"
    printf '%s\n' \
        'f6918622a6f5311fafc7715376cbbe94e9539c809365c9628e275829c6a679ca  issued.tar.xz' \
        'd4f564c7313d9dc31574c4da604630e49eea2ddca754460aab35bbb6e99e1a6f  physical.tar.xz' \
        | sha256sum --quiet -c -
)
tar -xf "$B41/issued.tar.xz" -C "$OUT" ctrl41-01/signed.jsonl.gz
run_check() {
    local name="$1"
    shift
    "$P" -B -m "tests.bench.v21_cross_control_$name" "$@"
}
run_check public "$E/joint" "$OUT/ctrl41-01/signed.jsonl.gz" "$OUT/public"
cmp "$D/public/public.jsonl.gz" "$OUT/public/public.jsonl.gz"
cmp "$D/public/public.json" "$OUT/public/public.json"
run_check sources "$I" "$E/fresh-41/registered.json" "$OUT/public/public.jsonl.gz" "$OUT/inputs"
cmp "$D/inputs.json" "$OUT/inputs/inputs.json"
proj="$D/projection"
if [[ ${RECOMPUTE_PROJECTION:-0} == 1 ]]; then
    proj="$OUT/projection"
    "$J" --project="$I/julia/TddESCat" --startup-file=no --history-file=no --threads=1 \
        --compiled-modules=existing -O1 tests/bench/v21_cross_control_projection.jl "$OUT/inputs" "$proj"
    for name in projection.json evidence.jsonl.gz projection.jsonl.gz; do
        cmp "$proj/$name" "$D/projection/$name"
    done
fi
if [[ ${RECHECK_PREFIXES:-0} == 1 ]]; then
    "$J" --project="$I/julia/TddESCat" --startup-file=no --history-file=no --threads=1 \
        --compiled-modules=existing -O1 tests/bench/v21_cross_control_recheck.jl \
        "$OUT/inputs" "$proj" "$OUT/recheck.json"
    cmp "$OUT/recheck.json" "$D/recheck.json"
fi
inputs=("$OUT/public" "$OUT/inputs" "$proj" "$D/programs/signed.jsonl.gz" "$D/programs/programs.jsonl.gz")
run_check freeze "${inputs[@]}" "$OUT/frozen" --gap "$GAPP" --gap-root "$GROOT"
for name in readings.jsonl.gz agenda.jsonl.gz preimages.json frozen.json; do
    cmp "$OUT/frozen/$name" "$D/frozen/$name"
done
run_check check "${inputs[@]}" "$OUT/frozen" "$OUT/verified.json"
cmp "$OUT/verified.json" "$D/verified.json"
tar -xf "$B41/physical.tar.xz" -C "$OUT"
run_check grade "$E/joint" "$OUT/control-41-all-b" "$OUT/frozen" "$OUT/verified.json" "$D/sdk" "$OUT/audit"
run_check profile "$D" "$OUT/inputs" "$OUT/profile"
run_check bounds "$OUT/public/public.jsonl.gz" "$B41/membership.jsonl.gz" "$OUT/frozen" "$OUT/bounds"
for name in audit/summary.json audit/outcomes.jsonl.gz audit/changes.jsonl.gz \
    profile/summary.json profile/applications.jsonl.gz bounds/summary.json bounds/bounds.jsonl.gz; do
    cmp "$OUT/$name" "$D/$name"
done
echo "fixed control review passed"
