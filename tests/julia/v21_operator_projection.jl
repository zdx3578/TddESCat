using Test,TddESCat

@testset "冲突投影只读实发前缀，执行已发布修改器并按实收计损" begin
    T=TddESCat
    memory=T.OperatorMonitor()
    lookup=Ref(0)
    current=Ref{Any}((program=T.cover_modifier((:first,:only)),))
    function issue(i,advance,change;id=6,x=1,before="e$(i-1)")
        command=id==6 ? (6,x,2) : (id,-1,-1)
        parts=[(kind="learnt",mode=advance ? "write" : "stay",writes=collect(1:Int(advance)))]
        p=(;command,before,status="forecast",parts)
        j=T.project_operator(memory,T.freeze_operator_judgment(memory,p),p,repeat("a",64)) do
            lookup[]+=1
            current[]
        end
        event="e$i"
        r=(;event,status="abstained",changed=isnothing(change) ? nothing : Int(change))
        a=id==6 ? Dict("id"=>6,"x"=>x,"y"=>2) : Dict("id"=>id)
        pattern=(;event,before,windows=[])
        f=T.settle_operator_judgment(j,r,pattern,a)
        T.observe_operator!(memory,f)
        return f
    end
    @test isnothing(issue(1,false,false).projection)
    @test isnothing(issue(2,true,true).projection)
    @test lookup[]==0
    f=issue(3,true,true)
    p=f.projection
    @test p.events==["e1","e2"]
    @test p.route==:projection && p.call.mode==:modified && isempty(p.call.inner)
    @test p.call.answer.status==:covered && p.call.answer.selected==[1]
    @test only(p.call.answer.deletion)==(column=1,source=("e1","e2"))
    @test p.baseline.status==:unseparated && isnothing(p.external)
    @test f.projection_loss.selected==(numerator=0,denominator=1)
    @test f.projection_loss.external==f.projection_loss.history==(numerator=1,denominator=4)
    @test p.price.elapsed_ns>=0 && p.price.allocated>=0
    f=issue(4,false,true)
    @test lookup[]==2 && f.projection.call.mode==:modified
    @test f.projection.representative==1 && f.projection.version==2
    @test length(f.projection.call.answer.requirements)==2
    @test only(f.projection.call.answer.deletion).source==("e1","e2")
    @test f.projection_loss.selected==(numerator=1,denominator=1)
    f=issue(5,false,true)
    @test f.projection.call.answer.status==:unseparated && f.projection.route==:history
    @test f.projection_loss.selected==f.projection_loss.history
    @test isnothing(issue(6,true,true;id=2).projection)
    @test length(memory.prefix)==5 && length(memory.recent)==2
    @test isnothing(issue(7,false,false).projection)
    @test isnothing(issue(8,true,true;before="gap").projection)
    @test length(memory.prefix)==1
    issue(9,false,false)
    current[]=nothing
    f=issue(10,true,nothing)
    @test f.projection.call.mode==:original && f.projection.call.answer.selected==[1]
    @test isnothing(f.projection_loss.selected) && isempty(memory.prefix)
    issue(11,false,false;x=1)
    issue(12,false,true;x=2)
    current[]=(program=T.cover_modifier((:only,)),)
    f=issue(13,false,true;x=3)
    @test f.projection.call.answer.selected==[6] && isnothing(f.projection.internal)
    @test f.projection.route==:history && f.projection.call.mode==:modified
    @test isnothing(T.projection_modifier(nothing,Dict{String,String}(),nothing,Set{String}(),""))
end

@testset "多项区别的代表行只缩减计算，保留原顺序和首个删除证据" begin
    T=TddESCat
    plan=(solver=:original,rule=nothing)
    source=[("a","b"),("a","c"),("a","d")]
    @test T.projection_representative([[2,3],[1,3]])===nothing
    @test T.projection_representative([[1,2],[2],[2]])==2
    @test T.projection_representative([[1],[1,2],Int[]])===nothing
    @test T.projection_representative([Int[]])==1
    @test isnothing(T.projection_representative([]))
    @test_throws ArgumentError T.modified_cover_solve!(T.CoverSolves(),[[1,2],[2],[2]],source,
        plan,T.cover_modifier((:first,));representative=1)
    clauses=[[k for k in 1:3 if isodd(i>>(k-1))] for i in 0:7]
    for t in Iterators.product(clauses,clauses,clauses)
        rows=collect(t)
        expected=T.minimal_distinction_cover(rows;sources=source)
        rep=T.projection_representative(rows)
        for steps in ((:only,),(:first,),(:first,:only))
            memo=T.CoverSolves()
            program=isnothing(rep) ? nothing : T.cover_modifier(steps)
            answer=T.modified_cover_solve!(memo,rows,source,plan,program;representative=rep)
            @test answer==expected
            receipt=only(memo.receipts)
            edited=!isnothing(rep) && ((length(rows[rep])==1)==(first(steps)==:only))
            @test (receipt.mode==:modified)==edited
            if edited
                @test only(answer.deletion).source==source[1]
                @test isempty(receipt.inner)==(:only in steps)
                if !isempty(receipt.inner)
                    inner=only(receipt.inner).answer
                    @test only(inner.requirements).source==source[rep]
                end
            end
        end
    end
end
