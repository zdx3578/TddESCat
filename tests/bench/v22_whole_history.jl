"""Run on the verified flat stream produced by tests/bench/v22_whole_history.py.

An offline audit. Only this checker enumerates the square of the state set.
"""
module WholeHistory
using TddESCat, SHA
const T=TddESCat
const D=T.GeneratedReads
const N=T.NativeActionCategory
const R=T.RecursiveWholes

function frames(input,n)
    [permutedims(read!(input,Matrix{UInt8}(undef,64,64))) for _ in 1:n]
end

function replay(input)
    entry=Int.(ltoh.(read!(input,Vector{Int32}(undef,7))))
    game,number,button,x,y,level,n=entry
    images=frames(input,n)
    before=string(game,"/",number-1)
    event=string(game,"/",number)
    command=(button,x,y)
    delta=T.AdjacentEffects.action_frame_diff(event,before,command,first(images),images[2:end])
    @assert T.AdjacentEffects.replay(delta)==last(images)
    # Use actual positional words, with the same identities as in the
    # incremental prefix. Other history/group projections are irrelevant.
    edits=D.changes(delta)
    words=collect(values(edits.words))
    locations=Dict(site=>i for (i,site) in enumerate(keys(edits.words)))
    sample=D.Sample(before,event,command,first(images),edits.writes,locations,n-1)
    (;game,number,images,words,sample)
end
function original(images,site)
    x,y=D.point(64,site)
    [images[k][y+1,x+1]!=images[k+1][y+1,x+1] for k in 1:length(images)-1]
end

function verify(row,cache)
    d=R.domain(row,row.sample,1)
    c=R.build(d)
    a=R.interface(c)
    trace=R.refinement(a)
    # Reuse only invariant proofs on the exact same ordinal signature.
    # Bind all members afresh, with an independent fold from original pixels.
    key=(length(d.keys),d.letters)
    proof=get!(cache,key) do
        R.certify(a)
    end
    @assert proof.classes==last(trace) && proof.states==length(c.states)
    raw=[trues(length(d.keys)) for _ in c.states]
    pixels=Dict{Int,Vector{Bool}}()
    for (i,path) in pairs(c.paths)
        for site in R.decompose(a,i)
            raw[i].&=get!(pixels,site) do
                original(row.images,site)
            end
        end
        @assert findall(raw[i])==R.values_at(d,c.states[i])
    end
    valid=[i for i in eachindex(c.states) if !isempty(c.paths[i]) && !iszero(c.states[i])]
    for i in eachindex(c.states),j in eachindex(c.states)
        @assert a.labels[c.ids[c.states[i]&c.states[j]]]==R.combine(a,i,j)
    end
    for i in valid,j in valid
        @assert any(raw[i].&raw[j])==!iszero(a.boundaries[R.combine(a,i,j)])
    end
    positive=negative=0
    for (k,i) in pairs(a.strict),j in @view a.strict[1:k-1]
        if iszero(a.boundaries[R.combine(a,i,j)])
            negative+=1
        else
            positive+=1
        end
    end
    state(x,y)=c.ids[sum(R.bit(k) for k in findall(original(row.images,D.site(64,x,y))))]
    if row.game==2 && row.number==226
        suffix=R.distinguish(a,state(48,37),state(51,37))
        @assert length(suffix.sites)==2 && trace==[2,6,8]
        println("depth ",trace," ",D.point.(64,suffix.sites))
    elseif row.game==2 && row.number==65
        i,j,k=state(13,1),state(14,2),state(15,3)
        best=[length(R.decompose(a,a.representatives[R.combine(a,h,j)])) for h in (i,k)]
        @assert best==[2,1]
        println("single replacement ",best)
    elseif row.game==7 && row.number==2
        child(i,j)=c.ids[c.states[state(16,i)]&c.states[state(16,j)]]
        l,g,b=child(11,13),child(11,14),child(12,14)
        restore=R.repair(a,[(l,g),(l,b)])
        @assert restore.covers==[2] && all(i->i in a.strict,(l,g,b))
        println("counterexample ",restore," ",[findall(raw[i]) for i in (l,g,b)])
    end
    (;events=1,windows=row.sample.phases,states=length(c.states),classes=length(a.boundaries),
        arcs=proof.rows,raw=length(c.states)^2,compact=length(a.boundaries)^2,
        direct=length(valid)^2,strict=length(a.strict),strict_events=Int(!isempty(a.strict)),
        deep=count(i->length(c.paths[i])>=3,a.strict),distinct=positive+negative,
        false_pairs=negative,mixed=Int(positive>0 && negative>0))
end

function audit(path)
    @assert bytes2hex(open(sha256,path))=="1e6c1e8c0e6f226fe06a1e419b794a348cdfe6531f58a644b441dc26d01dbc05"
    cache=Dict{Tuple{Int,Vector{BigInt}},NamedTuple}()
    counts=Dict{Symbol,Int}()
    open(path) do stream
        while !eof(stream)
            row=replay(stream)
            summary=verify(row,cache)
            for (k,v) in pairs(summary)
                counts[k]=get(counts,k,0)+v
            end
            if counts[:events]%500==0 || summary.arcs>4096
                println("checked ",counts[:events]," native signatures ",length(cache)," arcs ",counts[:arcs])
                flush(stdout)
            end
        end
    end
    expected=(;events=6954,windows=19381,states=26382,classes=24366,arcs=472275,raw=984432,
        compact=952386,direct=906732,strict=1559,strict_events=191,deep=34,distinct=152439,
        false_pairs=64857,mixed=136)
    println("verified ",counts," native signatures ",length(cache))
    @assert counts==Dict(pairs(expected))
end

if abspath(PROGRAM_FILE)==@__FILE__
    N.with_backend(N.contract()) do
        audit(only(ARGS))
    end
end
end
