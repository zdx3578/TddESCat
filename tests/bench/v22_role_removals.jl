"""Rebuild a precommitted role on paid historical subsets, without any answers from the held branch."""
module RoleRemovals
include("v22_partial_roles.jl")
const P=PartialRoleTrials
const H=P.H
const S=P.S
const G=P.G
const T=P.T

typed(c)=(H.command(c["command"]),G.Point[Tuple(Int.(m)) for m in c["members"]])
function first_use(planned,control)
    old=Set(typed(c) for c in control["claims"])
    rules=Dict(r["id"]=>r for r in planned["rules"])
    uses=[c for c in planned["claims"] if !isnothing(c["after"]) && typed(c) ∉ old &&
        rules[c["rule"]]["proof"]["status"]=="narrowed"]
    isempty(uses) && return nothing
    c=minimum(typed,uses)
    use=only(r for r in uses if typed(r)==c)
    rule=rules[use["rule"]]
    shape=[q[1:2] for q in rule["shape"]]
    region=only(s for s in planned["sections"] if s["geometry"]==shape && rule["key"] in s["keys"])
    proof=rule["proof"]
    sources=String[proof["events"][i] for i in use["support"]]
    (;region,proof,sources,claim=use)
end

function seeds(region,training,names)
    commands=[Dict(H.command(a["command"])=>name for (a,name) in zip(p["arms"],ids)) for (p,ids) in zip(training,names)]
    result=Set{String}()
    for (i,q) in region["active"]
        a,x,y=region["keys"][i]
        j,u,v=region["origins"][q]
        push!(result,commands[j][(a,u+x,v+y)])
    end
    result
end

function release(training,names,events)
    matched=Set{String}()
    kept=Dict{String,Any}[]
    for (p,ids) in zip(training,names)
        arms=Any[]
        for (a,e) in zip(p["arms"],ids)
            e in events ? push!(matched,e) : push!(arms,a)
        end
        isempty(arms) || push!(kept,Dict("frame"=>p["frame"],"arms"=>arms))
    end
    !isempty(matched) && matched==events || error("Missing withdrawn arm")
    kept
end

function revised(rest,request,previous,events,builder)
    isempty(rest) && return NamedTuple[]
    # Recompose the classes from all remaining observations. Only evaluate
    # role bindings that can land on the requested ordered members.
    u,v=first(previous.members)
    a,x,y=previous.command
    shape=G.Guard[(i-u,j-v,request["frame"][j+1][i+1]) for (i,j) in previous.members]
    binding=(;shape,key=(a,x-u,y-v))
    models,rules=builder(rest;binding)
    all(m->isdisjoint(m.events,events),models) || error("Withdrawn evidence retained")
    proofs=Dict(r.id=>r.proof for r in rules)
    output=NamedTuple[]
    for c in S.predict(models,rules,request;binding)
        (c.command,c.members)==(previous.command,previous.members) || continue
        sources=String[proofs[c.rule].events[i] for i in c.support]
        application=T.semantic_hash((request["frame"],request["menu"]))
        push!(output,(;application,c.command,c.members,c.after,sources))
    end
    output
end

function challenge(training,query,planned,control)
    T.semantic_hash(training)==planned["training"]==control["training"] &&
        query["commands"]==planned["commands"]==control["commands"] || error("Different binding")
    sample=first_use(planned,control)
    isnothing(sample) && return nothing
    (;claim,proof,sources,region)=sample
    names=map(training) do p
        before=T.semantic_hash(p["frame"])
        [T.semantic_hash((before,a)) for a in p["arms"]]
    end
    allunique(reduce(vcat,names)) || error("Repeated intervention")
    command,members=typed(claim)
    application=T.semantic_hash((query["frame"],query["menu"]))
    previous=(;application,command,members,sources)
    mask=(;single=Set([first(sources)]),support=Set(sources),condition=Set(String.(proof["events"])),
        activated=seeds(region,training,names))
    # Only the original command is reapplied. Every retained training arm
    # is still available when deriving the new member groups and guards.
    request=merge(query,Dict("commands"=>[claim["command"]]))
    checks=map(mask) do events
        rest=release(training,names,events)
        candidates=revised(rest,request,previous,events,P.learn)
        baseline=revised(rest,request,previous,events,S.learn)
        result=G.rebind_transfer(previous,[candidates;baseline],events)
        (;events=sort!(collect(events)),training=T.semantic_hash(rest),result)
    end
    (;command,members,checks)
end

function verify(panels,request,source,control)
    n=Int(source["n"])
    n==control["n"]==5 && length(source["answers"])==2 || error("Invalid removal groups")
    map(source["answers"]) do group
        hashed=group["hashed"]
        plans=group["plans"]
        ordinary=hashed ? source["control"] : control["answers"]
        length(plans)==length(ordinary)==n || error("Missing signed fold")
        order=sort!(unique([H.stamp(H.command(a["command"]),hashed) for p in panels for a in p["arms"]]))
        folds=map(1:n) do k
            keep(c)=H.bucket(order,H.command(c),n,hashed)!=k
            available=[Dict("frame"=>p["frame"],"arms"=>filter(a->keep(a["command"]),p["arms"])) for p in panels]
            active=findall(p->!isempty(p["arms"]),available)
            query=merge(request,Dict("commands"=>filter(!keep,request["commands"])))
            current,prior=plans[k],ordinary[k]
            current["k"]==prior["k"]==k && current["active"]==prior["active"]==active || error("Changed fold")
            (;k,removed=challenge(available[active],query,current,prior))
        end
        (;hashed,folds)
    end
end

function run(input,target,partial,baseline,output)
    !ispath(output) || error("Reusing a previous removal")
    files=(input,target,partial,baseline)
    seals=T.content_hash_file.(files)
    panels,request,source,control=map(f->T.parse_json(read(f,String)),files)
    backend=S.N.contract()
    for o in (source,control)
        o["training"]==seals[1] && o["application"]==seals[2] || error("Wrong sources")
        T.semantic_hash(o["backend"])==T.semantic_hash(backend) || error("Different role compiler")
    end
    groups=S.N.with_backend(backend) do
        verify(panels,request,source,control)
    end
    T.content_hash_file.(files)==seals || error("Changed intervention panel")
    T.atomic_json(output,(;seals,groups,backend))
end
if abspath(PROGRAM_FILE)==@__FILE__
    run(ARGS...)
end
end
