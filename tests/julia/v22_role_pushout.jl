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
        print(buf,"2\n2 2 0\n1 2\n1 2\n\n\n\n\n2 2 0\n1 3\n2 3\n\n\n\n\n")
        @test N.exchange(w,buf,"role_pushout")==[-1,1]
    end
end

@testset "共享边发生的两腿、相位、冲突、复算与错误宽度" begin
    occurrence=(;origin="e",ref="joint",role="transition",phase="observed")
    part(i,shared=occurrence)=merge(contract(i,"x","y",2,3),
        (;occurrences=[nothing,shared,nothing,nothing]))
    pieces=[part(1),part(2),part(3)]
    prior=T.join_effect_roles(pieces)
    @test prior.span.version==2 && length(prior.span.edges)==10
    @test prior.span.legs==[[1,2,3,4],[5,2,6,7],[8,2,9,10]]
    @test prior.span.edges[2]==prior.span.edges[6]==reverse(prior.span.edges[7])
    for altered in (merge(occurrence,(;role="reverse")),merge(occurrence,(;phase="future")),
                    merge(occurrence,(;origin="another")))
        @test T.join_effect_roles([part(1),part(2,altered)]).status==:conflict
    end
    changed=deepcopy(pieces)
    changed[2].incidence[2]=("y","x")
    @test T.join_effect_roles(changed).conflict.reason==:incompatible_occurrence
    changed=deepcopy(pieces)
    changed[2].occurrences[3]=occurrence
    @test T.join_effect_roles(changed).conflict.reason==:noninjective_occurrence
    pop!(changed[2].occurrences)
    @test T.join_effect_roles(changed).conflict.reason==:missing_occurrence
    @test T.join_effect_roles([part(1),part(2,nothing)]).span.legs==[[1,2,3,4],[5,6,7,8]]
    N.with_backend(N.contract()) do
        w=N.CHANNEL[]
        result=T.join_effect_roles(pieces)
        @test result==prior
        diagram=T.role_diagram(pieces,result.types)
        raw=w.role_spans[diagram.key]
        @test T.role_pushout_reply(raw,diagram).span==prior.span
        for bad in (raw[1:end-1],vcat(raw,1),vcat(1,raw[2:end]))
            @test_throws ErrorException T.role_pushout_reply(bad,diagram)
        end
        # A forged injection, a different label or a changed direction
        # cannot survive the bridge, even after a cache hit.
        for j in eachindex(raw)
            changed=copy(raw)
            changed[j]+=1
            @test_throws ErrorException T.role_pushout_reply(changed,diagram)
        end
        fresh=merge(occurrence,(;phase="different"))
        alt=[part(i,fresh) for i in 1:3]
        prior_count=length(w.role_spans)
        @test T.join_effect_roles(alt).span==prior.span
        @test length(w.role_spans)==prior_count+1
        cursor=T.join_effect_roles(pieces;max_work=1).binding.cursor
        @test T.join_effect_roles(alt;cursor).binding.remainder.reason==:invalidated
        for (source,target,label) in ((2,1,1),(1,2,2))
            buf=IOBuffer()
            print(buf,"2\n2 2 1\n1 2\n1 2\n1\n2\n1\n1\n2 2 1\n1 2\n1 2\n$source\n$target\n1\n$label\n")
            @test N.exchange(w,buf,"role_pushout")==[-2,1]
        end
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

# The same before member is read twice, with different phase-specific
# successors. Changing its occurrence or source must force a fresh join.
function role_example(event,ink;share=true)
    before=[(1,1,ink)]
    primary=(;family=:pigment,before,after=[(1,1,ink+1)],context=(;),values=[ink,ink+1])
    secondary=(;family=:translation,before=share ? before : copy(before),
        after=[(3,1,ink)],context=(;),values=[2,0])
    (;event_id=event,before_id=event*"-start",action=Dict("id"=>1),
        frame_before=1,frame_after=1,effects=[primary,secondary])
end

