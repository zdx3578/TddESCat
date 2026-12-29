"""Fit independent raw interventions first, then read the new prefix.

No question names, expected answers, roots, shapes or game keys cross this
interface. The host saves both input digests and the full pre-action plan.
"""
module GeneratedBranchTrials
using TddESCat
const T=TddESCat
const G=T.GeneratedReads
const A=T.AdjacentEffects

function observations(panel)
    frame=T.matrix_frame(panel["frame"])
    before=T.semantic_hash(panel["frame"])
    menu=unique(Int[first(r["command"]) for r in panel["arms"]])
    changes=A.ActionFrameDiff[]
    for arm in panel["arms"]
        c=Tuple(Int.(arm["command"]))
        frames=T.matrix_frame.(arm["frames"])
        ref=T.semantic_hash((before,arm))
        push!(changes,A.action_frame_diff(ref,before,c,frame,frames;menu))
    end
    changes
end
learn(panel)=G.transfer_program(observations(panel))

function run(input,target,output)
    training=T.content_hash_file(input)
    structures=NamedTuple[]
    T.NativeActionCategory.with_backend(T.NativeActionCategory.contract()) do
        panels=T.parse_json(read(input,String))
        append!(structures,learn.(panels))
    end
    T.content_hash_file(input)==training || error("Changed historical evidence")
    application=T.content_hash_file(target)
    request=T.parse_json(read(target,String))
    frame=T.matrix_frame(request["frame"])
    commands=G.Command[Tuple(Int.(c)) for c in request["commands"]]
    allunique(commands) && all(c->first(c) in request["menu"],commands) || error("Unissued command")
    branches=[G.transfer_apply(s,frame,commands) for s in structures]
    T.content_hash_file(target)==application || error("Changed request")
    T.atomic_json(output,(;training,application,structures,branches))
end
if abspath(PROGRAM_FILE)==@__FILE__
    run(ARGS...)
end
end
