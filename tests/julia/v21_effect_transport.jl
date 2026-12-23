using Test, TddESCat

@testset "整题守恒约束与沿射线展开" begin
    T=TddESCat
    function learn(before,after,value=1;cut="half")
        delta=Dict{T.Pixel,Int}((x-1,y-1)=>after[y,x] for y in axes(before,1) for x in axes(before,2)
            if before[y,x]!=after[y,x])
        return T.transport_fibre(before,value,T.transport_difference(before,delta,value);cut)
    end
    @test learn(UInt8[0 1 1],UInt8[1 1 0]).choices==[(-2,0),(-1,0)]
    @test learn(UInt8[0 1 1],UInt8[1 0 1]).choices==[(-1,0)]
    @test learn(UInt8[0 1 1],UInt8[1 1 1]).status=="unbalanced"
    @test learn(UInt8[0 1 1],UInt8[0 1 1]).status=="stationary"
    @test learn(UInt8[0 1 1 0],UInt8[1 0 0 1]).status=="no_ray"
    @test learn(UInt8[1 0;0 0],UInt8[0 0;0 1]).moment==(1,1)
    @test learn(UInt8[0 0;0 1],UInt8[1 0;0 0]).moment==(-1,-1)
    @test_throws ArgumentError T.transport_rays(UInt8[0 1],1,(;lost=[(1,0)],gained=[(0,0)]),(0,0),1)
    a=zeros(UInt8,1,256)
    a[1]=1
    @test learn(a,reverse(a)).choices==[(255,0)]

    # Exhaust all inputs, nonempty moving subsets and displacements,
    # including through stationary objects. No inverse equation here.
    masks=[reshape(UInt8[(m>>i)&1 for i in 0:5],2,3) for m in 0:63]
    reference=Dict{Tuple{Int,Int},Set{T.Pixel}}()
    for (i,x) in enumerate(masks), moving in masks[2:end]
        all(moving .<= x) || continue
        for u in -2:2, v in -1:1
            (u,v)==(0,0) && continue
            y=x-moving
            for p in findall(!iszero,moving)
                q=p+CartesianIndex(v,u)
                checkbounds(Bool,y,q) && y[q]==0 || break
                y[q]=1
            end
            sum(x)==sum(y) || continue
            j=1+sum(Int(y[k])<<(k-1) for k in eachindex(y))
            push!(get!(Set{T.Pixel},reference,(i,j)),(u,v))
        end
    end
    for (i,x) in enumerate(masks), (j,y) in enumerate(masks)
        sum(x)==sum(y) || continue
        result=learn(x,y)
        @test result==learn(x,y;cut="head")
        @test Set(result.choices)==get(reference,(i,j),Set{T.Pixel}())
    end
end

@testset "方向交集、静止反例与目标覆盖" begin
    T=TddESCat
    function infer(pairs)
        rows=map(p->(;before=first(p)),pairs)
        deltas=[Dict{T.Pixel,Int}((i-1,0)=>b[i] for i in eachindex(a) if a[i]!=b[i]) for (a,b) in pairs]
        task=T.transport_phase(rows,T.effect_phase(0),deltas)
        return T.infer_effect_transport(task,0,1)
    end
    a=(UInt8[0 1 1 0],UInt8[1 1 0 0])
    b=(UInt8[0 0 1 1],UInt8[0 1 1 0])
    c=(UInt8[0 1 0 0],UInt8[1 0 0 0])
    @test infer([a,b]).good==[(-1,0)]
    @test only(infer([a,b]).exclusions)==(;d=(-2,0),conflict=2,actual=1,predicted=2,matched=1)
    @test infer([a,(UInt8[2 0 1 1],UInt8[2 1 1 0])]).status=="ambiguous_transport"
    @test infer([a,c]).good==[(-1,0)]
    @test infer([a,c,(a[1],a[1])]).status=="projection_conflict"
    @test infer([a,reverse(c)]).status=="no_common_transport"
    @test infer([c]).status=="unconfirmed_transport"
    @test infer([a,c,(UInt8[1 0 0 0],UInt8[1 0 0 0])]).status=="candidate"
    @test infer([a,c,(UInt8[0 1 0 1],UInt8[1 0 0 1])]).status=="projection_conflict"
end

