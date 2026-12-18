using Test,TddESCat

@testset "冻结策略读者按反例删列，保留替代条件和恢复依据" begin
    T=TddESCat
    samples=[(;features=Bool[a,a,b,b,!b,!a],expected=xor(a,b)) for (a,b) in
        [(false,false),(true,false),(true,true),(false,true),(false,true)]]
    defs=[(kind="symbol",id=i) for i in 1:6]
    events=["r$i" for i in 1:5]
    names=["atom_$i" for i in 1:6]
    p=T.policy_projection(samples,defs,events)
    @test p.status==:projected && p.selected==[1,3] && p.deferred==[2,4,5,6]
    @test p.cover.requirements[1]==(source=(1,2),columns=[1,2,6])
    @test p.cover.requirements[2]==(source=(2,3),columns=[3,4,5])
    @test p.work<=p.limit
    for witness in p.cover.deletion
        i,j=witness.source
        @test samples[i].expected!=samples[j].expected
        @test [k for k in p.selected if samples[i].features[k]!=samples[j].features[k]]==[witness.column]
    end
    @test T.policy_projection(samples,defs,reverse(events)).input!=p.input
    altered=deepcopy(samples)
    altered[end].features[6]=!altered[end].features[6]
    @test T.policy_projection(altered,defs,events).input!=p.input
    conflict=[samples;[(;features=copy(samples[1].features),expected=true)]]
    c=T.policy_projection(conflict,defs,[events;"new"];limit=1000)
    @test c.status==:unseparated && c.cover.unresolved==[(1,6)] && c.selected==1:6
    changed=[samples;[(;features=Bool[0,0,0,0,0,1],expected=true)]]
    reopened=T.policy_projection(changed,defs,[events;"new"];limit=1000)
    @test reopened.status==:projected && 5 in reopened.selected && 5 in p.deferred
    @test any(r->r.source==(1,6) && r.columns==[5],reopened.cover.requirements)
    unread=[(;features=Any[nothing],expected=false)]
    @test T.policy_projection(unread,[:x],["e"]).status==:unreadable
    for limit in (0,2)
        r=T.policy_projection(samples,defs,events;limit)
        @test r.status==:work_limit && !isnothing(r.pending) && r.work<=limit
        @test T.projected_guard_request(names,samples,r)==(;features=names,samples)
    end
    @test_throws DimensionMismatch T.policy_projection(samples,defs,events[2:end])
    @test_throws ArgumentError T.policy_projection(samples,defs,events;limit=-1)
    requests=Any[]
    saved=T.policy_synthesis_request(names,samples,defs,events) do payload
        push!(requests,payload)
        (;execution_status="completed",completeness="complete",semantic_status="available",
            value=Dict("status"=>length(requests)==1 ? "no_solution" : "solution"))
    end
    @test first(requests).features==names[p.selected] && length(first(requests).samples)==length(samples)
    @test last(requests)==(;features=names,samples) && saved.grammar==names && saved.proof.retry==:no_solution
    @test saved.proof.request==T.response_digest(first(requests))
    @test saved.proof.retry_request==T.response_digest(last(requests))
end

@testset "原生策略合成按保留列请求，原始样本和留出分别复核" begin
    T=TddESCat
    scene(id,colors)=(;event=id,bindings=(),atoms=Dict(T.semantic_hash((kind="color_present",value=c))=>
        (kind="color_present",value=c) for c in colors))
    positive=[scene("a",[1,2,3]),scene("b",[1,2,3])]
    negative=[scene("c",[4,5]),scene("d",[4,5])]
    worker=T.ComputeWorker(T.native_compute_worker_command())
    try
        layout=T.typed_policy_guard(worker,positive,negative,"before")
        @test !isnothing(layout)
        proof=layout["determinacy"]
        project=proof["projection"]
        @test proof["version"]==3 && proof["rewrite"]["status"]=="verified"
        @test project["status"]=="projected" && !isempty(project["deferred"])
        @test length(project["selected"])==1 && length(project["cover"]["deletion"])==1
        @test Set(keys(layout["atoms"]))==Set("atom_"*string(i) for i in project["selected"])
        @test length(layout["incidence"]["view"]["attributes"])==5
        @test T.policy_guard_value(layout,last(positive))===true
        @test T.policy_guard_value(layout,last(negative))===false
        @test isnothing(T.typed_policy_guard(worker,positive,[negative[1],scene("e",[1,2,3])],"before"))
    finally
        close(worker)
    end
end
