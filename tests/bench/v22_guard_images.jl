# Usage: julia --project=julia/TddESCat tests/bench/v22_guard_images.jl PUBLIC STEP NEW_DIR [REPEATS]
# Use this same script in both trees. The original public archive is read only.
# Rebuild the guarded columns of the active frontiers from the saved base
# programs. Never assume that a pre-existing queue had finished evaluating.
using TddESCat, SHA
const T=TddESCat

function snapshot(folder,step)
    journal=joinpath(folder,"learning","cognitive-journal")
    name=only(filter(d->endswith(d,"c"*lpad(step,9,"0")*"-settled.json"),readdir(journal)))
    store=T.RunStore(folder)
    digest=T.read_json(joinpath(journal,name))["manifest"]
    data=T.parse_json(String(T.read_blob(store,digest)))
    @assert data["changes"]["phase"]=="settled" && data["event"]*"-settled.json"==name
    session=T.read_json(joinpath(folder,"learning","session.json"))
    run=T.unpack_epoch_graph(store,data["graph"])["run"]
    seen=Base.IdSet()
    active=T.ScalarFrontier[]
    for model in run.state.knowledge.active, effect in model.rule.effects
        f=effect.numeric
        (isnothing(f) || f in seen || isempty(f.terms)) && continue
        push!(seen,f)
        push!(active,f)
    end
    @assert !isempty(active)
    (;name,digest,session,active)
end

function base_frontier(f)
    g=T.ScalarFrontier()
    for field in (:rows,:order,:literals,:terms,:role_language,:slots)
        setfield!(g,field,getfield(f,field))
    end
    for term in f.terms
        key=(term,())
        g.claims[key]=f.claims[key]
    end
    g
end

function rebuild!(frontiers,refit)
    meters=Dict{String,Int}[]
    for f in frontiers
        trace=T.ExecutionTrace("","bench",ReentrantLock(),"","",0,0,Dict(),Dict())
        Base.ScopedValues.with(T.ACTIVE_EXECUTION=>trace) do
            batch=T.numeric_partition_batch()
            seeds=refit ? T.RefitSeedBatch(T.RefitSingletons(f)) : T.NumericSeedBatch()
            for term in f.terms
                T.seed_numeric_guards!(f,term;seeds,batch)
            end
        end
        push!(meters,trace.counters)
    end
    meters
end

function count_images(frontiers)
    guards=images=answers=covers=0
    for f in frontiers
        stores=Base.IdSet()
        handles=Base.IdSet()
        for ((_,guard),claim) in f.claims
            isempty(guard) && continue
            guards+=1
            a=claim.answers
            @assert a ∉ handles
            push!(handles,a)
            push!(stores,a isa T.NumericHistory ? a.entries : a)
            answers+=length(a)
            covers+=!isnothing(get(claim,:numeric_cover,nothing))
        end
        images+=length(stores)
    end
    (;tables=length(frontiers),terms=sum(f->length(f.terms),frontiers),guards,images,answers,covers,
     queued=sum(f->length(f.work),frontiers))
end

# Intervene only on a detached copy. Suppress a second outcome, introduce
# a conflicting observation, reopen, repair and consume the restored rule.
# This is a leave-one-row diagnostic, never a new online prediction.
function revise(packet,i)
    f=T.restore_scalar(T.parse_json(T.JSON.json(packet)))
    for key in f.work
        term,guard=key
        c=f.claims[key]
        T.valid_numeric_claim(f,c) || continue
        positives=[e for e in f.order if c.answers[e]==:positive]
        length(positives)>=2 || continue
        first_event,second_event=first(positives),last(positives)
        r,s=f.rows[first_event],f.rows[second_event]
        r.after==0 && r.capacity==0 && continue
        function rewrite!(owner,e,row,y)
            @assert T.observe_numeric!(owner,e,row.before,y,row.state;row.capacity,row.reads,row.phase,
                guard_input=get(row,:guard_input,nothing),refit=T.RefitSingletons(owner))
        end
        rewrite!(f,second_event,s,nothing)
        @assert f.claims[key].answers[second_event]===:unresolved
        @assert T.valid_numeric_claim(f,f.claims[key])
        rewrite!(f,first_event,r,r.after==0 ? 1 : r.after-1)
        @assert f.claims[key].answers[first_event]===:counterexample
        @assert !T.valid_numeric_claim(f,f.claims[key])
        revoked=T.scalar_checkpoint(f)
        reopened=T.restore_scalar(T.parse_json(T.JSON.json(revoked)))
        @assert !T.valid_numeric_claim(reopened,reopened.claims[key])
        rewrite!(reopened,first_event,r,r.after)
        @assert reopened.claims[key].answers[second_event]===:unresolved
        T.advance_numeric!(reopened,1)
        @assert any(k==key for (k,_) in T.numeric_claims(reopened,IdDict()))
        @assert T.scalar_guard(guard,s.state)==T.proven
        issued=T.scalar_value(term,s.before,s.state.slots)
        @assert issued==s.after
        repaired=T.scalar_checkpoint(reopened).scoped_digest
        rewrite!(reopened,second_event,s,s.after)
        @assert reopened.claims[key].answers[second_event]===:positive
        @assert f.claims[key].answers[first_event]===:counterexample
        return (;i,term=string(term.code),term.ports,guard,first_event,second_event,
            projected=string(issued),parent=packet.scoped_digest,conflict=revoked.scoped_digest,
            repaired,confirmed=T.scalar_checkpoint(reopened).scoped_digest)
    end
    nothing
