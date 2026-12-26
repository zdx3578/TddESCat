#!/usr/bin/env bash
# Verify the historical and the additional public measurements. Never starts a new game.
set -euo pipefail
W=$(realpath "$1")
D=$(realpath "$2")
P95=$(realpath "$3")
OUT=$(realpath -m "$4")
P96=$(realpath "$6")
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
for archive in "$P95" "$P96" "$D"; do
    tar -xzf "$archive/build/overlay.tar.gz"
    sha256sum --quiet -c "$archive/build/overlay.sha256"
done
export PYTHONPATH="$I:$I/scripts:$I/python/src"
export V21_HISTORY_GAP="$GAPP" V21_HISTORY_ROOTS="$GROOT"
export PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 JULIA_NUM_THREADS=1
ln -s "$DATA/docs" docs
"$P" -B -m unittest tests.python.test_v21_cross_control tests.python.test_v21_control_trials tests.python.test_v21_control_preimages tests.python.test_v21_competing_control tests.python.test_v21_control_cap tests.python.test_v21_target_control tests.python.test_v21_control_limits
(
    cd "$E/control-41"
    printf '%s\n' 'd4f564c7313d9dc31574c4da604630e49eea2ddca754460aab35bbb6e99e1a6f  physical.tar.xz' |
        sha256sum --quiet -c -
    tar -xf physical.tar.xz -C "$OUT"
)
"$P" -B -m tests.bench.v21_control_limits_bounds "$E/joint" "$OUT/control-41-all-b" \
    "$E/control-41/membership.jsonl.gz" "$P96" "$OUT/findings" --gap "$GAPP" --gap-root "$GROOT"
"$P" -B -m tests.bench.v21_control_limits_check "$OUT/findings" "$OUT/checked.json"
for name in findings/bounds.json findings/openings.jsonl.gz findings/proof.json checked.json; do
    cmp "$D/$name" "$OUT/$name"
done
echo "control bounds reviewed"
