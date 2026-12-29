"""Issue the original role projection, revision and complete-command holdout.

The same process and same native backend serve every trial.
Each training pass gets fresh raw inputs. No test frame is read until the
full program and every reduced program have finished learning.
"""
module TransferPlan
include("v22_partial_roles.jl")
const P=PartialRoleTrials
const H=P.H
const S=H.S
const T=S.T
const G=S.G

function run(input,target,original,projection,holdout,components=nothing)
    paths=(input,target,original,projection,holdout)
    if !isnothing(components)
        paths=(paths...,components)
    end
    allunique(abspath.(paths)) && !any(ispath,paths[3:end]) || error("Reused role plan")
    training=T.content_hash_file(input)
    backend=S.N.contract()
    n=5
    structures,rules,order,phases,trials=S.N.with_backend(backend) do
        panels=T.parse_json(read(input,String))
        base,rules=S.learn(panels)
        keys,phases=H.train(panels,n)
        trials=isnothing(components) ? nothing : P.prepare(panels,n)
        base,rules,keys,phases,trials
    end
    training==T.content_hash_file(input) || error("Changed historical observations")
    application=T.content_hash_file(target)
    request=T.parse_json(read(target,String))
    frame=T.matrix_frame(request["frame"])
    commands=G.Command[Tuple(Int.(c)) for c in request["commands"]]
    allunique(commands) && all(c->first(c) in request["menu"],commands) || error("Unissued command")
    branches=[G.transfer_apply(m,frame,commands) for m in structures]
    models=T.semantic_hash.(structures)
    claims=S.predict(structures,rules,request)
    answers=H.predict(order,phases,request,n)
    extension=isnothing(trials) ? nothing : P.bind(trials,request,n)
    application==T.content_hash_file(target) || error("Changed branch application")
    T.atomic_json(original,(;training,application,structures,branches))
    T.atomic_json(projection,(;training,application,models,rules,claims,backend))
    T.atomic_json(holdout,(;training,application,n,answers,backend))
    if !isnothing(components)
        T.atomic_json(components,(;training,application,n,extension...,backend))
    end
end
if abspath(PROGRAM_FILE)==@__FILE__
    run(ARGS...)
end
end
