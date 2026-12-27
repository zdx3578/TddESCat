module DirectedRoleDiagrams
using TddESCat, Test, Random
const T=TddESCat
const N=T.NativeActionCategory
function contract(i,x,y,u,v)
    ports=[(;ref="e",sort="Event",phase="event"),(;ref=x,sort="RoleBefore",phase="before"),
           (;ref=y,sort="RoleAfter",phase="after")]
    (;ref=string(i),event="e",before=x,after=y,ports,incidence=[("e",x),(x,y),(x,y),(y,x)],
        rows=[Dict{String,Any}(x=>u,y=>v)],complete=true)
end
@testset "拉回相同端口，保留推出后的有向重边与每份赋值" begin
    rng=MersenneTwister(71)
    function trial(n)
        map(1:n) do i
            x,y=rand(rng,1:4),rand(rng,1:4)
            c=contract(i,"a$x","b$y",x,y)
            shuffle!(rng,c.ports)
            shuffle!(rng,c.incidence)
            c
        end
    end
    samples=trial.(rand(rng,1:7,30))
    push!(samples,[contract(1,"x","y",true,4),contract(2,"x","z",true,6)])
    prior=T.join_effect_roles.(samples)
    N.with_backend(N.contract()) do
        w=N.CHANNEL[]
        for (s,r) in zip(samples,prior)
            native=T.join_effect_roles(s)
            @test native==r
            @test native.status==:bound
            @test all(native.roles[i]==(native.vertices[x.before],native.vertices[x.after]) for (i,x) in pairs(s))
        end
        a,b=last(samples)
        n=length(w.role_spans)
        bad=T.join_effect_roles([a,contract(2,"x","z",1,6)])
        @test bad.status==:conflict && isempty(bad.binding.rows)
        @test length(w.role_spans)==n
        changed=deepcopy(b)
        changed.ports[2]=merge(changed.ports[2],(;sort="Pixel"))
        @test T.join_effect_roles([a,changed]).conflict.reason==:sort_or_phase
        @test length(w.role_spans)==n
        fresh=T.join_effect_roles([contract(1,"i","j",9,4),contract(2,"i","k",9,2)])
        @test length(w.role_spans)==n
        @test only(fresh.binding.rows)["i"]==9 && only(fresh.binding.rows)["k"]==2
        early=T.join_effect_roles([a,b];max_work=1)
        @test early.status==:unknown
        @test T.join_effect_roles([a,b];cursor=early.binding.cursor).status==:bound
        @test T.join_effect_roles([a,merge(b,(;incidence=reverse(b.incidence)))];cursor=early.binding.cursor).binding.remainder.reason==:invalidated
        empty=merge(a,(;incidence=Tuple{String,String}[]))
        @test T.join_effect_roles([empty]).status==:bound
        buf=IOBuffer()
        print(buf,"2\n2 0\n1 2\n1 2\n\n\n2 0\n1 3\n2 3\n\n\n")
        @test N.exchange(w,buf,"role_pushout")==[-1,1]
    end
end

@testset "同一角色联合赋值的来源、开放域及恢复位置" begin
    rng=MersenneTwister(1236)
    function row()
        Dict{String,Any}(x=>rand(rng,Any[1,true,0,false,"x",nothing,[1,2],Dict("role_state"=>"absent")])
                         for x in ("u","v","w") if rand(rng,Bool))
    end
    samples=[[(;ref="f$i",rows=[row() for _ in 1:rand(rng,0:5)],complete=rand(rng,Bool),
            guard=rand(rng,(T.proven,T.proven,T.disproven,T.unknown_truth)),
            kind=rand(rng,(:total,:sufficient)),query="q") for i in 1:rand(rng,1:5)]
        for _ in 1:80]
    push!(samples,[(;ref="f$i",rows=[Dict{String,Any}("u"=>x) for x in Any[true,1,false,0,"x",1]],
          complete=true,guard=T.proven,kind=:sufficient,query="q") for i in 1:3])
    N.with_backend(N.contract()) do
        for fs in samples, distinct in (Tuple{String,String}[],[("u","w")])
            cursor=nothing
            for limit in (0,1,2,3,5,typemax(Int))
                reference=Base.ScopedValues.with(N.CHANNEL=>nothing) do
                    T.joint_bindings(fs;distinct,max_work=limit,cursor)
                end
                native=T.joint_bindings(fs;distinct,max_work=limit,cursor)
                @test native==reference
                @test T.order_binding_equal(native.rows,reference.rows)
                cursor=native.cursor
                isnothing(cursor) && break
            end
            @test isnothing(cursor)
        end
        # A selected row must carry every visible role on that same
        # occurrence. Partial rows may still be needed by a later factor.
        c=contract(1,"a","b",1,2)
        more=contract(2,"a","d",1,3)
        for input in ([Dict{String,Any}("a"=>1)], [Dict{String,Any}("b"=>2)],
                [Dict{String,Any}("a"=>1,"b"=>2),Dict{String,Any}("a"=>1)],
                [Dict{String,Any}("a"=>1,"b"=>2),Dict{String,Any}("a"=>1,"b"=>3)],
                [Dict{String,Any}("a"=>1,"b"=>nothing)],Dict{String,Any}[])
            for closed in (false,true), limit in (0,1,2,typemax(Int))
                m=merge(c,(rows=input,complete=closed))
                for contracts in ([m],[m,more])
                    reference=Base.ScopedValues.with(N.CHANNEL=>nothing) do
                        T.join_effect_roles(contracts;max_work=limit)
                    end
                    got=T.join_effect_roles(contracts;max_work=limit)
                    @test got==reference
                    if !isnothing(got.binding.cursor)
                        resumed=T.join_effect_roles(contracts;cursor=got.binding.cursor)
                        reference=Base.ScopedValues.with(N.CHANNEL=>nothing) do
                            T.join_effect_roles(contracts;cursor=got.binding.cursor)
                        end
                        @test resumed==reference
                    end
                end
            end
        end
        bad=[(;ref="missing",rows=[],complete=false,guard=T.disproven,kind=:total)]
        @test_throws ArgumentError T.joint_bindings(bad)
        # Duplicate rows in an interrupted frontier must stay there until
        # exhaustion. Swapping equal typed values keeps the original ports.
        fs=last(samples)
        partial=T.joint_bindings(fs;max_work=4)
        stale=deepcopy(fs)
        stale[1].rows[1]["u"]=1
        @test T.joint_bindings(stale;cursor=partial.cursor).remainder.reason==:invalidated
        mktempdir() do directory
            trace=T.ExecutionTrace(T.RunStore(directory))
            wide=[(;ref=key,rows=[Dict{String,Any}("u"=>i,key=>i+1) for i in 1:64],complete=true)
                for key in ("a","b")]
            native=Base.ScopedValues.with(T.ACTIVE_EXECUTION=>trace) do
                T.joint_bindings(wide)
            end
            @test native.complete && length(native.rows)==64
            @test all(native.rows[i]["a"]==native.rows[i]["b"]==i+1 for i in 1:64)
            @test trace.counters["joint_binding_logical_pairs"]==64+64^2
            @test trace.counters["joint_binding_expanded_pairs"]==128
        end
    end
end
end