@testset "生成方向与核对、分片、撤证及范围外拒答" begin
    T=TddESCat
    function training(a,b,i)
        edits=UInt8[]
        for j in eachindex(a)
            a[j]==b[j] || append!(edits,[j-1,0,a[j],b[j]])
        end
        return (;before=a,event_id="e$i",before_id="b$i",views=[(;from_before=edits)])
    end
    for n in (4,9)
        at(k)=reshape(UInt8[j in k ? 1 : 0 for j in 1:n],1,n)
        rows=[training(at(2:3),at(1:2),1),training(at(2:2),at(1:1),2)]
        command=(1,-1,-1)
        result=T.effect_invention_images(rows,command;transport=true)
        image=only(r for r in result.images if r.program.old==0)
        @test image.lowering=="transport_1"
        @test only(image.program.readers).direction==(-1,0)
        @test only(image.program.readers).orientation==(n==4 ? "pull" : "scatter")
        @test image.path.sources==["b1","b2","e1","e2"]
        @test T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(image))))==image
        function freeze(a)
            e=Dict("event_id"=>"e0","completion"=>"confirmed","sequence"=>1,"response_blob"=>"blob")
            act=Dict("id"=>1)
            obs=T.PublicObservation("test","case",[a],"NOT_FINISHED",0,2,act,[1,2],false)
            return T.freeze_effect_input((;event=e,observation=obs),act)
        end
        for a in (at(1:1),at([2,4]),at(1:n),at(2:2),at(n:n))
            input=freeze(a)
            ref=T.evaluate_effect_image(input,image;direct=true)
            @test Set(keys(ref.table.rows))==Set((x-2,0,1) for x in 2:n if a[x]==1 && a[x-1]==0)
            for chunk in (1,2,n,n+1)
                @test T.same_relation(ref.table,T.evaluate_effect_image(input,image;chunk).table)
            end
        end
        d=T.derive_effect_decompositions()
        T.withdraw_capability!(d.plan.catalog,:project_0,1)
        revised=T.derive_effect_decompositions(catalog=d.plan.catalog)
        @test_throws ErrorException T.evaluate_effect_image(freeze(at(2:2)),image;d=revised)
        @test !any(i->i.lowering=="transport_1",T.effect_invention_images(rows,command;transport=true,decomposition=revised).images)
        @test_throws ErrorException T.evaluate_effect_image(freeze(zeros(UInt8,1,n+1)),image)
        @test_throws ArgumentError T.evaluate_effect_image(freeze(at(2:2)),image;chunk=0)
        @test_throws ErrorException T.evaluate_effect_image(freeze(at(2:2)),merge(image,(;definition="rewritten")))
    end
end

@testset "反例驱动的边界读数与共同写入" begin
    T=TddESCat
    counts=T.frontier_separation([Dict(1=>n,2=>1) for n in (2,1,2)],Bool[true,false,true])
    @test counts.status=="candidate" && counts.first_alias==(1,2)
    @test only(counts.readers)==(;colour=1,kind="count")
    @test only(counts.guards).origins==[1,3]
    clash=T.frontier_separation([Dict(0=>1),Dict(0=>1)],Bool[true,false])
    @test clash.status=="missing_observation"
    singleton=T.frontier_separation([Dict(1=>1),Dict(2=>1)],Bool[true,false])
    @test singleton.status=="sparse_guard"
    two=T.frontier_separation([Dict(1=>a,2=>b) for (a,b) in
        ((1,1),(1,1),(1,2),(2,1),(2,2),(2,2))],Bool[1,1,0,0,1,1])
    @test two.status=="candidate" && length(two.readers)==2 && length(two.guards)==2
    @test T.transport_guard_index((;readers=[(;context=two.readers)],two.guards),Dict(1=>2,2=>2))==2
    empty=T.frontier_separation(Dict{Int,Int}[],Bool[])
    @test empty.status=="missing_obligation"
    function example(i,block,move)
        frame=UInt8[1 0 1 3 0 0]
        frame[4]=block
        edits=move ? UInt8[0,0,1,0,1,0,0,1] : UInt8[]
        return (;event_id="e$i",before_id="b$i",before=frame,views=[(;from_before=edits)])
    end
    function learned(rows)
        Base.ScopedValues.with(T.EFFECT_TRANSPORT_GUARDS=>true) do
            T.effect_invention_images(rows,(1,-1,-1);transport=true)
        end
    end
    rows=[example(1,3,true),example(2,4,false),example(3,3,true)]
    program=only(y for y in learned(rows).images if y.program.old==0)
    @test program.program.transport_version==2
    @test only(only(program.program.readers).context)==(;colour=3,kind="presence")
    @test length(program.path.route.transport.refinement.witnesses)==1
    @test only(program.program.guards).origins==[1,3]
    @test !T.missing_frontier_write(program.program,rows[2])
    @test T.missing_frontier_write(program.program,rows[3])
    @test T.missing_frontier_write(merge(program.program,(;phase=T.effect_phase())),rows[3])
    @test_throws ErrorException T.missing_frontier_write(merge(program.program,(;phase=T.effect_phase(1))),rows[3])
    @test !any(y->get(y.program,:transport_version,0)==2,T.effect_invention_images(rows,(1,-1,-1);transport=true).images)
    @test !any(y->get(y.program,:transport_version,0)==2,learned([rows;example(4,3,false)]).images)
    for block in (3,4,8)
        a=example(5,block,false)
        act=Dict("id"=>1)
        obs=T.PublicObservation("test","case",[a.before],"NOT_FINISHED",0,2,act,[1,2],false)
        e=Dict("event_id"=>"e0","completion"=>"confirmed","sequence"=>1,"response_blob"=>"blob")
        input=T.freeze_effect_input((;event=e,observation=obs),act)
        direct=T.evaluate_effect_image(input,program;direct=true)
        if block==3
            repeated=T.PublicObservation("test","case",[UInt8[1 3 1 3 1 0]],"NOT_FINISHED",0,2,act,[1,2],false)
            frame=T.freeze_effect_input((;event=e,observation=repeated),act)
            at_once=T.evaluate_effect_image(frame,program;direct=true)
            one=T.evaluate_effect_image(frame,program;chunk=1)
            @test only(keys(one.table.rows))==(5,0,1)
            @test at_once.updates==one.updates==1
            @test T.same_relation(at_once.table,one.table)
        end
        @test length(direct.table.rows)==Int(block==3)
        for chunk in 1:6
            out=T.evaluate_effect_image(input,program;chunk)
            @test out.updates==Int(block==3)
            @test T.same_relation(out.table,direct.table)
        end
    end
end
