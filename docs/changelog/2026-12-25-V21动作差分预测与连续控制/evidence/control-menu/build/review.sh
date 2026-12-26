#!/usr/bin/env bash
# Verify the historical and the additional public measurements. Never starts a new game.
set -euo pipefail
W=$(realpath "$1")
D=$(realpath "$2")
P95=$(realpath "$3")
OUT=$(realpath -m "$4")
P96=$(realpath "$6")
P97=$(realpath "$7")
BUNDLE=$(realpath "$8")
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
for archive in "$P95" "$P96" "$P97" "$D"; do
    tar -xzf "$archive/build/overlay.tar.gz"
    sha256sum --quiet -c "$archive/build/overlay.sha256"
done
export PYTHONPATH="$I:$I/scripts:$I/python/src"
export V21_HISTORY_GAP="$GAPP" V21_HISTORY_ROOTS="$GROOT"
export PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 JULIA_NUM_THREADS=1
ln -s "$DATA/docs" docs
"$P" -B -m unittest tests.python.test_v21_cross_control tests.python.test_v21_control_trials tests.python.test_v21_control_preimages tests.python.test_v21_competing_control tests.python.test_v21_control_cap tests.python.test_v21_target_control tests.python.test_v21_control_limits tests.python.test_v21_control_menu
(
    cd "$E/control-41"
    printf '%s\n' 'd4f564c7313d9dc31574c4da604630e49eea2ddca754460aab35bbb6e99e1a6f  physical.tar.xz' |
        sha256sum --quiet -c -
    tar -xf physical.tar.xz -C "$OUT"
)
"$P" -B -m tests.bench.v21_control_limits_check "$P97/findings" "$OUT/checked.json"
cmp "$P97/checked.json" "$OUT/checked.json"
(
    cd "$D/physical"
    sha256sum --quiet -c volumes.sha256
    cat sdk.tar.xz.[0-9][0-9][0-9] | xz -dc | tar -xf - -C "$OUT"
)
(cd "$OUT" && sha256sum --quiet -c "$D/physical/files.sha256")
run_menu() {
    local module="$1"
    shift
    "$P" -B -m "tests.bench.v21_control_menu_$module" "$@"
}
run_menu register "$E/joint" "$P97" "$BUNDLE" "$OUT/register.json"
cmp "$D/register.json" "$OUT/register.json"
run_menu pilot "$OUT/register.json" "$OUT/sdk-01" "$OUT/pilot.json"
cmp "$D/pilot.json" "$OUT/pilot.json"
run_menu check "$E/joint" "$P97" "$P96" "$OUT/control-41-all-b" "$OUT/register.json" \
    "$OUT/pilot.json" "$OUT/sdk-01" "$OUT/audit" "$GAPP" "$GROOT" --pin 29a20ac9daa0994fb4857d05e4109f8fb99a514e835f3883f82004975c750787
for name in cap.json groups.jsonl.gz audit.json; do
    cmp "$D/audit/$name" "$OUT/audit/$name"
done
echo "exhaustive public menu review passed"
