using Test,TddESCat

@testset "首项通过也有合法比较，单元读数和原执行保持分开" begin
    T=TddESCat
    method=merge(T.base_cover_search(),(;lower=NamedTuple[]))
    grammar=(;version=1,programs=[(;op=:different,outer=:all,inner=:any)],sources=String[])
    method=merge(method,(;method=grammar,definition=T.response_digest(grammar)))
    need=[(;action=Dict("id"=>2))]
    source(name,menu)=(;event=name,menu,group="group"*name,before="input"*name,prior_group="prior"*name)
    # The first legal collection port also carries a 2. It is an
    # alternative account of the missing command, not the public menu.
    one=[merge(source("a",Int[]),(alternatives=[2,3,4],))]
    two=[source("b",[2,3,4])]
    agree=[source("c",[3,4])]
    raw(x;kwargs...)=T.discover_preservation(method,need,x;method_pairs=true,kwargs...)
    bare(x)=T.discover_preservation(method,need,x)
    first_try=raw(one)
    @test first_try.result==bare(one).result
    @test first_try.audit.paths==bare(one).audit.paths
    @test first_try.audit.pairs.reads==[2]
    alt,rec=first_try.audit.pairs.alternatives
    @test alt.field==:quantifier && alt.mode==:after_freeze && !alt.accepted && alt.reads==[1]
    @test alt.conflict==(row=1,column=1,actual=false)
    @test rec.mode==:primary && rec.attempt==1 && !rec.accepted && isempty(rec.reads)
    usual=raw(two)
    @test usual.audit.pairs.reads==[2,1]
    @test all(a->a.mode==:primary,usual.audit.pairs.alternatives)
    tied=raw(agree)
    @test first(tied.audit.pairs.alternatives).accepted
    @test first(tied.audit.pairs.alternatives).reads==[2]
    function prior(rows...)
        tasks=[(;cohort=string(i),needs=need,strategies=s) for (i,s) in pairs(rows)]
        methods=[(;cohort=string(i),audit=raw(s).audit) for (i,s) in pairs(rows)]
        return T.parse_json(T.JSON.json((;id="old",end_step=4,phase="settled",preservation_problems=tasks,
            discovery=(;version=5,method_pair_version=1,learning="generated",methods))))
    end
    learned=raw(two;previous=prior(one),cohort="new")
    w=only(r for r in learned.audit.rewrite.order.material.witnesses if r.field=="quantifier")
    @test w.preferred=="any" && isnothing(w.rejected) && w.probe.mode=="after_freeze"
    @test raw(one;previous=prior(two),cohort="new").audit.rewrite.order.material.witnesses[1].preferred=="all"
    reversed=raw([source("d",[2,4])];previous=prior(two),cohort="new")
    @test length(reversed.audit.paths)==1 && all(a->a.mode==:after_freeze,reversed.audit.pairs.alternatives)
    @test reversed.result==T.preservation_problem(need,[source("d",[2,4])])
    @test raw(two;previous=prior(one,agree),cohort="new").audit.primary==:learned_order
    conflict=raw(agree;previous=prior(one,two),cohort="new")
    @test conflict.audit.rewrite.status==:incompatible && conflict.audit.primary==:default_order
    @test T.learn_method_order(method,prior(one),"new",one).status==:insufficient_history
    altered=prior(one)
    altered["discovery"]["methods"][1]["audit"]["pairs"]["alternatives"][1]["alternative"]="any"
    @test_throws ErrorException T.learn_method_order(method,altered,"new",two)
    interrupted=raw(two;max_work=1)
    @test interrupted.audit.status==:work_limit && interrupted.audit.pairs.reads==[2]
    @test isempty(interrupted.audit.pairs.alternatives)
    restricted=raw(agree;generator=T.cover_generator(quantifiers=(:any,),recoveries=(:requirement,)))
    @test all(p->p.mode==:unavailable && isnothing(p.accepted),restricted.audit.pairs.alternatives)
    @test raw([source("e",Int[])]).audit.pairs.reads==[0,0]
    # Optional vector for the independent verifier, including a
    # deliberately interrupted main search.
    if length(ARGS)==1
        ispath(only(ARGS)) && error("Audit path already exists")
        open(only(ARGS),"w") do io
            for (s,run) in ((one,first_try),(two,usual),(agree,tied),(two,interrupted),(agree,restricted))
                println(io,T.JSON.json((problem=(;needs=need,strategies=s,run.result...),run.audit)))
            end
            for (streams,s) in (((one,),two),((two,),one),((one,two),agree),((two,),[source("d",[2,4])]))
                previous=prior(streams...)
                run=raw(s;previous,cohort="new")
                current=(;id="current",start_step=5,phase="settled",
                    preservation_problems=[(;cohort="new",needs=need,strategies=s,run.result...)],
                    discovery=(;version=5,method_pair_version=1,learning="generated",methods=[(;cohort="new",run.audit)]))
                println(io,T.JSON.json((;previous,current)))
            end
        end
    end
end
