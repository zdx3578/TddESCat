"""Verify changed decompositions directly against every window of the
pinned historical corpus. Only this offline oracle expands continuations."""
module WholeExchange
using TddESCat, SHA
include("v22_whole_history.jl")
const T=TddESCat
const R=T.RecursiveWholes
const N=T.NativeActionCategory
const H=WholeHistory

function timings!(run,costs,name)
    t=time_ns()
    v=run()
    costs[name]=get(costs,name,UInt64(0))+(time_ns()-t)
    v
end

# Conservative cost comparison. Contexts are available in both forms.
# Preparation, certification, program synthesis and pixel checks are separate.
function compare!(costs,a,raw,oldsites,sites,i,j)
    function expanded(path)
        [any(k->raw[t][k] && all(p->p[k],path),eachindex(raw[t])) for t in eachindex(raw)]
    end
    function projected(r)
        [!iszero(a.boundaries[R.combine(a,r,t)]) for t in eachindex(raw)]
    end
    old=timings!(() -> expanded(oldsites),costs,"before_ns")
    current=timings!(() -> expanded(sites),costs,"replacement_ns")
    small=timings!(() -> projected(j),costs,"compact_ns")
    @assert current==old==small==projected(i)
    (length(old),count(identity,old))
end

function inspect!(counts,costs,cache,row,output)
    counts["events"]+=1
    counts["windows"]+=row.sample.phases
    a=timings!(costs,"construct_ns") do
        R.interface(R.build(R.domain(row,row.sample,1)))
    end
    isempty(a.strict) && return
    c=a.closure
    d=c.domain
    key=(length(d.keys),d.letters)
    cert=timings!(costs,"native_ns") do
        get!(cache,key) do
            R.certify(a)
        end
    end
    @assert cert.classes==last(R.refinement(a)) && cert.states==length(c.states)
    counts["strict_events"]+=1
    counts["strict"]+=length(a.strict)
    # Recompute with actual pixels rather than the discovery masks.
    pixels=Dict{Int,Vector{Bool}}()
    readsite(p)=get!(() -> H.original(row.images,p),pixels,p)
    raw=timings!(costs,"reference_ns") do
        [foldl((v,w)->v .& w,readsite.(R.decompose(a,t));init=trues(length(d.keys))) for t in eachindex(c.states)]
    end
    @assert all(t->findall(raw[t])==R.values_at(d,c.states[t]),eachindex(c.states))
    used=false
    for i in a.strict
        indices=timings!(() -> R.substitute(a,i),costs,"search_ns")
        isnothing(indices) && continue
        used=true
        proof=timings!(() -> R.exchange(a,i,indices),costs,"certificate_ns")
        j=c.ids[R.expand(c,indices)]
        sites=R.decompose(a,i)
        oldsites=readsite.(sites)
        changed=readsite.(proof.sites)
        n,positives=compare!(costs,a,raw,oldsites,changed,i,j)
        counts["substitutes"]+=1
        counts["changed_support"]+=Int(!proof.raw_equal)
        counts["parents"]+=n
        counts["joint"]+=positives
        counts["no_joint"]+=n-positives
        counts["deep"]+=Int(length(c.paths[i])>=3 || length(indices)>=3)
        @assert proof.raw_equal==(raw[i]==raw[j])
        @assert proof.output==findall(foldl((v,w)->v .& w,changed))
        for (k,context) in pairs(proof.contexts)
            isolated=foldl((v,w)->v .& w,readsite.(context);init=trues(length(d.keys)))
            rest=foldl((v,w)->v .& w,changed[[h for h in eachindex(changed) if h!=k]])
            witness=proof.witnesses[k]
            @assert isolated[witness] && rest[witness] && !any(isolated .& raw[j])
            counts["private_witnesses"]+=1
        end
        println(output,T.JSON.json((;row.sample.event,row.game,row.number,row.sample.command,sites,
            output=findall(raw[i]),proof,parents=n,positives)))
    end
    counts["substitute_events"]+=Int(used)
end

function audit(path,destination)
    @assert bytes2hex(open(sha256,path))=="1e6c1e8c0e6f226fe06a1e419b794a348cdfe6531f58a644b441dc26d01dbc05"
    ispath(destination) && error("Use a fresh output file")
    cache=Dict{Tuple{Int,Vector{BigInt}},NamedTuple}()
    counts=Dict(k=>0 for k in ("events","windows","strict","strict_events","substitutes",
        "deep","substitute_events","parents","joint","no_joint","changed_support","private_witnesses"))
    costs=Dict{String,UInt64}()
    open(destination,"w") do output
        open(path) do input
            while !eof(input)
                inspect!(counts,costs,cache,H.replay(input),output)
                if counts["events"]%1000==0
                    println(counts["events"]," events, ",counts["substitutes"]," replacements")
                    flush(stdout)
                end
            end
        end
    end
    @assert (counts["events"],counts["windows"],counts["strict"],counts["strict_events"])==(6954,19381,1559,191)
    @assert counts["parents"]==counts["joint"]+counts["no_joint"]
    println(T.JSON.json((;counts,costs,signatures=length(cache),authority=false)))
end

if abspath(PROGRAM_FILE)==@__FILE__
    N.with_backend(N.contract()) do
        audit(ARGS...)
    end
end
end
