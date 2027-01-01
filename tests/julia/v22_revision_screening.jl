struct CountedFrame <: AbstractMatrix{UInt8}
    pixels::Matrix{UInt8}
    reads::Vector{Tuple{Int,Int}}
end
Base.size(screen::CountedFrame)=size(screen.pixels)
function Base.getindex(screen::CountedFrame,i::Int,j::Int)
    push!(screen.reads,(i,j))
    screen.pixels[i,j]
end

@testset "先用已知命令和旧读数排除无解项，保留原缺答分母" begin
    a,b=(1,-1,-1),(2,-1,-1)
    eligible=T.revision_command(a)
    caller=CountedFrame(zeros(UInt8,1,4),Tuple{Int,Int}[])
    ports=[1,7]
    graph=T.revision_term(T.Slot(0),ports)
    rows=[[0,eligible,2,2,2,2,3,0],[0,eligible,2,2,2,2,3,1]]
    item=(;rows,ports,members=[1,2],sensors=[4],order=(2,1),target=[2,3],purpose=:terminal,
           method=nothing,generation=0,events=["left","right"],functor=T.method_functor(graph,8))
    function probe(command,reader=item)
        empty!(caller.reads)
        history=(;active=Dict("r"=>reader),previous=(;command=a))
        T.revision_calls(history,caller,command,Set{String}(),Dict(),nothing)
    end
    missing=probe(b)
    @test isempty(missing.calls) && missing.unknown==2 && isempty(missing.reads)
    @test isempty(caller.reads)
    caller.pixels[1,1:2].=1
    old=probe(a)
    @test isempty(old.calls) && old.unknown==2 && isempty(old.reads)
    @test caller.reads==[(1,1),(1,2)]
    caller.pixels[1,1]=0
    valid=probe(a)
    @test valid.unknown==1 && only(valid.calls).expected==2 && only(valid.calls).members==[1]
    @test count(==((1,4)),caller.reads)==1
    caller.pixels[1,4]=1
    @test only(probe(a).calls).expected==3
    # A future input language could omit either operand. Such a program
    # cannot use either the command or the previous key as a rejection guard.
    alternate=T.method_functor(T.Call("read",T.Slot(7)),8)
    unguarded=probe(b,merge(item,(;functor=alternate)))
    @test unguarded.unknown==0 && only(unique([x.expected for x in unguarded.calls]))==3
    @test sum(length(x.members) for x in unguarded.calls)==2
end

@testset "从本次真实请求筛选成员，再按旧顺序签发" begin
    function population_scan(i)
        purpose=(:terminal,:reuse,:protection,:aggregate)[1+mod(i,4)]
        (;purpose,binding=mod(i÷4,2),rows=[[mod(i÷8,2),2]],members=[1+mod(i÷16,3),5],
          order=(mod(i÷3,3),mod(i,3)))
    end
    active=Dict{String,NamedTuple}(string(i)=>population_scan(i) for i in 0:95)
    history=(;active)
    for k in (0,1,2),profile in (nothing,(;binding=0),(;binding=1)),revoked in (false,true)
        requests=Dict((p,a)=>[k,4] for p in (:reuse,:protection,:aggregate) for a in 0:1 if a!=k)
        invalid=Set{String}(id for id in keys(active) if revoked && isodd(parse(Int,id)))
        # Direct enumeration checks both the selected clients and the
        # chronology, including readers tied on the same evidence order.
        expected=[(id,active[id]) for id in sort!(collect(keys(active));by=id->active[id].order)
                  if id ∉ invalid && any(n->T.client_available(requests,active[id],n,profile),active[id].members)]
        @test T.revision_scan(history,invalid,requests,profile)==expected
        union!(invalid,keys(active))
        @test isempty(T.revision_scan(history,invalid,requests,profile))
    end
end
