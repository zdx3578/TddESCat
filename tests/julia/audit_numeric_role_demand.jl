# Replay ordered rows on the same public dispatch with the old and demand-driven
# generators. The archived input, language and remaining grammar work are fixed.
# No future trial, candidate order, or invented observation is used.
include("audit_numeric_reads.jl")
module NumericDemandAudit
using TddESCat
import ..NumericReadsAudit
const T=TddESCat

function build(source,demand)
    f=T.ScalarFrontier()
    merge!(f.role_language,source.role_language)
    Base.ScopedValues.with(T.NUMERIC_RELEVANCE=>true,T.NUMERIC_GUARD_COVER=>true,
                           T.NUMERIC_ROLE_DEMAND=>demand) do
        for event in source.order
            r=source.rows[event]
            T.observe_numeric!(f,event,r.before,r.after,r.state;capacity=r.capacity,
                reads=r.reads,phase=r.phase,guard_input=get(r,:guard_input,nothing))
            T.advance_numeric!(f,1)
        end
        T.advance_numeric!(f,max(0,Int(source.grammar_cursor-f.grammar_cursor)))
    end
    @assert f.rows==source.rows && f.order==source.order && Set(f.slots)==Set(source.slots)
    @assert f.grammar_cursor==source.grammar_cursor
    return f
end

readings(images)=sort!(unique([(i.value,string(i.applicable)) for i in images]);by=repr)

function check(port)
    original=readings(port.images)
    sampled=map((false,true)) do demand
        stats=@timed build(port.f,demand)
        f=stats.value
        images=Base.ScopedValues.with(T.NUMERIC_ROLE_DEMAND=>demand) do
            T.numeric_images(f,port.state,port.input;instance=port.instance,upper=port.binding.capacity)
        end
        @assert images==NumericReadsAudit.reference(f,port.state,port.input;instance=port.instance,upper=port.binding.capacity)
        (;terms=length(f.terms),claims=length(f.claims),images=length(images),values=readings(images),
          stats.time,stats.bytes,stats.compile_time)
    end
    old,new=sampled
    return (;port.binding.channel,port.input,original,old,new,same=old.values==new.values,
            same_as_capture=original==new.values)
end

function study(public,output,steps)
    ispath(output) && error("Output exists")
    store=T.RunStore(public)
    rows=NamedTuple[]
    i=0
    for (;event) in T.recover_run(store;read_only=true)
        iszero(event["action"]["id"]) && continue
        i+=1
        i in steps || continue
        batch=NumericReadsAudit.load_inputs(store,event)
        ports=[check(p) for p in batch.ports if startswith(p.binding.channel,"count-")]
        totals(k)=(terms=sum(p->p[k].terms,ports;init=0),claims=sum(p->p[k].claims,ports;init=0),
                   images=sum(p->p[k].images,ports;init=0))
        row=(;step=i,batch.manifest,ports,old=totals(:old),new=totals(:new),
             same=count(p->p.same,ports),same_as_capture=count(p->p.same_as_capture,ports))
        println(T.JSON.json((;step=i,n=length(ports),row.old,row.new,row.same,row.same_as_capture)))
        flush(stdout)
        push!(rows,row)
    end
    @assert sort!(unique(steps))==[r.step for r in rows]
    T.atomic_json(output,(;rows,julia=string(VERSION),script=T.content_hash_file(@__FILE__)))
    @assert all(r->r.same==r.same_as_capture==length(r.ports),rows)
end
end

if abspath(PROGRAM_FILE)==@__FILE__
    length(ARGS)>2 || error("Expected public directory, output and ordinary steps")
    NumericDemandAudit.study(ARGS[1],ARGS[2],parse.(Int,ARGS[3:end]))
end
