#!/usr/bin/env bash
# Verify the historical and the additional public measurements. Never starts a new game.
set -euo pipefail
W=$(realpath "$1")
D=$(realpath "$2")
P95=$(realpath "$3")
OUT=$(realpath -m "$4")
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
for archive in "$P95" "$D"; do
    tar -xzf "$archive/build/overlay.tar.gz"
    sha256sum --quiet -c "$archive/build/overlay.sha256"
done
export PYTHONPATH="$I:$I/scripts:$I/python/src"
export V21_HISTORY_GAP="$GAPP" V21_HISTORY_ROOTS="$GROOT"
export PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 JULIA_NUM_THREADS=1
ln -s "$DATA/docs" docs
"$P" -B -m unittest tests.python.test_v21_cross_control tests.python.test_v21_control_trials tests.python.test_v21_control_preimages tests.python.test_v21_competing_control tests.python.test_v21_control_cap tests.python.test_v21_target_control
run_review() {
    local task="$1"
    shift
    "$P" -B -m "tests.bench.v21_target_control_$task" "$@"
}
HISTORY="$P95/public/public.jsonl.gz"
run_review compile "$HISTORY" "$OUT/queries"
run_review freeze "$HISTORY" "$OUT/queries" "$OUT/frozen" --gap "$GAPP" --gap-root "$GROOT"
run_review check "$HISTORY" "$OUT/queries" "$OUT/frozen" "$OUT/verified.json"
for name in verified.json queries/index.json queries/questions.jsonl.gz frozen/members.json \
    frozen/preimages.json frozen/agenda.jsonl.gz frozen/predicates.jsonl.gz frozen/frozen.json; do
    cmp "$D/$name" "$OUT/$name"
done
(
    cd "$E/control-41"
    printf '%s\n' 'd4f564c7313d9dc31574c4da604630e49eea2ddca754460aab35bbb6e99e1a6f  physical.tar.xz' |
        sha256sum --quiet -c -
    tar -xf physical.tar.xz -C "$OUT"
)
run_review grade "$E/joint" "$OUT/control-41-all-b" "$OUT/queries" "$OUT/frozen" \
    "$OUT/verified.json" "$D/sdk" "$OUT/audit" --gap "$GAPP" --gap-root "$GROOT"
run_review profile "$D" "$OUT/profile"
for name in audit/summary.json audit/outcomes.jsonl.gz audit/observed.json profile/summary.json \
    profile/nominations.jsonl.gz; do
    cmp "$D/$name" "$OUT/$name"
done
echo "target control review passed"
