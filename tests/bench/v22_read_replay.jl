# Compare only the read-search kernel on already priced, identical questions.
# A full trace must match both independent hashes before any timing is taken.
using TddESCat, Statistics
const T=TddESCat

function read_program(program)
    nodes=NamedTuple[T.generation_node(r["op"],r["sort"],r["args"],r["value"]) for r in program["nodes"]]
    return (;version=program["version"],nodes,definition=program["definition"])
end

function load_panel(source;identified=false)
    rows=T.read_json(source)
    length(rows)>0 || error("Empty read panel")
    items=NamedTuple[]
    seen=Set()
    for entry in rows
        key=(entry["game"],entry["event"],entry["position"])
        key in seen && error("Repeated read use")
        push!(seen,key)
        parent=T.generation_rules(read_program(entry["parent"]))
        program=read_program(entry["child"])
        child=T.generation_rules(program)
        length(child)==length(parent)+1 && child[1:end-1]==parent || error("Not an immediate child")
        for round in entry["rounds"]
            raw=round["q"]
            q=(;rows=[Int[r...] for r in raw["rows"]],costs=Int[raw["costs"]...],
               resources=[Int[r...] for r in raw["resources"]],prices=Int[raw["prices"]...])
            T.semantic_hash(q)==round["question"] || error("Changed read problem")
            input=T.read_generation_inputs(q)
            parent_limit=round["parent_limit"]
            child_limit=round["child_limit"]
            a=T.run_read_generator(q,input,parent,parent_limit,true)
            b=T.run_read_generator(q,input,child,child_limit,true)
            T.semantic_hash(a)==round["parent"] && T.semantic_hash(b)==round["child"] ||
                error("Changed read result for $key")
            a.status==b.status=="solved" && a.selected==b.selected || error("Changed selection")
            if !entry["trace"]
                for (rules,limit,expected) in ((parent,parent_limit,a),(child,child_limit,b))
                    result=T.run_read_generator(q,input,rules,limit,false)
                    result==merge(expected,(;forks=NamedTuple[])) || error("Changed non-recording run")
                end
            end
            row=(;q,input,parent,child,parent_limit,child_limit,trace=entry["trace"],game=entry["game"])
            if identified
                row=merge(row,(;event=(entry["game"],entry["event"]),position=entry["position"],program))
            end
            push!(items,row)
        end
    end
    return items,length(seen)
end

function run_arm(items,edited)
    states=extensions=probes=reads=0
    for r in items
        t=edited ? T.run_read_generator(r.q,r.input,r.child,r.child_limit,r.trace) :
                   T.run_read_generator(r.q,r.input,r.parent,r.parent_limit,r.trace)
        t.status=="solved" || error("Lost a read result")
        states+=t.states
        extensions+=t.created-t.removed
        probes+=t.probes
        reads+=t.reads
    end
    return (;states,extensions,probes,reads)
end

function measure(items)
    parent=run_arm(items,false)
    child=run_arm(items,true)
    rows=NamedTuple[]
    for i in 1:10
        for edited in (isodd(i) ? (false,true) : (true,false))
            GC.gc(false)
            m=@timed run_arm(items,edited)
            m.value==(edited ? child : parent) || error("Unstable read work")
            push!(rows,(;i,edited,m.time,m.bytes,m.gctime,m.compile_time))
        end
    end
    summaries=map((false,true)) do edited
        runs=filter(r->r.edited==edited,rows)
        (;edited,median_seconds=median(r.time for r in runs),
          median_bytes=median(r.bytes for r in runs))
    end
    return (;rounds=length(items),parent,child,summaries,rows)
end

function main(source,out)
    ispath(out) && error("Existing comparison")
    items,uses=load_panel(source)
    @show uses length(items)
    flush(stdout)
    total=measure(items)
    @show total.parent total.child total.summaries
    per_game=Dict(g=>measure(filter(r->r.game==g,items)) for g in sort!(unique(r.game for r in items)))
    T.atomic_json(out,(;input=T.content_hash(read(source)),uses,total,per_game))
end
abspath(PROGRAM_FILE)==abspath(@__FILE__) && main(ARGS...)
