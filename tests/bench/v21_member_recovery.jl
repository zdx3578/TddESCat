# Read only the graphs needed for a real pre-settlement interruption.
# No call below writes the original store or dispatches a command.
using TddESCat
const M=TddESCat

function projected_membership(store,m)
    graph=m["graph"]
    blocks=Dict{Tuple{String,Bool},Vector{UInt8}}()
    width=graph["page_size"]
    pages=Dict{Int,Vector{Any}}()
    isref(x)=x isa AbstractVector && length(x)==2 && first(x)=="ref" && last(x) isa Int
    function node(r)
        isref(r) && 1<=r[2]<=graph["nodes"] || error("Unknown projection source")
        p,i=divrem(r[2]-1,width)
        page=get!(pages,p) do
            M.read_cognitive_page(store,graph["pages"][p+1];blocks)
        end
        return page[i+1]
    end
    types=M.parse_json(String(M.read_blob(store,graph["types"])))
    function field(r,name)
        row=node(r)
        if first(row)=="named"
            names=isref(row[2]) ? last.(node(row[2])[2]) : row[2]
            return row[3][only(findall(==(name),names))]
        elseif first(row)=="struct"
            t=M.restore_type(types[row[2]])
            return row[3][only(findall(==(Symbol(name)),fieldnames(t)))]
        elseif first(row)=="dependency_index" && name=="invalid"
            return row[3]
        end
        error("Not a journal owner: $name")
    end
    state=field(field(graph["root"],"run"),"state")
    member=field(state,"membership")
    groups=field(field(state,"confirmations"),"seen")
    invalid=field(field(field(state,"knowledge"),"dependencies"),"invalid")
    slots=Dict{Int,Int}()
    rows=Any[]
    function remap(x)
        if isref(x)
            if !haskey(slots,x[2])
                push!(rows,nothing)
                k=slots[x[2]]=length(rows)
                rows[k]=remap(node(x))
            end
            return Any["ref",slots[x[2]]]
        end
        return x isa AbstractVector ? map(remap,x) : x
    end
    push!(rows,Any["tuple",Any[]])
    append!(rows[1][2],remap.((member,groups,invalid)))
    wire=Dict("schema_version"=>1,"types"=>types,"nodes"=>rows,"root"=>Any["ref",1])
    membership,seen,withdrawn=M.unpack_cognition(wire;store)
    return (;membership,confirmations=(;seen),knowledge=(;dependencies=(;invalid=withdrawn,))),length(pages)
end

function recovery_test(public)
    store=M.RunStore(public)
    start=M.read_json(joinpath(public,"learning","cognitive-current.json"))["manifest"]
    chain=String[]
    x=start
    while !isnothing(x)
        x in chain && error("Cyclic checkpoint")
        push!(chain,x)
        x=M.parse_json(String(M.read_blob(store,x)))["parent"]
    end
    calls=pages=stale=0
    loaded=Set{String}()
    previous=nothing
    for key in reverse(chain)
        m=M.parse_json(String(M.read_blob(store,key)))
        if m["changes"]["phase"]=="settled" && !isnothing(previous) && previous["event"]==m["event"] &&
                previous["changes"]["phase"]=="event_fit"
            state,count=projected_membership(store,previous)
            original,n=projected_membership(store,m)
            pages+=count+n
            event=M.read_json(joinpath(public,"events",m["event"]*".json"))
            event["response_blob"]==m["response"] && event["event_id"]==m["event"] &&
                event["event_id"] ∉ loaded || error("Wrong original")
            push!(loaded,event["event_id"])
            journal=state.membership
            !isempty(journal.active) && !haskey(journal.settled,m["event"]) || error("Unexpected paid event")
            epoch=M.CognitiveEpoch()
            owners=(;run=(;state,ticket=nothing))
            M.pack_cognition(owners;epoch)
            writes=Set([:intervention_closure])
            saved=Base.ScopedValues.with(M.INTERVENTION_WRITES=>writes) do
                M.close_member_command!(state,event)
                stable=M.stable_intervention_owners(owners,"settled",previous,event)
                M.pack_cognition(owners;epoch,stable_owners=stable)
            end
            wire=M.parse_json(M.JSON.json((;schema_version=1,epoch.nodes,epoch.types,saved.root)))
            restored=M.unpack_cognition(wire).run.state
            loaded_journal=restored.membership
            :membership in writes && isempty(loaded_journal.active) && isempty(loaded_journal.pending) &&
                loaded_journal.settled[m["event"]]==m["sequence"] && loaded_journal==journal ||
                error("Lost or inconsistent membership payment")
            old=original.membership
            stale+=old.settled!=journal.settled || !isempty(old.active)
            M.close_member_command!(restored,event)
            restored.membership==journal || error("Paid an event twice")
            calls+=1
            println((;calls,sequence=m["sequence"],pages,stale,seeds=length(loaded_journal.seed)))
            flush(stdout)
        end
        previous=m
    end
    calls>0 && M.read_json(joinpath(public,"learning","cognitive-current.json"))["manifest"]==start ||
        error("No stable recovery material")
    return (;start,calls,pages,stale)
end

abspath(PROGRAM_FILE)==abspath(@__FILE__) && println(recovery_test(only(ARGS)))
