# Run on the three independent inputs from 2026-12-31, paper 13. No
# observation label or diagnostic layer index is passed to the solver.
using TddESCat, Test, SHA
const T=TddESCat
const N=T.NativeActionCategory
bits(key)=sum(i->1<<(i-1),key;init=0)
function solve(work,request,position)
    rows,query=request
    bindings=string.(eachindex(rows))
    columns=[Int[row[1][i] for row in rows] for i in eachindex(query)]
    options=[Set{Int}(row[2]) for row in rows]
    e=T.JointUse("prefix",bindings,columns,options;purpose=string(position),query=Int[query...])
    snap=(;prefix=e.origin,anchor="begin",phase=:before,generation=0,build="replay",catalog="joint",
          protection=(),menu=(),permissions=bindings)
    result=T.advance_search!(work,snap,e)
    (;proof,factor)=result
    status=Dict("missing_output"=>0,"complete"=>1,"inseparable"=>3,"inconsistent_row"=>4)[proof.status]
    keys=bits.(proof.minimal)
    labels=status!=1 ? Int[] : [isempty(i.support) ? -1 : bits(i.options) for i in factor.images]
    # If the whole table is inseparable, independently compare the exact
    # preimage and the full set of joint permissions on that preimage.
    restricted=status in (3,4) ? only(factor.images) : nothing
    (;status,keys,labels,proof.checked,restricted)
end

function replay(path)
    load(name)=T.parse_json(read(joinpath(path,name*".json"),String))
    requests=first(load("frozen"))
    book=T.joint_workspace(T.OnlineKnowledge())
    results=[solve(book,r,i) for (i,r) in pairs(requests)]
    truth=load("certificates")
    fibres=load("local")
    @test length(results)==length(truth)==length(fibres)==507
    for (r,t,f) in zip(results,truth,fibres)
        @test r.status==t[1] && r.checked==t[4]
        @test sort(collect(zip(r.keys,r.labels)))==sort(collect(zip(t[2],t[3])))
        isnothing(r.restricted) && continue
        @test r.restricted.support==f[1] && r.restricted.options==f[2]
    end
    println(T.JSON.json((;inputs=length(results),restricted=count(x->!isnothing(x.restricted),results),
        verified=count(r->!isnothing(r.restricted) && !isempty(r.restricted.options),results),
        digests=Dict(f=>bytes2hex(sha256(read(joinpath(path,f)))) for f in
            ("frozen.json","certificates.json","local.json")))))
end
N.with_backend(N.contract()) do
    @testset "逐项对照公开三层许可与完整查询原像" begin
        replay(only(ARGS))
    end
end
