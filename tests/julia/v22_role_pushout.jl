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
        print(buf,"71 2\n2 0\n1 2\n1 2\n\n\n2 0\n1 3\n2 3\n\n\n")
        @test N.exchange(w,buf,"role_pushout")==[-1,1]
    end
end
end
