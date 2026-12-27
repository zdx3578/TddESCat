# Usage: julia --project=julia/TddESCat tests/bench/v22_numeric_histories.jl PUBLIC STEP [REVISE_LARGEST_N]
# Read only the specified settled checkpoint. Digest the concrete program,
# guard and all event/verdict pairs of each numeric answer in iteration order.
using TddESCat, SHA
const T=TddESCat

function digest_table!(ctx,io,table)
    cell(s)=write(io,Int64(ncodeunits(s)),s)
    write(io,Int64(length(table)))
    observations=0
    for ((program,guard),claim) in table
        cell(string(program.code))
        write(io,Int64(length(program.ports)))
        foreach(cell,program.ports)
        write(io,Int64(length(guard)))
        for (k,v) in guard
            cell(k)
            write(io,Int64(v))
        end
        write(io,Int64(length(claim.answers)))
        for (k,v) in claim.answers
            cell(k)
            cell(string(v))
            observations+=1
        end
        position(io)>=262144 && SHA.update!(ctx,take!(io))
    end
    observations
end

function review(epoch)
    ctx=SHA.SHA2_256_CTX()
    io=IOBuffer()
    tables=answers=pairs=images=0
    for i in sort!(collect(epoch.live))
        table=epoch.by_slot[i]
        table isa T.ScalarClaimTable && epoch.nodes[i][1]=="scalar_claims" || continue
        write(io,Int64(i))
        tables+=1
        answers+=length(table)
        pairs+=digest_table!(ctx,io,table)
        stores=Base.IdSet()
        for row in values(table)
            m=row.answers
            push!(stores,m isa Dict ? m : m.entries)
        end
        images+=length(stores)
    end
    SHA.update!(ctx,take!(io))
    (;tables,answers,pairs,images,sha256=bytes2hex(SHA.digest!(ctx)))
end

# Simulated withdrawal/reinstatement under a frozen, recorded prefix.
# Keep original event ids, states, trial order, language and guard inputs.
function detach_ordinary(source)
    f=T.refit_numeric_frontier(source)
    for (key,claim) in f.claims
        m=claim.answers
        entries=m isa Dict ? m : m.entries
        f.claims[key]=merge(claim,(;answers=copy(entries)))
    end
    f
end

function revise(source)
    f=T.refit_numeric_frontier(source)
    e=last(f.order)
    r=f.rows[e]
    run=T.RefitSingletons(f)
    for outcome in (nothing,r.after)
        @assert T.observe_numeric!(f,e,r.before,outcome,r.state;capacity=r.capacity,
            reads=r.reads,phase=r.phase,guard_input=get(r,:guard_input,nothing),refit=run)
    end
    f
end

function equal_frontier(a,b)
    for name in fieldnames(T.ScalarFrontier)
        @assert isequal(getfield(a,name),getfield(b,name)) name
    end
    for (key,item) in a.claims
        @assert collect(item.answers)==collect(b.claims[key].answers)
    end
end

function compare_revisions(epoch,limit)
    eligible=sort!([i for i in epoch.live if let f=epoch.by_slot[i]
        f isa T.ScalarFrontier && !isempty(f.order) && !isnothing(f.rows[last(f.order)].after)
    end];by=i->(-length(epoch.by_slot[i].claims),i))
    ids=first(eligible,limit)
    @assert !isempty(ids)
    histories=[epoch.by_slot[i] for i in ids]
    reference=detach_ordinary.(histories)
    @show length(eligible) ids length.(getproperty.(histories,:claims))
    flush(stdout)
    Base.ScopedValues.with(T.NUMERIC_GUARD_COVER=>true,T.NUMERIC_RELEVANCE=>true,
            T.NUMERIC_ROLE_DEMAND=>true) do
        for trial in 0:4
            a,b=iseven(trial) ? (reference,histories) : (histories,reference)
            GC.gc(true)
            left=@timed revise.(a)
            GC.gc(true)
            right=@timed revise.(b)
            foreach(equal_frontier,left.value,right.value)
            foreach(equal_frontier,reference,histories)
            ordinary,shared=iseven(trial) ? (left,right) : (right,left)
            println("pair ",trial," ",ordinary.time," ",shared.time," ",ordinary.bytes," ",shared.bytes)
            flush(stdout)
        end
    end
end

function check(folder,step)
    journal=joinpath(folder,"learning","cognitive-journal")
    name=only(filter(d->endswith(d,"c"*lpad(step,9,"0")*"-settled.json"),readdir(journal)))
    store=T.RunStore(folder)
    digest=T.read_json(joinpath(journal,name))["manifest"]
    g=T.parse_json(String(T.read_blob(store,digest)))["graph"]
    @show step digest g["nodes"]
    flush(stdout)
    epoch=T.CognitiveEpoch(;page_nodes=g["page_size"])
    stats=@timed T.unpack_epoch_graph(store,g;epoch)
    GC.gc(true)
    @show stats.time stats.bytes Sys.maxrss() Base.gc_live_bytes() length(epoch.live)
    flush(stdout)
    if length(ARGS)==2
        @show review(epoch)
    else
        compare_revisions(epoch,parse(Int,ARGS[3]))
    end
    @assert haskey(stats.value,"run")
end
check(ARGS[1],parse(Int,ARGS[2]))
