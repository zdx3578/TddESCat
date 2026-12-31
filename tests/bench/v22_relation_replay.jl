# Run on the public permission tables from papers 11 and 13. The solver has
# no access to a reference program. An entire game is a single source root.
using TddESCat, Test
const T=TddESCat
const N=T.NativeActionCategory
function table(rows,roles)
    n,m=length(rows),length(roles)
    @assert n*m>0
    bits=BitVector(r in row for r in roles for row in rows)
    view=(;phase="receipt",complete=true,domain=(n,m),headers=[3],roles=[1],inputs=[bits])
    # Independently try the actual roles, with no set/equality labels.
    judge=Bool[!any(r->all(row->r in row,rows),roles)]
    T.relation_example(view,0,judge)
end

function learn(game,samples)
    work=T.joint_workspace(T.OnlineKnowledge())
    notes=NamedTuple[(;at=i,roots=[game],sample) for (i,sample) in pairs(samples)]
    function discover(slice)
        snap=(;prefix=game,anchor="open",at=length(slice),generation=0,phase=:after,menu=(),
            build="reference",catalog="relation",permissions=[game],protection=())
        q=T.RelationEditUse(game,"prefix/$(length(slice))",slice;binary=false)
        T.advance_search!(work,snap,q)
    end
    # Tie break only the first provisional program. Retain every possible
    # correction. The holdout is still sealed when a rewrite is chosen.
    old=first(discover(notes[1:1]).programs)
    proof=discover(notes)
    @assert proof.state=="complete"
    (;parent=game,old,training=notes,issued=length(notes)+1,proof)
end

function certify(source,game,samples)
    length(source.proof.programs)==1 || return nothing
    replacement=only(source.proof.programs)
    settled=source.issued+1
    holdout=(;at=settled,roots=[game],sample=first(samples))
    r=(;source.parent,source.old,source.training,source.issued,replacement,settled,holdout)
    T.relation_witness(r)==:observed || return nothing
    all(t->T.execute_relation(replacement,t.view,0)==t.truth,samples) ? r : nothing
end

function challenges(path)
    # Parse just the independent tables, ignoring the preceding definition.
    row=only(filter(s->startswith(s,"RelationsToCheck:="),readlines(joinpath(path,"relations.g"))))
    tests=T.parse_json(chop(split(row,":=")[2];tail=2))
    map(tests) do (masks,expected)
        roles=collect(1:ndigits(maximum(masks);base=2))
        rows=[[i for i in roles if isodd(mask>>(i-1))] for mask in masks]
        c=table(rows,roles)
        @assert only(c.truth)==expected
        c
    end
end

function run(path)
    requests,observations=T.parse_json(read(joinpath(path,"frozen.json"),String))
    games=unique(String[o["game"] for o in observations])
    data=Dict(g=>NamedTuple[] for g in games)
    for o in observations, j in 1:3
        rows=first(requests[o["base"]+j])
        isempty(rows) && continue
        sets=last.(rows)
        # Permute the carrier and the history without changing the obligation.
        ids=sort!(unique!(Int[v for a in sets for v in a]);rev=isodd(o["step"]))
        push!(data[o["game"]],table(reverse(sets),ids))
    end
    sources=[learn(g,data[g]) for g in games]
    detail=NamedTuple[]
    transfer=NamedTuple[]
    for (k,g) in pairs(games)
        # Fixed rotation: other games supply two training and two later
        # validation blocks. Abstentions remain in the denominator.
        # Prefer two prior counterexamples whose observations actually
        # distinguish one program. Never use the target as a training root.
        parts=filter(!=(k),eachindex(games))
        qualified(i)=let src=sources[i]
            length(src.proof.programs)==1 &&
                any(t->T.execute_relation(src.old,t.view,0)!=t.truth,data[games[i]])
        end
        sort!(parts;by=i->!qualified(i))
        parent=sources[parts[5]]
        pair=map(1:2) do i
            held=games[parts[i+2]]
            certify(sources[parts[i]],held,data[held])
        end
        row=(;game=g,examples=length(data[g]),alternatives=length(sources[k].proof.programs))
        if any(isnothing,pair)
            push!(detail,(;row...,state="unsupported"))
            continue
        end
        rule=T.induce_relation_editor(pair...)
        if rule.status!=:generated
            push!(detail,(;row...,state=String(rule.status)))
            continue
        end
        # Rebind against a foreign parent. Do not read test truth until
        # the child graph has been frozen.
        trial=T.materialize_editor(rule,first(data[g]).view,parent.old;
            at=rule.through+1,roots=[parent.parent,g],parent=parent.parent)
        if trial.status!=:generated
            push!(detail,(;row...,state=String(trial.status)))
            continue
        end
        push!(transfer,trial)
        correct=count(t->T.execute_relation(trial.graph,t.view,0)==t.truth,data[g])
        old=count(t->T.execute_relation(parent.old,t.view,0)==t.truth,data[g])
        push!(detail,(;row...,state="generated",old,correct,rule.definition))
    end
    println(T.JSON.json(detail))
    @test !isempty(transfer)
    isempty(transfer) && return
    # No assertion of novelty. This is reconstruction of a known verifier.
    tests=challenges(path)
    @test length(tests)==5599
    for graph in unique([t.graph for t in transfer])
        adapters=T.relation_adapters([3],0)
        errors=count(t->T.execute_relation(graph,t.view,0;adapters)!=t.truth,tests)
        println(T.JSON.json((;graph,checks=length(tests),errors)))
        @test errors==0
    end
end
N.with_backend(N.contract()) do
    @testset "跨来源构造与保留强算法的独立复算" begin
        run(only(ARGS))
    end
end
