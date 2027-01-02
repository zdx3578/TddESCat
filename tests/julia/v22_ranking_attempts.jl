module SparseRankingTests

using TddESCat,Test
const T=TddESCat

function example(demand)
    columns=Dict{Int,Vector{String}}()
    votes=NamedTuple[(action=(1,-1,-1),attempts=NamedTuple[])]
    for x in 1:3
        attempts=T.ranking_attempts(columns,6,9,demand)
        for i in 1:9
            version="mechanism-"*string(i,pad=64)
            T.bind_attempt!(attempts,i,version)
            seen=i==x || i==x+1
            retired=seen ? [(;reason="withdrawn")] : ()
            source=demand ? Ref{Any}(seen ? (rows=["分歧\x7f"],) : nothing) : nothing
            T.record_attempt!(attempts,version,(),retired,nothing,(0,0),Int(seen);demand=source,slot=i)
        end
        push!(votes,(;action=(6,x,1),attempts))
    end
    Dict{String,Any}("command_id"=>"c000000003","before_ref"=>"prior","count_branch_demand_version"=>Int(demand),
        "scalar_work"=>(version=2,before="prior",competition=votes),"scalar_supplement"=>(work=(competition=votes[1:1],),))
end
@testset "稀疏归档保留声明位置和空值约定，读回前核对命令、列与计数" begin
    mktempdir() do directory
        store=T.RunStore(directory)
        filename="c000000003.json"
        for demand in (false,true)
            record=example(demand)
            logical=T.parse_json(T.JSON.json(record))
            hash=T.write_public_decision(store,filename,record)
            path=T.store_path(store,"decisions",filename)
            @test hash==T.content_hash_file(path)
            @test T.parse_json(T.JSON.json(record))==logical
            raw=T.read_json(path)
            @test raw["scalar_supplement"]==logical["scalar_supplement"]
            @test haskey(raw["scalar_work"],"attempt_storage")
            @test T.read_public_decision(store,filename)==logical
            @test T.expand_ranking_attempts(raw)==logical
            @test T.expand_ranking_attempts(logical)===logical
            @test T.pack_ranking_attempts(logical)===logical
            @test_throws ErrorException T.pack_ranking_attempts(raw)
            restored=T.expand_ranking_attempts(raw)
            a,b=restored["scalar_work"]["competition"][2:3]
            @test a["attempts"][9]!==b["attempts"][9]
            @test haskey(a["attempts"][9],"demand")==demand
            a["attempts"][1]["withdrawn"]=0
            @test raw==T.read_json(path)
            for edit in (
                    (r,w,v,g)->r["before_ref"]="changed",
                    (r,w,v,g)->r["command_id"]="changed",
                    (r,w,v,g)->r["count_branch_demand_version"]=Int(!demand),
                    (r,w,v,g)->delete!(w,"attempt_storage"),
                    (r,w,v,g)->pop!(w["attempt_storage"]["versions"]),
                    (r,w,v,g)->w["attempt_storage"]["codec"]="other",
                    (r,w,v,g)->v[2]["action"][2]=v[3]["action"][2],
                    (r,w,v,g)->v[2]["attempts"]=[],
                    (r,w,v,g)->reverse!(g["slots"]),
                    (r,w,v,g)->g["slots"][1]=true,
                    (r,w,v,g)->pop!(g["rows"]),
                    (r,w,v,g)->g["rows"][1]["attempted"]=true,
                    (r,w,v,g)->g["rows"][1]["protected"]=1,
                    (r,w,v,g)->g["rows"][1]["demand"]=nothing,
                    (r,w,v,g)->g["rows"][1]["version"]=g["rows"][2]["version"])
                bad=deepcopy(raw)
                w=bad["scalar_work"]
                v=w["competition"]
                edit(bad,w,v,v[2]["attempts"])
                @test_throws ErrorException T.expand_ranking_attempts(bad)
            end
        end
    end
end

function case(n=12)
    frame=zeros(UInt8,32,32)
    points=[(x,y) for x in 1:3:29 for y in 1:3:29]
    for (i,(x,y)) in pairs(points)
        frame[y+1,x+1]=UInt8(i%14+1)
    end
    groups=T.public_components(frame)
    obs=T.PublicObservation("fixture","prefix",[frame],"NOT_FINISHED",0,1,Dict("id"=>1),[2,6],false)
    k=T.OnlineKnowledge()
    for i in 1:n
        point=points[mod1(i,end)]
        support=copy(T.point_component(groups,point))
        effect=T.EffectModel(:translation,T.shape_template(support),nothing,[2,0],T.ColorCell[],false)
        scope=T.ClickBinding(support,point,false)
        id=string("trial-",i)
        rule=T.JointMechanism(id,6,[effect],[id],"train-"*id,T.Pixel[],T.Pixel[],UInt8[],nothing,nothing,scope)
        condition=T.GuardSearch(T.MotionPredicate[],[id],String[],String[],true,true,1)
        push!(k.active,T.ActiveMechanism(rule,condition,String[],String[]))
    end
    (;k,obs)
end
function rank(data,m)
    T.ranked_public_actions(data.k,data.obs,[1],Dict(),m;guard_source="prior",
        scalar_work_version=2,meter_activation=3)
end

