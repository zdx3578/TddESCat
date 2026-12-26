#!/usr/bin/env bash
# Usage: P=... GAP=... GROOT=... bash tests/bench/v21_rebound_review.sh FULL_HISTORY_REPOSITORY NEW_DIRECTORY
set -euo pipefail
H=$(realpath "$1")
O=$(realpath -m "$2")
D="$PWD/docs/changelog/2026-12-26-V21共同程序与参照系/evidence/rebound"
K="$PWD/docs/changelog/2026-12-25-V21动作差分预测与连续控制/evidence/cross-control"
mkdir "$O"
(cd "$D" && sha256sum --quiet -c SHA256SUMS)
(cd "$K" && sha256sum --quiet -c SHA256SUMS)
export PYTHONPATH="$PWD:$PWD/python/src:$PWD/scripts"
run() {
    "$P" -B -m "tests.bench.v21_rebound_$1" "${@:2}"
}
run sources "$H" "$O/course80"
diff -qr "$D/course80" "$O/course80"
run compile "$O/course80" "$O/cap80.json" "$GAP" "$GROOT"
cmp "$D/cap80.json" "$O/cap80.json"
mkdir "$O/gaps80"
batches=(first second third joint)
for name in "${batches[@]}"; do
    run gaps "$H" "$name" "$D/small82/state-07-p70-$name.jsonl.gz" "$O/gaps80/$name.jsonl.gz" &
    pids+=("$!")
done
for pid in "${pids[@]}"; do wait "$pid"; done
diff -qr "$D/gaps80" "$O/gaps80"
for id in 80 82; do
    if [[ $id == 80 ]]; then
        stage=conditions
        rule=c80-conditions.json
    else
        stage=protect
        rule=protect82-conditions.json
    fi
    run "$stage" "$O/gaps80" "$O/cap80.json" "$O/$rule" "$GAP" "$GROOT"
    cmp "$D/$rule" "$O/$rule"
    pids=()
    for name in "${batches[@]}"; do
        run history "$H" "$name" "$D/small82/state-07-p70-$name.jsonl.gz" "$O/cap80.json" "$O/$rule" \
            "$O/reduce$id/$name" &
        pids+=("$!")
    done
    for pid in "${pids[@]}"; do wait "$pid"; done
    diff -qr "$D/reduce$id" "$O/reduce$id"
    run check "$H" "$O/reduce$id" "$O/cap80.json" "$O/$rule" >"$O/independent-$id.json"
    cmp "$D/independent-$id.json" "$O/independent-$id.json"
    run control "$H" "$K/public/public.jsonl.gz" "$O/cap80.json" "$O/$rule" "$O/control$id"
    if [[ $id == 80 ]]; then
        diff -qr "$K/programs" "$O/control$id"
    else
        (cd "$O/control$id" && sha256sum --quiet -c "$D/protected-control.sha256")
    fi
done
echo "All held-out programs, signed endpoint and control forecasts and scores verified."
