# An additional read-only pair of scalar queries on observed membership
# bindings. These calls did not occur in the original live decisions.
include("../julia/audit_partial_public_queries.jl")

function sampled_profiles(path)
    selected=Dict{String,NamedTuple}()
    for line in eachline(joinpath(path,"learning","execution.jsonl"))
        occursin("\"member_activity\"",line) || continue
        for row in T.parse_json(line)["member_activity"]
            row["kind"]=="comparison" || continue
            input=row["input"]
            d=parse(Int,last(first(input["rights"]),1))
            scope=Tuple(input["scope"])
            scope[2]==input["event"] || error("Different source")
            key=T.canonical_bytes((scope,d))
            item=(;scope,d,group=input["group"],order=input["order"],who=input["target"])
            get!(selected,key,item)==item || error("Aliased component")
        end
    end
    out=sort!(collect(values(selected));by=r->(r.order,r.d,r.scope))
    isempty(out) && error("No original member queries")
    return out
end

function card_profile(frame,r)
    support=only(filter(s->"color-support-"*T.semantic_hash(sort(s))==r.scope[4],
        T.color_components(frame,r.d).groups))
    binding=T.MotionBinding(support,T.anchor(support))
    context=T.observed_relation_context(frame,binding,r.scope[2])
    Tuple(T.scope_identity(context.context.scope))==r.scope && context.subjects[r.d]==r.who ||
        error("Scope was not reproduced")
    counts=T.observed_neighbor_counts(context,r.d)
    return (;r...,context,counts)
end

function exercise_profiles(path)
    game=pinned_source(path)
    selected=sampled_profiles(path)
    last=Dict{Int,NamedTuple}()
    charges=Dict{String,Int}()
    records=NamedTuple[]
    at=1
    method=nothing
    each_receipt(path,typemax(Int)) do receipt
        e=receipt.event
        while at<=length(selected) && selected[at].order==e["sequence"]
            input=selected[at]
            at+=1
            input.scope[2]==e["event_id"] || error("Wrong binding order")
            check=T.read_json(joinpath(path,"checks",e["command_ref"]*".json"))
            check["repeat_confirmation"]["group"]==input.group || error("Changed source group")
            d=input.d
            cur=card_profile(Base.last(receipt.observation.frames),input)
            prior=get(last,d,nothing)
            last[d]=cur
            (isnothing(prior) || prior.group==cur.group || prior.order>=cur.order) && continue
            # Use adjacent distinct profiles as operands. No label, event
            # outcome or success criterion selects an anchor.
            for j in eachindex(cur.counts)
                k,n=cur.counts[j],prior.counts[j]
                measured=(k>0,k==n)
                kind=n!=1 ? "different_lower" : allequal(measured) ? "common" : "conflict"
                charges[kind]=get(charges,kind,0)+1
                kind=="different_lower" && continue
                kind=="common" && isnothing(method) && continue
                read(r)=T.cardinality_support(r.context,T.cardinality_operand(r.context,d,j-1))
                pair=T.cardinality_pair(read(cur),read(prior),"distinct_count",measured)
                build=nothing
                if isnothing(method)
                    proposal=@timed T.propose_cardinality_request(pair)
                    method=proposal.value
                    method.status===:candidate || error("Missing request proof")
                    build=(;method.method,method.rejected,method.failures,method.cells,method.states,method.search,
                        ns=T.compression_ns(proposal),proposal.bytes)
                end
                time=@timed T.verify_cardinality_request(method.binding,pair)
                cut=kind=="conflict" ? T.check_cardinality_withdrawal(method.binding,pair.source) : nothing
                push!(records,(;pair,build,uses=time.value,ns=T.compression_ns(time),time.bytes,cut))
            end
        end
    end
    at==length(selected)+1 || error("Unbound comparison inputs")
    return (;version=T.CARDINALITY_REQUEST_VERSION,game,selected,charges,records)
end

if abspath(PROGRAM_FILE)==abspath(@__FILE__)
    source,out=ARGS
    ispath(out) && error("Comparison output exists")
    work=@timed exercise_profiles(source)
    data=work.value
    T.atomic_json(out,(;data...,ns=T.compression_ns(work),work.bytes))
    println((;data.game,bindings=length(data.selected),data.charges,probes=length(data.records)))
end
