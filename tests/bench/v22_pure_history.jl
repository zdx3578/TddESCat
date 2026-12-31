# Rebuild each input from public adjacent frames. The independent injected
# initial value probes legal replay, not a command in the game.
module PureHistory
using TddESCat,SHA
const T=TddESCat
const P=T.PurePrograms
const A=T.AdjacentEffects
const N=T.NativeActionCategory
const ADAPTERS=T.relation_adapters([3],2)
const EXPECTED="1e6c1e8c0e6f226fe06a1e419b794a348cdfe6531f58a644b441dc26d01dbc05"

const SOURCES=("RelationEditors.jl","PurePrograms.jl","PureEvaluation.jl","PureProduct.jl","PureContracts.jl")
const BUILD=T.semantic_hash([bytes2hex(sha256(read(joinpath(dirname(pathof(T)),name)))) for name in SOURCES])

function read_case(f,epoch)
    game,tick,action,x,y,level,n=Int.(ltoh.(read!(f,Vector{Int32}(undef,7))))
    n>1 && 1<=action<=6 || error("Invalid continuous observation")
    data=[permutedims(read!(f,Matrix{UInt8}(undef,64,64))) for _ in 1:n]
    initial=first(data)
    event=string(game,"/",tick)
    cmd=(action,x,y)
    delta=A.action_frame_diff(event,string(game,"/",tick-1),cmd,initial,data[2:end];
        progress=(level,level))
    A.replay(delta;visit=(i,image)->image==data[i+1] || error("Window mismatch"))==last(data) ||
        error("Endpoint mismatch")
    supply=initial .⊻ UInt8(1)
    allowed=trues(size(initial))
    flags=trues(n-1,length(initial))
    for (phase,edits) in pairs(delta.windows)
        flags[phase,:].=vec(data[phase].==data[phase+1])
        for (col,row,old,new) in edits
            site=CartesianIndex(row+1,col+1)
            allowed[site] &= supply[site]==old
            supply[site]=new
        end
    end
    view=(;domain=size(flags),phase="receipt",complete=true,headers=[3],roles=[game],inputs=[vec(flags)])
    sample=T.relation_example(view,2,vec(allowed))
    origin=T.semantic_hash((game,cmd,T.content_hash(vec(initial))))
    item=(;at=2epoch,roots=[origin],sample)
    (;game,tick,event,cmd,origin,item,sample)
end

function learn(samples)
    cursor=T.relation_search(samples;binary=false)
    result=T.advance_relation!(cursor,samples;binary=false)
    while result.state=="pending"
        result=T.advance_relation!(cursor,samples;binary=false)
    end
    result.state=="complete" || error("Unfinished finite search")
    only(result.programs)
end

function compare(graph,s)
    value=T.execute_relation(graph,s.view,s.output;adapters=ADAPTERS)
    count(value .!= s.truth)
end

function run(path,out)
    open(f->bytes2hex(sha256(f)),path)==EXPECTED || error("Unbound public input")
    seeds=Dict{Int,NamedTuple}()
    failed=Dict{Int,NamedTuple}()
    parents=Dict{Int,NamedTuple}()
    teachers=NamedTuple[]
    rule=nothing
    weak=strong=nothing
    epoch=0
    seen=Set{String}()
    timings=NTuple{3,Int}[]
    open(out,"w") do sink
        open(path) do f
            while !eof(f)
                epoch+=1
                (;game,tick,event,cmd,origin,item,sample)=read_case(f,epoch)
                view=sample.view
                fresh=origin ∉ seen
                push!(seen,origin)
                # A new parent must rediscover its own provisional program.
                ready=haskey(seeds,game)
                if !ready && view.domain[1]==1 && !allequal(sample.truth)
                    provisional=learn([sample])
                    seeds[game]=(;item,provisional)
                    if isnothing(weak)
                        weak=provisional
                        checked=P.repair([sample],"agreement")
                        checked.status=="closed" || error("Unverified repair")
                        strong=last(checked.history).graph
                        first(checked.history).graph==weak || error("Changed seed")
                    end
                end
                isnothing(weak) && error("Missing initial public witness")
                wrong=compare(weak,sample)
                fixed=compare(strong,sample)
                fixed==0 || error("Claimed closure failed on public evidence")
                call=nothing
                if ready && !isnothing(rule) && string(game) ∉ rule.parents && fresh
                    original=seeds[game].provisional
                    binding=(;at=2epoch-1,parent=string(game),roots=[origin])
                    function transfer(checked,invalid=String[])
                        started=time_ns()
                        demand=checked ? P.demand(view,"agreement";binding...,build=BUILD) : nothing
                        result=T.materialize_editor(rule,view,original;binding...,invalid,demand)
                        (result,Int(time_ns()-started))
                    end
                    if isodd(epoch)
                        basic,basic_time=transfer(false)
                        proposed,checked_time=transfer(true)
                    else
                        proposed,checked_time=transfer(true)
                        basic,basic_time=transfer(false)
                    end
                    basic.status==proposed.status==:generated && basic.graph==proposed.graph==strong &&
                        !proposed.authority && proposed.audit.before.status==:refuted &&
                        proposed.audit.after.status==:proved && basic.value==proposed.value==sample.truth ||
                        error("Invalid reinstantiation")
                    gone,revoke_time=transfer(true,[first(rule.roots)])
                    gone.status==:withdrawn || error("Incomplete withdrawal")
                    push!(timings,(basic_time,checked_time,revoke_time))
                    call=(;rule=rule.id,base=compare(original,sample),acceptance=proposed.audit.id,
                        output=T.content_hash(UInt8.(proposed.value)))
                end
                publication=nothing
                if ready && fresh && isnothing(rule) && !haskey(parents,game)
                    seed=seeds[game]
                    if !haskey(failed,game) && compare(seed.provisional,sample)>0
                        # Natural, concrete counterexample only. The new
                        # truth can first be used on a later receipt.
                        repaired=learn([seed.item.sample,sample])
                        repaired==strong || error("Natural and generated corrections disagree")
                        failed[game]=(;item,repaired)
                    elseif haskey(failed,game)
                        bad=failed[game]
                        record=(;training=[seed.item,bad.item],holdout=item,issued=2epoch-1,
                            settled=2epoch,old=seed.provisional,replacement=bad.repaired,parent=string(game))
                        T.relation_witness(record)==:observed || error("No independent correction")
                        parents[game]=record
                        push!(teachers,record)
                        if length(teachers)==2
                            rule=T.induce_relation_editor(teachers...)
                            rule.status==:generated || error("Failed to generalize correction")
                            publication=(;rule.id,rule.roots,rule.parents,rule.through,weak,strong)
                        end
                    end
                end
                println(sink,T.JSON.json((;event,origin,cmd,epoch,fresh,layers=view.domain[1],
                    wrong,fixed,ready,call,publication)))
            end
        end
    end
    epoch==6954 && !isnothing(rule) || error("Incomplete history")
    warm=[sum(t->t[i],Iterators.drop(timings,1)) for i in 1:3]
    println((;epoch,parents=length(seeds),unique=length(seen),rule.id,build=BUILD,
        n=length(timings),cold=first(timings),warm))
end
N.with_backend(N.contract()) do
    run(ARGS...)
end
end
