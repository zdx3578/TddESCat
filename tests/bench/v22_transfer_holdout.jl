"""Diagnostic five-fold removal by complete command.

Remove the held command from every sibling panel *before* even learning
the first shapes. A missing chart is a missing answer in the report.
"""
module TransferHoldout
include("v22_transfer_scope.jl")
const S=TransferScopeTrials
const T=S.T
const G=S.G

bucket(order,c,n)=mod(searchsortedfirst(order,c)-1,n)+1
command(c)=Tuple(Int.(c))

function train(panels,n)
    order=sort!(unique(G.Command[command(a["command"]) for p in panels for a in p["arms"]]))
    length(order)>=n>1 || error("Invalid number of disjoint groups")
    phases=NamedTuple[]
    for k in 1:n
        kept=[Dict("frame"=>p["frame"],
            "arms"=>filter(a->bucket(order,command(a["command"]),n)!=k,p["arms"])) for p in panels]
        active=findall(p->!isempty(p["arms"]),kept)
        models,rules=S.learn(kept[active])
        push!(phases,(;k,active,training=T.semantic_hash(kept[active]),models,rules))
    end
    order,phases
end

function predict(order,phases,request,n)
    answers=NamedTuple[]
    for p in phases
        fold=copy(request)
        fold["commands"]=filter(c->bucket(order,command(c),n)==p.k,request["commands"])
        claims=S.predict(p.models,p.rules,fold)
        models=T.semantic_hash.(p.models)
        push!(answers,(;p.k,p.active,p.training,models,p.rules,claims,commands=fold["commands"]))
    end
    answers
end

function run(training_path,request_path,output)
    ispath(output) && error("Refusing to overwrite previous results")
    training=T.content_hash_file(training_path)
    n=5
    backend=S.N.contract()
    order,phases=S.N.with_backend(backend) do
        train(T.parse_json(read(training_path,String)),n)
    end
    training==T.content_hash_file(training_path) || error("Historical observations changed")
    application=T.content_hash_file(request_path)
    request=T.parse_json(read(request_path,String))
    answers=predict(order,phases,request,n)
    application==T.content_hash_file(request_path) || error("Request changed during binding")
    T.atomic_json(output,(;training,application,n,answers,backend))
end
if abspath(PROGRAM_FILE)==@__FILE__
    run(ARGS...)
end
end
