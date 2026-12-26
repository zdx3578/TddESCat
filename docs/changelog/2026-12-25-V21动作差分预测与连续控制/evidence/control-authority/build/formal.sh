#!/usr/bin/env bash
# Load the submitted include at package initialization; use the same genuine worker and CAP service.
set -euo pipefail
W=$(realpath "$1")
D=$(realpath "$2")
P95=$(realpath "$3")
OUT=$(realpath -m "$4")
P96=$(realpath "$5")
P98=$(realpath "$6")
P99=$(realpath "$7")
I="$OUT/review"
mkdir "$OUT"
mkdir "$I"
(cd "$D" && sha256sum --quiet -c SIGNED.sha256)
git -C "$W" archive e8c1cf67c9aeeee36bce575315c181c8175a2185 scripts tests config python | tar -xf - -C "$I"
git -C "$W" archive 0085f83eb4ef29d58ea266b8a78108a5815da3bc \
    julia/TddESCat third_party/symbolic-planners | tar -xf - -C "$I"
cd "$I"
for source in "$P95" "$P96" "$P98" "$P99" "$D"; do
    tar -xzf "$source/build/overlay.tar.gz"
    sha256sum --quiet -c "$source/build/overlay.sha256"
done
# Refuse a different base, even if an approximate patch application would work.
"$P" -B - <<'PY'
from pathlib import Path
from hashlib import sha256
p=Path("julia/TddESCat/src/CommonControl.jl")
assert sha256(p.read_bytes()).hexdigest()=="b05730ccb7a3a657bc07b90c97287bc899d8be1970744eb4d82b950e711f2093"
p.write_text(p.read_text().replace('include("CommonCommitments.jl")','include("CommonCommitments.jl")\ninclude("ContactOffers.jl")'))
assert sha256(p.read_bytes()).hexdigest()=="b88bedd5a72f92804e087457b35998eb0a809d4820b0c74e0ad04d1fb0193f97"
PY
export PYTHONPATH="$I:$I/scripts:$I/python/src"
export TDDE_ACTION_CAP_GAP="$GAPP" TDDE_ACTION_CAP_ROOTS="$GROOT"
export OPENBLAS_NUM_THREADS=1 JULIA_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
export V21_FACTOR_KERNEL="${V21_FACTOR_KERNEL:-$W/target/release/factor-kernel}"
sha256sum "$V21_FACTOR_KERNEL"
"$J" --history-file=no --startup-file=no --threads=1 --compiled-modules=existing -O1 \
    --project="$I/julia/TddESCat" -e 'using TddESCat; @assert isdefined(TddESCat.CommonControl,:contact_commit); include(only(ARGS))' \
    tests/julia/v21_control_authority.jl
"$P" -B -m tests.bench.v21_control_authority_issue "$P95/public/public.jsonl.gz" "$P96/frozen" \
    "$P99/points" "$D" "$OUT/formal" "$J" --order direct
cmp "$D/direct/requests.jsonl.gz" "$OUT/formal/requests.jsonl.gz"
"$P" -B - "$D/direct/signed.json" "$OUT/formal/signed.json" <<'PY'
import json,sys
from pathlib import Path
old,new=(json.loads(Path(p).read_bytes()) for p in sys.argv[1:])
old["sources"]["julia/TddESCat/src/CommonControl.jl"]="b88bedd5a72f92804e087457b35998eb0a809d4820b0c74e0ad04d1fb0193f97"
assert old==new
PY
echo "formal static include re-signing matched every request"