end

function check_answer(output,i,term,guard,event,row,expected,observed,source)
    expected===observed && return
    T.atomic_json(joinpath(output,"first-error.json"),(;i,term=string(term.code),term.ports,
        guard,event,row.reads,source,expected,observed))
    error("Guard image disagrees with $source at table $i, event $event")
end

# Seal the rows, executable terms, claims, sources, order, queue and proofs.
# Additionally test each new answer against its raw measurement and preserve
# the concrete event/verdict iteration order in a second stream.
function verify(frontiers,origins,output;intervene=false)
    digests=String[]
    revisions=NamedTuple[]
    tables=NamedTuple[]
    ctx=SHA.SHA2_256_CTX()
    io=IOBuffer()
    old_partial=old_absent=old_complete=old_events=0
    for (i,(f,g)) in enumerate(zip(frontiers,origins))
        packet=T.scalar_checkpoint(f)
        push!(digests,packet.scoped_digest)
        if intervene && length(revisions)<8 && 32<=length(f.claims)<=1024 && length(f.order)>=3
            proof=revise(packet,i)
            isnothing(proof) || push!(revisions,proof)
        end
        cache=IdDict()
        qualified=0
        for ((term,guard),claim) in f.claims
            isempty(guard) && continue
            @assert length(claim.answers)==length(f.order)
            qualified+=T.valid_numeric_claim(f,claim,cache)
            for event in f.order
                r=f.rows[event]
                check_answer(output,i,term,guard,event,r,T.numeric_verdict(term,guard,r),
                    get(claim.answers,event,nothing),"source")
            end
            for (event,v) in claim.answers
                write(io,event,UInt8(0),String(v),UInt8(0))
            end
            write(io,UInt8(0))
            if position(io)>=262144
                SHA.update!(ctx,take!(io))
            end
            prior=get(g.claims,(term,guard),nothing)
            if isnothing(prior)
                old_absent+=1
            else
                for (event,v) in prior.answers
                    check_answer(output,i,term,guard,event,f.rows[event],v,get(claim.answers,event,nothing),"active")
                    old_events+=1
                end
                if length(prior.answers)<length(f.order)
                    old_partial+=1
                else
                    old_complete+=1
                end
            end
        end
        push!(tables,(;i,rows=length(f.order),terms=length(f.terms),guards=length(f.claims)-length(f.terms),
            packet.scoped_digest,qualified))
    end
    SHA.update!(ctx,take!(io))
    (;tables,revisions,checkpoints=bytes2hex(sha256(join(digests))),history=bytes2hex(SHA.digest!(ctx)),
     old_partial,old_absent,old_complete,old_events)
end

function measure(active,round,refit,output)
    items=base_frontier.(active)
    GC.gc(true)
    live_before=Base.gc_live_bytes()
    sample=@timed rebuild!(items,refit)
    GC.gc(true)
    heap_growth=Int(Base.gc_live_bytes())-Int(live_before)
    counts=count_images(items)
    trial=(;round,refit,sample.time,sample.gctime,sample.bytes,sample.compile_time,
           heap_growth,peak_bytes=Int(Sys.maxrss()),counts...)
    @show trial
    flush(stdout)
    return trial,sample.value,verify(items,active,output;intervene=round==0)
end

function compare(folder,step,output,repeats="4")
    rounds=parse(Int,repeats)
    @assert rounds>=1
    mkdir(output)
    (;name,digest,session,active)=snapshot(folder,step)
    identity=(;measurement=bytes2hex(sha256(read(joinpath(dirname(pathof(T)),"Measurement.jl")))),
        driver=bytes2hex(sha256(read(@__FILE__))),gap=T.NativeActionCategory.package_digest(),
        julia=string(VERSION),session=T.semantic_hash(session))
    @show name digest length(active) identity
    flush(stdout)
    T.NativeActionCategory.with_backend(T.NativeActionCategory.contract()) do
        T.with_session_learning(session,false) do
            @assert T.NUMERIC_GUARD_COVER[] && T.NUMERIC_RELEVANCE[] && T.NUMERIC_ROLE_DEMAND[]
            for round in 0:rounds
                for refit in (iseven(round) ? (false,true) : (true,false))
                    trial,meters,proof=measure(active,round,refit,output)
                    T.atomic_json(joinpath(output,"trial-$round-$refit.json"),(;name,digest,identity,trial,meters,proof))
                end
            end
        end
    end
end

compare(ARGS...)