@testset "空计量槽按排名共享，撤证、休眠、保护及缺答仍按真实序号保存" begin
    columns=Dict{Int,Vector{String}}()
    a=T.ranking_attempts(columns,6,7,true)
    b=T.ranking_attempts(columns,6,7,true)
    @test_throws ErrorException T.ranking_attempts(columns,6,8,true)
    rows=NamedTuple[]
    empty_demand=Ref{Any}(nothing)
    for i in 1:7
        v="v$i"
        T.bind_attempt!(a,i,v)
        T.bind_attempt!(b,i,v)
        active=i==3 ? [(;id="a")] : ()
        retired=i==4 ? [(;cause="x")] : ()
        demand=i==6 ? Ref((partition=Dict("count"=>1),)) : empty_demand
        tried=length(active)+length(retired)
        T.record_attempt!(a,v,active,retired,nothing,(0,0),tried;demand,slot=i)
        T.record_attempt!(rows,v,active,retired,nothing,(0,0),tried;demand)
    end
    @test a.versions===b.versions
    @test collect(a)==rows
    @test T.JSON.json(a)==T.JSON.json(rows)
    @test a.slots==[3,4,6] && a.rows==rows[[3,4,6]]
    @test all(r->isnothing(r.demand) && r.attempted==0,b)
    @test collect(T.recorded_attempt_pairs(a))==[(i,rows[i]) for i in a.slots]
    @test T.recorded_attempts(a)===a.rows
    @test T.recorded_attempts(rows)===rows
    @test T.recorded_attempt_pairs(rows)==pairs(rows)
    @test_throws ErrorException T.bind_attempt!(a,1,"changed")
    @test_throws ErrorException T.save_attempt!(a,4,rows[4])
    @test_throws ErrorException T.save_attempt!(a,7,rows[6])
    @test_throws BoundsError a[8]
    @test_throws ErrorException T.record_attempt!(a,"v7",(),(),nothing,(0,0),1;demand=empty_demand,slot=7)
    c=T.ranking_attempts(Dict{Int,Vector{String}}(),6,1,false)
    T.bind_attempt!(c,1,"v1")
    @test !haskey(c[1],:demand)
    @test_throws ErrorException T.save_attempt!(c,1,rows[1])
    T.save_attempt!(c,1,(version="v1",attempted=4,active=2,withdrawn=1,dormant=1,protected=1,programs=1,aliases=1))
    @test only(c).dormant==only(c).aliases==only(c).protected==1
    @test_throws ErrorException T.ranking_disagreement(();work=T.ScalarWork("prior",2),
        action=Dict("id"=>2),attempts=a)
end

@testset "逐点击缺项与原有整表相同，保留其它命令、选中预测与补算" begin
    data=case()
    decision=rank(data,9)
    record=Dict{String,Any}("scalar_work"=>decision.scalar_work,"before_ref"=>decision.scalar_work.before,
        "command_id"=>"c000000003")
    encoded=T.parse_json(T.JSON.json(T.pack_ranking_attempts(record)))
    @test haskey(encoded["scalar_work"],"attempt_storage")
    @test T.expand_ranking_attempts(encoded)==T.parse_json(T.JSON.json(record))
    votes=filter(r->r.action[1]==6,decision.scalar_work.competition)
    @test length(votes)==9
    @test all(x->length(x.attempts)==length(data.k.active),votes)
    @test all(x->x.attempts isa T.RankingAttempts,votes)
    @test all(x->x.attempts.versions===votes[1].attempts.versions,votes)
    @test all(x->first(x.attempts.versions)==T.active_id(first(data.k.active)),votes)
    @test all(x->x.attempts.slots==findall(g->!iszero(g.attempted),x.attempts),votes)
    @test sum(x->length(x.attempts.rows),votes)<length(data.k.active)*length(votes)
    for item in decision.ranked
        direct=decision.evaluate_action(item.action)
        @test item==direct
    end
    late=decision.supplement(Dict("id"=>6,"x"=>31,"y"=>31))
    @test all(x->iszero(x.attempted),only(late.record.work.competition).attempts)
    @test late.item==decision.evaluate_action(late.item.action)
    @test length(decision.scalar_work.competition)==length(votes)+1
end

@testset "初始选项都无模型时仍能追加和替换携带模型的候选" begin
    data=case(1)
    decision=rank(data,0)
    @test !isempty(decision.ranked) && all(r->isnothing(r.chosen),decision.ranked)
    initial=copy(decision.ranked)
    competition=deepcopy(decision.scalar_work)
    click=Dict("id"=>6,"x"=>1,"y"=>1)
    extra=decision.supplement(click)
    @test all(r->r.action!=click,initial)
    for version in (1,2)
        chosen=(model=only(data.k.active),version=version)
        item=merge(extra.item,(;chosen))
        # Reproduce the narrow vector built by an untyped comprehension.
        @test_throws ErrorException push!([first(initial)],item)
        tracked=merge(decision,(supplement=action->(;item,extra.record),))
        @test T.selected_scalar_supplement!(tracked,click)==extra.record
        @test only(filter(r->r.action==click,decision.ranked)).chosen===chosen
        @test filter(r->r.action!=click,decision.ranked)==initial
        @test decision.scalar_work==competition
    end
end

end