function role_handoff()
    output=role_example("s",2)
    contracts=T.observed_effect_interfaces(output)
    roles=[(0,1),(0,2)]
    terms=[T.effect_program(e,T.Slot(a),T.Slot(b)) for (e,(a,b)) in zip(output.effects,roles)]
    joined=T.join_effect_roles(contracts)
    check(c=contracts,j=joined,r=roles,t=terms,o=output)=T.bound_effect_program(o,c,j,r,t)
    @test joined.status==:bound && joined.roles[1][1]==joined.roles[2][1]
    @test joined.span.legs==[[1,2,3,4,5,6,7],[1,2,3,4,8,9,10]]
    damaged=deepcopy(joined)
    damaged.span.legs[2][1]=5
    @test_throws ArgumentError check(contracts,damaged)
    forged=deepcopy(contracts)
    forged[2].occurrences[1]=nothing
    @test_throws ArgumentError check(forged,T.join_effect_roles(forged))
    positive=check()
    @test T.render_term.(positive.terms)==T.render_term.(terms)
    @test positive.proof.inputs==3 && positive.proof.calls==3
    graph=positive.proof.graph
    registry=T.evidence_signature()
    layers=T.open_program_schedule(graph,registry)
    plan=T.checked_relation_program(graph,registry)
    @test plan.order==sortperm(layers) && !issorted(plan.order)
    oracle=T.run_relation_diagram(graph,only(joined.binding.rows))
    @test oracle.reads==[0,1,0,2] && oracle.calls==["pigment","vec","link"]
    @test T.response_digest(oracle)==positive.proof.result
    mktempdir() do dir
        trace=T.ExecutionTrace(T.RunStore(dir))
        again=Base.ScopedValues.with(T.ACTIVE_EXECUTION=>trace) do
            T.bound_effect_program(output,contracts,joined,roles)
        end
        @test again.proof==positive.proof
        @test trace.counters["role_wire_occurrences"]==length(layers)
        @test trace.counters["role_wire_reordered"]==count(i->plan.order[i]!=i,eachindex(layers))
        @test trace.counters["role_port_fetches"]==3 && trace.counters["role_port_reuses"]==1
        @test trace.counters["role_program_verified"]==1
    end
    @test_throws ArgumentError check(contracts,joined,roles,reverse(terms))
    @test_throws ArgumentError check(contracts,joined,[(0,1),(0,1)])
    @test_throws ArgumentError check(contracts,joined,roles,terms,role_example("s",5))
    damaged=deepcopy(joined)
    reverse!(damaged.roles)
    @test_throws ArgumentError check(contracts,damaged)
    damaged=deepcopy(joined)
    only(damaged.binding.rows)[last(contracts).after]="substitute"
    @test_throws ArgumentError check(contracts,damaged)
    c=deepcopy(contracts)
    c[1]=merge(c[1],(;ref="wrong"))
    @test_throws ArgumentError check(c)
    c=deepcopy(contracts)
    c[1]=merge(c[1],(;guard=T.disproven))
    @test_throws ArgumentError check(c)
    c=deepcopy(contracts)
    c[1].ports[1]=merge(c[1].ports[1],(;phase="before"))
    @test_throws ArgumentError check(c)
    c=deepcopy(contracts)
    reverse!(c[2].incidence)
    @test_throws ArgumentError check(c)
    c=deepcopy(contracts)
    pop!(c[2].incidence)
    @test_throws ArgumentError check(c)
    @test_throws ArgumentError check(c,T.join_effect_roles(c))
    c=deepcopy(contracts)
    push!(c[2].rows,merge(only(c[2].rows),Dict(c[2].after=>"new")))
    multiple=T.join_effect_roles(c)
    @test multiple.status==:ambiguous && length(multiple.binding.rows)==2
    @test T.role_distinctions(multiple).basis==[c[2].after]
    @test_throws ArgumentError check(c)
    @test_throws ArgumentError check(c,multiple)
    # The other row sharing this role is still sufficient after withdrawal.
    withdrawn=contracts[1:1]
    short=merge(output,(;effects=output.effects[1:1]))
    @test_throws ArgumentError check(withdrawn,joined,roles[1:1],terms[1:1],short)
    retained=T.join_effect_roles(withdrawn)
    @test retained.binding.reads==[first(contracts).ref]
    @test !haskey(retained.vertices,last(contracts).after)
    reduced=check(withdrawn,retained,roles[1:1],terms[1:1],short)
    @test length(reduced.proof.graph.outputs)==1 && reduced.proof.inputs==2
    # Same ordinal diagram, new role values. Reuse only the pure schedules.
    w=N.CHANNEL[]
    size_cache()=isnothing(w) ? nothing : (length(w.role_spans),length(w.wire_schedules))
    prior=size_cache()
    new=role_example("t",3)
    next=T.observed_effect_interfaces(new)
    bound=T.join_effect_roles(next)
    changed=T.bound_effect_program(new,next,bound,roles)
    @test size_cache()==prior && changed.proof.result!=positive.proof.result
    @test only(bound.binding.rows)[first(next).before]!=only(joined.binding.rows)[first(contracts).before]
    @test_throws ArgumentError check(next,joined,roles,terms,new)
    # Equal values on distinct ports cannot earn a shared read or identity.
    split=role_example("u",2;share=false)
    independent=T.observed_effect_interfaces(split)
    distinct=T.join_effect_roles(independent)
    @test length(unique(reduce(vcat,collect.(distinct.roles))))==4
    @test_throws ArgumentError T.bound_effect_program(split,independent,distinct,roles)
    disjoint=T.bound_effect_program(split,independent,distinct,[(0,1),(2,3)])
    @test disjoint.proof.inputs==4
    unshared=role_example("s",2;share=false)
    @test_throws ArgumentError T.bound_effect_program(unshared,contracts,joined,roles)
    # Locally viable alternatives that disagree with the other factor must
    # not suppress the remaining compatible joint assignment.
    candidates=deepcopy(contracts)
    push!(candidates[2].rows,merge(only(candidates[2].rows),Dict(candidates[2].before=>"other")))
    constrained=T.join_effect_roles(candidates)
    @test constrained.status==:bound && length(constrained.binding.rows)==1
    @test check(candidates,constrained).proof==positive.proof
    @test_throws ArgumentError check(candidates)
    # Nested member identity, declaration order and phase all matter even
    # if the outer role and aggregate count are unchanged.
    a,b=[(2,1,3)],[(5,1,3)]
    context=(;before_variable="lhs",after_variable="rhs",before_members=[a,b],after_members=[a])
    tally=(;family=:count,before=vcat(a,b),after=copy(a),context,values=[-1],changed=[(5,1)])
    counted=merge(output,(;effects=[tally]))
    original=T.observed_effect_interfaces(counted)
    fresh=T.join_effect_roles(original)
    compile(o=counted,d=original,j=fresh)=T.bound_effect_program(o,d,j,[(0,1)])
    @test compile().proof.inputs==2
    mutated=deepcopy(counted)
    reverse!(first(mutated.effects).context.before_members)
    @test_throws ArgumentError compile(mutated)
    mutated=deepcopy(counted)
    first(mutated.effects).values[1]=1
    @test_throws ArgumentError compile(mutated)
    mutated=deepcopy(counted)
    empty!(first(mutated.effects).changed)
    @test_throws ArgumentError compile(mutated)
    mutated=deepcopy(counted)
    empty!(first(mutated.effects).context.after_members)
    @test_throws ArgumentError compile(mutated)
    for damage in (d->empty!(d.distinct),d->reverse!(d.incidence),d->reverse!(d.ports))
        altered=deepcopy(original)
        damage(only(altered))
        @test_throws ArgumentError compile(counted,altered,T.join_effect_roles(altered))
    end
    return positive.proof
end

@testset "原始角色见证交接、局部撤证与后续独立重绑" begin
    replay=role_handoff()
    N.with_backend(N.contract()) do
        @test role_handoff()==replay
    end
end
end
