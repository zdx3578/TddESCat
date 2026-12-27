using Test, Random
include(joinpath(@__DIR__,"../../julia/TddESCat/src/AdjacentEffects.jl"))
const Effects=AdjacentEffects
include(joinpath(@__DIR__,"../bench/v22_test_kernel.jl"))
@testset "incomparable read programs" begin
    inputs=[Effects.QuotientInput((6,column,3),(6,4,3),(0,0),1,1,zeros(UInt8,8,8))
        for column in [2,3,5,6]]
    axis=Effects.quotient_axis(inputs,(:displacement,:identity,nothing))
    children=Effects.coarsen_quotient_axis(axis,inputs,Vector{Int}[])
    @test any(item->item.column==[1,1,2,2],children)
    @test any(item->item.column==[1,2,2,1],children)
end

# Independent per-program traversal of the original observations.
# Within one axis, recurse towards coarser forms while keeping the same
# joint purpose. Equal finite partitions share proofs, not their algorithms.
function reference_descend!(solutions,selection,alternatives,answers,seen,checks,steps=Effects.QuotientSteps())
    identity=Tuple(axis.program for axis in selection)
    identity in seen && return
    push!(seen,identity)
    expanded=false
    for (position,axis) in pairs(selection)
        children=get(alternatives,axis.program[1],Effects.QuotientAxis[])
        for child in children
            child.column===axis.column && continue
            Effects.quotient_step!(steps,axis.column,child.column).strict || continue
            candidate=copy(selection)
            candidate[position]=child
            key=Tuple(item.column for item in candidate)
            sufficient=get!(checks,key) do
                Effects.quotient_conflict(key,answers)==(0,0)
            end
            sufficient || continue
            expanded=true
            reference_descend!(solutions,candidate,alternatives,answers,seen,checks,steps)
        end
    end
    expanded || push!(solutions,selection)
end

function crossed_click_samples(E)
    samples=E.QuotientSample[]
    frame=zeros(UInt8,8,8)
    for (x,y) in ((1,1),(1,2),(2,1),(2,2),(3,3),(4,3)), previous in 1:2, repetition in 1:2
        input=E.QuotientInput((6,x,y),(previous,-1,-1),(-1,-1),0,1,frame)
        color=xor(x<=2,previous==1) ? 1 : 2
        n=length(samples)
        push!(samples,E.QuotientSample(input,E.Edit[(0,0,0,color)],"p$n","e$n"))
    end
    samples
end

@testset "每一条递归边都是当前划分的真商" begin
    # Independent oracle on all partitions of up to five observations.
    # Repeated observations, relabelled aliases and equal counts occur here.
    steps=Effects.QuotientSteps()
    partitions=[Int[1]]
    for n in 1:5
        for parent in partitions, child in partitions
            expected=all(parent[i]!=parent[j] || child[i]==child[j] for i in 1:n for j in 1:i)
            strict=expected && any(parent[i]!=parent[j] && child[i]==child[j] for i in 1:n for j in 1:i)
            edge=Effects.quotient_step!(steps,parent,child)
            @test edge.strict==strict
            i,j=edge.witness
            @test expected ? (i,j)==(0,0) : 1<=i<j<=n && parent[i]==parent[j] && child[i]!=child[j]
            @test Effects.quotient_step!(steps,10 .- parent,3 .* child).strict==strict
        end
        partitions=[[p;v] for p in partitions for v in 1:maximum(p)+1]
    end
    @test_throws DimensionMismatch Effects.quotient_step!(steps,[1,2],[1])
    # Split a valid projection on new evidence, then remove the counterexample.
    @test Effects.quotient_step!(steps,[1,2,3,4],[1,1,2,2]).strict
    @test Effects.quotient_step!(steps,[1,2,3,4,1],[1,1,2,2,2]).witness==(1,5)
    @test Effects.quotient_step!(steps,[1,2,3,4],[1,1,2,2]).strict
end

@testset "不可比的祖先不能复用另一条边的资格，等价程序保留各自身份" begin
    axis(name,values)=Effects.QuotientAxis((:click,name,nothing),Any[values...],values)
    root=axis(:identity,[1,2,3,4,5,6])
    x=axis(:column,[1,1,2,2,3,4])
    y=axis(:row,[1,2,1,2,3,3])
    other=axis(:side,copy(x.column))
    top=axis(:direction,[1,1,1,1,2,2])
    for order in ([x,y,other],[y,other,x])
        steps=Effects.QuotientSteps()
        answers=[1,1,1,1,2,2]
        found=Vector{Effects.QuotientAxis}[]
        checks=Dict{Tuple,Bool}()
        reference_descend!(found,[root],Dict(:click=>order),answers,Set{Any}(),checks,steps)
        @test Set(only(row).program[2] for row in found)==Set([:column,:row,:side])
        @test length(checks)==2
        @test steps[(root.column,y.column)].strict && !steps[(x.column,y.column)].strict
        # A real common coarsening still suppresses finer leaves.
        empty!(found)
        reference_descend!(found,[root],Dict(:click=>[order;top]),answers,Set{Any}(),checks,steps)
        @test only(only(found)).program==top.program
        # A genuine quotient must still answer the task.
        empty!(found)
        reference_descend!(found,[x],Dict(:click=>[top]),x.column,Set{Any}(),Dict{Tuple,Bool}(),steps)
        @test only(only(found)).program==x.program
    end
end

@testset "共享投影只限当次输入，反证与动作许可仍逐条检查" begin
    E=Effects
    input=E.QuotientInput((2,-1,-1),(1,-1,-1),(0,0),0,1,UInt8[3 4])
    scan=E.QuotientBindingScan(input)
    for n in (65,300,3,64,5)
        # The exact same historical values can have different answers on
        # a new frame. Reusing a projected support must never hide a split.
        values=Any[fill(3,n-2);4;4]
        column=Int[fill(1,n-2);2;2]
        makeaxis(i)=E.QuotientAxis((:public_cell,:at,i),values,column)
        a,b=makeaxis(1),makeaxis(2)
        proof=(classes=column,table=[1,2],witness=(0,0))
        answers=[[(0,0,3,1)],[(0,0,3,2)]]
        rule(axis)=E.QuotientRule(:port,[axis],proof,answers,BitSet(),String[],fill(2,n))
        x,y=rule(a),rule(b)
        first_binding=E.bind_quotient(x,scan)
        other=E.bind_quotient(y,scan)
        @test other.support==2 && other.representative==n-1 && other.answer==answers[2]
        @test E.bind_quotient(x,scan)==first_binding
        if n==3
            @test isnothing(first_binding)
        else
            @test first_binding.support==n-2 && first_binding.answer==answers[1]
            @test first_binding.identity[4]==(3,) && other.identity[4]==(4,)
        end
        denied=rule(b)
        fill!(denied.kinds,1)
        @test isnothing(E.bind_quotient(denied,scan))
        denied.kinds[end]=2
        @test E.bind_quotient(denied,scan)==other
        push!(denied.unresolved,n-1)
        @test isnothing(E.bind_quotient(denied,scan))
        @test E.bind_quotient(y,scan)==other
        @test isnothing(E.bind_quotient(rule(makeaxis(3)),scan))
        joint=E.QuotientRule(:port,[a,b],proof,answers,BitSet(),String[],y.kinds)
        @test isnothing(E.bind_quotient(joint,scan))
        root=E.QuotientRule(:port,E.QuotientAxis[],
            (classes=ones(Int,n),table=[1],witness=(0,0)),answers,BitSet(),String[],y.kinds)
        @test E.bind_quotient(root,scan).support==n
        input2=E.QuotientInput(input.command,input.previous,(0,0),0,1,UInt8[4 3])
        @test E.bind_quotient(x,input2).answer==answers[2]
    end
end

include(joinpath(@__DIR__,"../bench/v22_adjacent_reference.jl"))
with_test_kernel(only(ARGS)) do worker
    @testset "按命令重建独占目标、全部对照与撤去区分的改选" begin
        test_adjacent_decision(worker)
        Base.ScopedValues.with(Effects.ACTIVE_QUOTIENT=>worker) do
            unbound=Effects.Memory(;quotient=nothing)
            @test_throws "Missing worker for live adjacent control" Effects.choose(unbound,UInt8[1 2],[(1,-1,-1)])
        end
    end
    @testset "同一点击上的商读数逐层反查，复用几何不复用资格" begin
        E=Effects
        one(offset,chain...)=(;program=(:relative_cell,:click,offset,chain...))
        profile(prior,axes,values)=(;prior,rule=(;axes),values)
        a=Dict(4=>9,5=>7,6=>9,8=>10)
        b=Dict(9=>8,7=>8,10=>6)
        c=Dict(4=>3,8=>3,6=>2)
        p=profile(0,[one((1,0),a,b)],(8,))
        p2=profile(0,[one((1,0),copy(a),copy(b))],(8,))
        q=profile(0,[one((1,0),a,b),one((1,0),c)],(8,3))
        r=profile(0,[one((1,0),a,b),one((1,0))],(8,8))
        t=profile(0,[one((-1,0),a,b),one((1,0))],(8,8))
        u=profile(0,[one((0,0),a)],(9,))
        frame=UInt8[0 4 0 6 0 5 0 8 0;0 4 0 1 0 7 0 0 0]
        profiles=[p,p2,q,r,t,u]
        function check(screen,obligations,attempts=Dict(),permitted=nothing)
            result=E.quotient_click_images(worker,screen,obligations,attempts,permitted)
            for (i,record) in pairs(obligations)
                expected=E.Address[]
                for cell in CartesianIndices(screen)
                    screen[cell]==record.prior || continue
                    point=(cell[2]-1,cell[1]-1)
                    command=(6,point...)
                    (haskey(attempts,command) || !isnothing(permitted) && command ∉ permitted) && continue
                    v=E.QuotientInput(command,(1,-1,-1),(0,0),0,1,screen)
                    all(E.quotient_read(v,j.program)==x for (j,x) in zip(record.rule.axes,record.values)) || continue
                    push!(expected,point)
                end
                @test result.matches[result.binding[i]].origins==expected
            end
            result
        end
        result=check(frame,profiles)
        @test result.binding==[1,1,2,3,4,5] && length(result.matches)==5
        @test result.columns==3
        @test result.matches[1].origins==[(0,0),(0,1),(2,0),(4,0)]
        @test result.matches[2].origins==[(0,0),(0,1)]
        @test isempty(result.matches[3].origins) && isempty(result.matches[5].origins)
        @test result.matches[4].origins==[(6,0)]
        @test sum(m.seeds for m in result.matches)<length(frame)*length(result.matches)
        check(frame,profiles,Dict((6,0,0)=>0,(1,-1,-1)=>2,(6,99,99)=>1))
        check(frame,profiles,Dict((6,0,1)=>1),[(6,4,0),(6,4,0),(6,0,1),(6,8,0)])
        check(frame,profiles,Dict(),[])
        rng=MersenneTwister(163)
        for n in 1:40
            screen=rand(rng,UInt8[0,0,1,4,5,6,7,8],mod1(n,5),mod1(n,9))
            check(screen,profiles,Dict((6,0,0)=>1))
        end
    end
    @testset "签发时冻结容量，读数不修改学习器" begin
        memory=Effects.Memory(;quotient=worker)
        learner=memory.quotient
        learner.counts[:family_edges]=2
        snapshot=Effects.capacity_reading(memory,"first",(6,4,3))
        @test snapshot.command==(6,4,3) && snapshot.before=="first"
        @test snapshot.quotient.work["family_edges"]==2
        @test snapshot.native.session==worker.session
        @test sum(values(snapshot.native.operations);init=0)==snapshot.native.sequence
        @test sum(values(snapshot.native.modes);init=0)==get(snapshot.native.operations,"authority",0)
        @test snapshot.quotient.endpoint_rules==snapshot.quotient.member_rules==0
        @test isempty(learner.samples) && isempty(learner.trials)
        learner.counts[:family_edges]+=1
        @test snapshot.quotient.work["family_edges"]==2
        @test isnothing(Effects.capacity_reading(Effects.Memory(;quotient=nothing),"first",(1,-1,-1)).quotient)
    end
    @testset "并列反例轴保留独立来源并递归投影到共同用途" begin
        E=Effects
        samples=E.QuotientSample[]
        for (i,row) in enumerate(((0,8,2),(1,9,3),(2,8,4),(1,7,3)))
            frame=UInt8[9 row[1] row[2] row[3]]
            input=E.QuotientInput((2,-1,-1),(1,-1,-1),(0,0),0,1,frame)
            push!(samples,E.QuotientSample(input,[(0,0,9,isodd(i) ? 1 : 2)],"b$i","e$i"))
        end
        inputs=[s.input for s in samples]
        origins=E.primitive_quotient_axes(inputs)
        @test E.invent_quotient_axes!(origins,inputs,[1,2,1,2])==3
        added=filter(E.is_invented_read,origins)
        @test getproperty.(added,:program)==[(:public_cell,:at,i) for i in 2:4]
        @test added[1].column==added[3].column!=added[2].column
        @test !E.quotient_step!(E.QuotientSteps(),added[1].column,added[2].column).strict
        learning=E.QuotientLearning(worker)
        rules=E.QuotientRule[]
        E.fit_quotient!(learning,samples,:screen,rules)
        @test length(rules)==3 && learning.counts[:invented_reads]==3
        @test learning.counts[:projection_checks]>0 && learning.counts[:invented_coarsenings]==3
        @test learning.counts[:proof_diagrams]==1 && learning.counts[:search_unique_columns]==2
        for (i,rule) in enumerate(rules)
            axis=only(rule.axes)
            @test axis.program[1:3]==added[i].program
            @test axis.column==[1,2,1,2]
            @test E.quotient_step!(E.QuotientSteps(),added[i].column,axis.column).strict
            @test [E.quotient_read(x,axis.program) for x in inputs]==axis.values
            @test E.bind_quotient(rule,first(inputs)).support==2
            unknown=deepcopy(first(inputs))
            unknown.frame[i+1]=42
            @test isnothing(E.bind_quotient(rule,unknown))
            @test count(r->!isnothing(E.bind_quotient(r,unknown)),rules)==2
        end
        @test length(Set(E.bind_quotient(r,first(inputs)).identity for r in rules))==3
        # A later collision at another site must still open a second round.
        xs=[E.QuotientInput((2,-1,-1),(1,-1,-1),(0,0),0,1,UInt8[a a b])
            for (a,b) in ((0,0),(1,0),(0,1),(1,1))]
        roots=E.primitive_quotient_axes(xs)
        @test E.invent_quotient_axes!(roots,xs,[1,2,2,1],learning)==3
        @test [a.program[3] for a in roots if E.is_invented_read(a)]==[1,2,3]
    end
    @testset "相对格点商重绑时以原始颜色反求整组动作" begin
        E=Effects
        learning=E.QuotientLearning(worker)
        records=E.QuotientSample[]
        for (i,c) in enumerate((4,5,6,5))
            input=E.QuotientInput((6,0,0),(1,-1,-1),(0,0),0,1,UInt8[0 c])
            push!(records,E.QuotientSample(input,[(0,0,-1,isodd(i) ? 1 : 256)],"b$i","e$i"))
        end
        rules=E.QuotientRule[]
        E.fit_quotient!(learning,records,:port,rules)
        rule=only(rules)
        axis=only(rule.axes)
        @test axis.program[1:3]==(:relative_cell,:click,(1,0))
        @test axis.column==[1,2,1,2] && learning.counts[:projection_checks]>0
        input=first(records).input
        scope=(E.quotient_scope(input),:point,-1,-1)
        learning.members.rules[scope]=rules
        learning.members.samples[scope]=records
        memory=(quotient=learning,previous=(endpoint=E.Edit[],windows=[1],command=input.previous))
        frame=UInt8[0 4 0 6 0 5 0 8 0]
        @test isempty(E.quotient_click_candidates(memory,frame,Dict()))
        binding=E.bind_quotient(rule,input)
        learning.trials[(scope,0,binding.identity)]=(1,0)
        candidates=E.quotient_click_candidates(memory,frame,Dict())
        @test [c.command for c in candidates]==[(6,0,0),(6,2,0)]
        @test [c.witness.reading for c in candidates]==[4,6]
        @test [c.witness.source for c in candidates]==["e1","e3"]
        @test all(c->c.witness.alternate==5 && c.witness.support==2,candidates)
        @test only(E.quotient_click_candidates(memory,frame,Dict((6,0,0)=>1))).witness.reading==6
        learning.trials[(scope,0,binding.identity)]=(1,1)
        @test isempty(E.quotient_click_candidates(memory,frame,Dict()))
    end
    @testset "在展开别名乘积前共享支持检查和作用证明" begin
        E=Effects
        function block(nx,ny,n)
            x=repeat([1,1,2,2],n)
            y=repeat([1,2,1,2],n)
            answers=repeat([1,2,2,1],n)
            axes=[E.QuotientAxis((:public_cell,:at,i),Any[col...],col)
                for i in 1:nx+ny for col in (i<=nx ? x : y,)]
            solver=E.QuotientLearning(worker)
            search=E.partition_search(worker,[axis.column for axis in axes],answers)
            @test search.unique_columns==2 && length(search.solutions)==1
            products=E.quotient_frontier!(solver,axes,Dict(),answers,search;fit=true)
            @test solver.counts[:joint_blocks]==1
            products,solver.counts
        end
        # All 1,000,000 programs here have only singleton observed classes.
        empty,counts=block(1000,1000,1)
        @test isempty(empty) && counts[:unsupported_programs]==1_000_000
        @test !haskey(counts,:proof_diagrams)
        supported,counts=block(3,4,2)
        @test length(supported)==12 && counts[:shared_programs]==11
        @test counts[:proof_diagrams]==1
        @test all(p->last(p)===last(first(supported)),supported)
        @test [Tuple(a.program[3] for a in axes) for (axes,_) in supported]==[(i,j) for i in 1:3 for j in 4:7]
    end

    @testset "终端真商保留同族全部直接父边，证明逐行复合且不转授" begin
        E=Effects
        learning=E.QuotientLearning(worker)
        makeaxis(n,v)=E.QuotientAxis((:public_cell,:at,n),Any[v...],v)
        columns=[collect(1:6),[1,1,2,2,3,4],[1,2,1,2,3,3],[1,1,1,1,2,2]]
        root=makeaxis(1,columns[1])
        twin=makeaxis(2,columns[1])
        leaf=makeaxis(5,columns[4])
        left=makeaxis(3,columns[2])
        right=makeaxis(4,columns[3])
        alt=Dict(1=>[left,right,leaf,makeaxis(6,columns[2])],2=>[makeaxis(7,columns[4])])
        search=(;solutions=[(;aliases=[[1,2]])])
        result=collect(E.quotient_frontier!(learning,[root,twin],alt,columns[4],search;fit=true))
        @test length(result)==2
        a,b=[only(first(p)) for p in result]
        @test a.program==leaf.program && b.program==(:public_cell,:at,7)
        @test [length(a.steps),length(b.steps)]==[4,1]
        @test learning.counts[:maximum_quotient_depth]==2
        @test learning.counts[:edge_diagrams]==5
        @test all(edge->edge.table[edge.parent]==edge.child,[a.steps;b.steps])
        @test all(edge->length(unique(edge.table))<length(edge.table),[a.steps;b.steps])
        @test only(b.steps).from==[twin.program] && only(b.steps).to==[b.program]
        @test all(e->twin.program ∉ e.from && b.program ∉ e.to,a.steps)
        @test Set(only(e.to for e in a.steps if e.child==left.column))==Set([left.program,(:public_cell,:at,6)])
        @test all(p->last(p).table[last(p).classes]==columns[4],result)
        @test last(first(result))===last(last(result))
        for step in a.steps
            step.parent==root.column || continue
            child=only(e for e in a.steps if e.parent==step.child)
            @test child.table[step.table]==only(b.steps).table
        end
        ids=Dict(v=>i for (i,v) in pairs(columns))
        families=[[root,left,right,leaf],[twin,alt[2][1]]]
        decode(links)=E.quotient_paths!(learning,families,columns,ids,[zeros(Int,6);links])
        @test_throws ErrorException decode([1,1,2,4])
        @test_throws ErrorException decode([1,2,1,2])
        @test_throws ErrorException decode([2,1,1,2,1,1,2])
        _,attach=decode([2,1,1,2,1,2,3])
        @test_throws ErrorException attach((1,1,right))
        @test_throws ErrorException attach((1,1,leaf))
        # A full joint key that becomes ambiguous when one component is
        # replaced must never turn a valid single-axis map into a policy.
        x=makeaxis(1,[1,1,2,2,3,3,4,4])
        y=makeaxis(2,[1,2,1,2,1,2,1,2])
        z=makeaxis(3,[1,1,1,1,2,2,2,2])
        category=[1,2,2,1,1,2,2,1]
        probe=(;solutions=[(;aliases=[[1],[2]])])
        accepted=E.quotient_frontier!(learning,[x,y],Dict(1=>[z]),category,probe)
        @test only(accepted)==[x,y]
    end

    @testset "原生逐层投影与逐项展开得到同一批有序程序" begin
        E=Effects
        learning=E.QuotientLearning(worker)
        axis(name,id,values)=E.QuotientAxis((name,:read,id),Any[values...],E.quotient_codes(values))
        partitions=[Int[1]]
        for n in 1:5
            for parent in partitions, child in partitions
                # One seed, deliberately admitting constant readings as
                # well. Every replacement suffices for this purpose.
                a,b=axis(:root,0,parent),axis(:root,1,child)
                alt=Dict(1=>[b])
                source=(;solutions=[(;aliases=[[1]])])
                result=E.quotient_frontier!(learning,[a],alt,ones(Int,n),source)
                refines=all(parent[i]!=parent[j] || child[i]==child[j] for i in 1:n for j in 1:i)
                merges=any(parent[i]!=parent[j] && child[i]==child[j] for i in 1:n for j in 1:i)
                @test only(only(result))===(refines && merges ? b : a)
            end
            partitions=[[p;v] for p in partitions for v in 1:maximum(p)+1]
        end

        # The same observed partition can have families with entirely
        # different admissible descendants. Compare exact program order,
        # including repeats of a column, against direct exhaustive traversal.
        function compare(axes,alt,y)
            search=E.partition_search(worker,[a.column for a in axes],y)
            expected=Vector{E.QuotientAxis}[]
            seen=Set{Any}()
            for key in E.materialize_minima(search)
                reference_descend!(expected,axes[key],alt,y,seen,Dict{Tuple,Bool}())
            end
            families=Dict(i=>alt[a.program[1]] for (i,a) in pairs(axes))
            actual=E.quotient_frontier!(learning,axes,families,y,search)
            @test actual==expected
        end
        rng=MersenneTwister(1227)
        for _ in 1:160
            n=rand(rng,4:11)
            samples=[rand(rng,1:rand(rng,2:6),n) for _ in 1:3]
            y=E.quotient_codes(rand(rng,1:2,n))
            axes=[axis(Symbol("root",i),0,samples[j]) for (i,j) in enumerate((1,2,1,3,2))]
            alternatives=Dict{Symbol,Vector{E.QuotientAxis}}()
            for a in axes
                field=first(a.program)
                options=E.QuotientAxis[]
                for j in 1:rand(rng,0:4)
                    col=rand(rng,1:rand(rng,1:4),maximum(a.column))[a.column]
                    push!(options,axis(field,j,col))
                end
                push!(options,axis(field,5,rand(rng,samples)))
                alternatives[field]=options
            end
            compare(axes,alternatives,y)
            compare(reverse(axes),Dict(k=>reverse(v) for (k,v) in alternatives),y)
        end
    end
    @testset "横纵读数并列保留、分别换位并在答案相反时拒绝签发" begin
        E=Effects
        samples=crossed_click_samples(E)
        memory=E.Memory(;quotient=worker)
        learning=memory.quotient
        input=first(samples).input
        scope=E.quotient_scope(input)
        memory.previous=E.Change("prior","origin",input.previous,(8,8),[E.Edit[]],E.Edit[])
        rules=E.QuotientRule[]
        E.fit_quotient!(learning,samples,:screen,rules)
        learning.rules[scope]=rules
        @test length(rules)==2
        @test Set(axis.program[2] for r in rules for axis in r.axes if axis.program[1]==:click)==Set([:column,:row])
        @test all(any(a->a.program[1]==:previous_kind,r.axes) for r in rules)
        @test learning.counts[:nonfunctional_projections]>0
        for (x,y,read) in ((3,5,:column),(5,3,:row))
            report=E.quotient_forecast(memory,input.frame,(6,x,y))
            @test length(report.candidates)==1 && !report.conflict && !report.admitted
            candidate=only(report.candidates)
            @test any(a->a.program==(:click,read,nothing),candidate.rule.axes)
            @test candidate.result==[(0,0,0,1)]
        end
        disputed=(6,3,1)
        report=E.quotient_forecast(memory,input.frame,disputed)
        @test length(report.candidates)==2 && report.conflict
        @test Set(only(item.result) for item in report.candidates)==Set([(0,0,0,1),(0,0,0,2)])
        learning.trials[first(report.candidates).identity]=(1,0)
        empty!(learning.predictions)
        refused=E.quotient_forecast(memory,input.frame,disputed)
        @test length(refused.confirmed)==1 && refused.conflict && !refused.admitted && isempty(refused.edits)
    end
    @testset "a competing response and the smallest positive intervention" begin
        anchor=(6,0,0)
        screen=UInt8[0 4 4 4]
        inputs=[Effects.QuotientInput((6,column,0),anchor,(0,0),1,1,screen) for column in (0,1,2)]
        axis=Effects.quotient_axis(inputs,(:relative_cell,:click,(0,0)))
        proof=(classes=[1,2,2],table=[1,2],witness=(0,0))
        answers=[[(0,0,-1,256)],[(0,0,-1,1)]]
        rule=Effects.QuotientRule(:port,[axis],proof,answers,BitSet(),String[],[6,6,6])
        records=[(event=string(position),input=inputs[position]) for position in 1:3]
        binding=Effects.bind_quotient(rule,last(inputs))
        witness=Effects.click_distinction(rule,binding,records,4,1)
        @test witness.obstruction=="1" && witness.source=="2"
        @test witness.reading==4 && witness.alternate==0 && witness.support==2
        push!(rule.unresolved,1)
        @test isnothing(Effects.click_distinction(rule,binding,records,4,1))
        empty!(rule.unresolved)
        scope=(Effects.quotient_scope(last(inputs)),:point,-1,-1)
        trials=Dict{Any,Tuple{Int,Int}}()
        members=(rules=Dict(scope=>[rule]),samples=Dict(scope=>records))
        memory=(quotient=(;worker,trials,members),previous=(endpoint=[(0,0,1,0)],windows=[1],command=anchor))
        @test isempty(Effects.quotient_click_candidates(memory,screen,Dict()))
        trials[(scope,4,binding.identity)]=(1,0)
        @test first(Effects.quotient_click_candidates(memory,screen,Dict())).command==(6,1,0)
        @test first(Effects.quotient_click_candidates(memory,screen,Dict((6,1,0)=>1))).command==(6,2,0)
        allowed=Effects.quotient_click_candidates(memory,screen,Dict();permitted=[(6,3,0)])
        @test only(allowed).command==(6,3,0) && only(allowed).witness==witness
        @test isempty(Effects.quotient_click_candidates(memory,screen,Dict();permitted=[]))
        trials[(scope,4,binding.identity)]=(1,1)
        @test isempty(Effects.quotient_click_candidates(memory,screen,Dict()))
        commands=[(6,3,0),(6,1,0)]
        edits=[(3,0,4,1),(1,0,4,1)]
        forecasts=[(expects_empty=false,edits=[(0,edit...,)],quotient=(eligible=[edit],
            distinctions=[(;target=edit)],enabled=false,held=[])) for edit in edits]
        choices=[merge(f,(;command,conflicts=0,proven=0,confirmed=[])) for (f,command) in zip(forecasts,commands)]
        result=Effects.adjacent_decision(worker,memory.previous,choices,[]).promotion
        @test result.index==2 && result.without_distinction==first(commands)
        @test result.targets==[(0,1,0,4,1)]
    end
    @testset "native minimal distinctions" begin
        minimal(c,y)=Effects.materialize_minima(Effects.partition_search(worker,c,y))
        @test minimal([[1,1,2,2],[1,2,2,1]],[1,2,3,4])==[[1,2]]
        @test minimal([[1,1,2,2],[2,2,1,1]],[1,1,2,2])==[[1],[2]]
        @test minimal([[1,1,2,2],[2,2,1,1]],[1,1,2,1])==Vector{Int}[]
    end
    @testset "按反例更新极小区别，与独立逐对枚举一致" begin
        # The reference uses raw unordered pairs and deletion tests. It never
        # calls the native partition graph, candidate gain or quotient search.
        function direct(columns,answers)
            mask(j)=1 << (j-1)
            edges=Set{Int}()
            for i in eachindex(answers), k in 1:i-1
                answers[i]==answers[k] && continue
                push!(edges,sum((mask(j) for j in eachindex(columns) if columns[j][i]!=columns[j][k]);init=0))
            end
            0 in edges && return Vector{Int}[]
            small=Int[]
            for e in sort!(collect(edges);by=x->(count_ones(x),x))
                any(d->e&d==d,small) || push!(small,e)
            end
            seen=Set{Int}()
            result=Vector{Int}[]
            function visit(selected)
                in!(selected,seen) && return
                i=findfirst(d->d&selected==0,small)
                if isnothing(i)
                    key=findall(j->mask(j)&selected!=0,eachindex(columns))
                    all(j->any(d->d&selected==mask(j),small),key) && push!(result,key)
                else
                    bits=small[i]
                    while bits!=0
                        visit(selected|(bits & -bits))
                        bits &= bits-1
                    end
                end
            end
            visit(0)
            sort!(result;by=k->(length(k),k))
        end
        function check(cols,y,scope)
            actual=Effects.partition_search(worker,cols,y;scope)
            @test Effects.materialize_minima(actual)==direct(cols,y)
            actual
        end
        # A real prefix with a wide antichain. Each line is the observed
        # image of a read, starting with the target. No screen coordinates.
        rows=[parse.(Int,split(s)) for s in readlines(joinpath(@__DIR__,"../fixtures/v22_joint_distinctions.txt"))]
        wide=check(rows[2:end],rows[1],nothing)
        @test length(wide.solutions)==937
        @test sum(length(r.witnesses) for r in wide.solutions)==sum(length(r.aliases) for r in wide.solutions)
        @test wide.queued < 2^length(rows[2:end])
        rng=MersenneTwister(130)
        for k in 1:80
            cols=[rand(rng,1:rand(rng,2:4),9) for _ in 1:rand(rng,2:8)]
            push!(cols,copy(first(cols)))
            y=rand(rng,1:3,9)
            for n in (7,8,9,7)
                check([c[1:n] for c in cols],Effects.quotient_codes(y[1:n]),(UInt(k),:evidence))
            end
        end
    end
    @testset "incremental search, split aliases, remerge and withdrawal" begin
        scope=(UInt(1),:screen)
        search(c,y)=Effects.partition_search(worker,c,y;scope)
        first=search([[1,1,2],[2,2,1]],[1,1,2])
        @test !first.delta && Effects.materialize_minima(first)==[[1],[2]]
        split=search([[1,1,2,2],[2,2,1,2]],[1,1,2,1])
        @test !split.delta && Effects.materialize_minima(split)==[[2]]
        both=search([[1,1,2,2,1],[2,2,1,2,1]],[1,1,2,1,1])
        @test both.delta && Effects.materialize_minima(both)==[[1,2]]
        invalid=search([[1,1,2,2,1,1],[2,2,1,2,1,1]],[1,1,2,1,1,2])
        @test invalid.delta && isempty(invalid.solutions)
        still=search([[1,1,2,2,1,1,1],[2,2,1,2,1,1,1]],[1,1,2,1,1,2,2])
        @test still.delta && still.tested==0 && isempty(still.solutions)
        restored=search([[1,1,2],[2,2,1]],[1,1,2])
        @test !restored.delta && restored.solutions==first.solutions
        @test_throws ArgumentError search([[1,2]],[1])
        @test Effects.distinction_gain([1,1,1,2],[1,2,2,2],[1,2,3,3])==2
    end
    @testset "native factor, inverse image and conflict" begin
        proof=Effects.quotient_factor!(worker,[[1,2,1,2],[2,1,2,1]],[2,1,2,1])
        @test proof.table[proof.classes]==[2,1,2,1]
        @test isempty(Effects.quotient_factor!(worker,[[1,1,1]],[1,1,2]).table)
        @test Effects.quotient_factor!(worker,Vector{Int}[],[1,1]).table==[1]
        proof.table[1]=42
        cached=Effects.quotient_factor!(worker,[[1,2,1,2],[2,1,2,1]],[2,1,2,1])
        @test cached.table[cached.classes]==[2,1,2,1]
        @test Effects.quotient_stats(worker).cache_hits>0
        @test_throws ArgumentError Effects.quotient_factor!(worker,[[1,3]],[1,1])
    end
    @testset "discover only necessary before-frame distinctions" begin
        # Finite relation test, not a game or a simulated environment.
        samples=Effects.QuotientSample[]
        for index in 1:4
            image=zeros(UInt8,2,2)
            image[2,2]=index%2
            input=Effects.QuotientInput((2,-1,-1),(1,-1,-1),(0,0),2,1,image)
            output=iseven(index) ? Effects.Edit[] : [(0,0,0,1)]
            push!(samples,Effects.QuotientSample(input,output,string(index),string(index+1)))
        end
        learning=Effects.QuotientLearning(worker)
        rules=Effects.QuotientRule[]
        Effects.fit_quotient!(learning,samples,:screen,rules)
        @test length(rules)==1
        @test only(only(rules).axes).program==(:relative_cell,:member,(1,1))
        # Same relation under a different coordinate binding.
        shifted=zeros(UInt8,3,3)
        shifted[3,3]=1
        rebound=Effects.QuotientInput((2,-1,-1),(1,-1,-1),(1,1),2,1,shifted)
        @test Effects.quotient_read(rebound,only(only(rules).axes).program)==1
        @test isnothing(Effects.quotient_read(rebound,(:relative_cell,:member,(2,2))))
        @test all(Effects.instantiate_quotient(only(rules),sample.input).result==sample.endpoint for sample in samples)
        unknown=deepcopy(samples[1].input)
        unknown.frame[2,2]=2
        @test isnothing(Effects.instantiate_quotient(only(rules),unknown))
        @test learning.counts[:relative_inventions]==1
        # An earlier, visually inseparable pair must not hide a later split.
        inputs=[samples[1].input,samples[1].input,samples[2].input]
        axes=Effects.primitive_quotient_axes(inputs)
        @test Effects.invent_quotient_axes!(axes,inputs,[1,2,2])==1
        @test last(axes).program==(:public_cell,:at,4)
        @test last(axes).column==[1,1,2]
        # A different, unobserved command cannot inherit confirmation.
        foreign=Effects.QuotientInput((3,-1,-1),(1,-1,-1),(0,0),2,1,samples[1].input.frame)
        @test isnothing(Effects.instantiate_quotient(only(rules),foreign))
        memory=Effects.Memory(;quotient=worker)
        memory.quotient=learning
        Effects.boundary!(memory)
        @test isempty(memory.quotient.rules) && isempty(memory.quotient.trials)
    end
end

@testset "all members or none and no borrowed contrast" begin
    port=(value=4,observed=2,sites=[(0,0),(1,0)],sensitive=true,invented=true)
    report=(members=[port],)
    partial=Effects.integrate_members!(report,Set{Effects.Edit}(),Effects.Edit[],Effects.Edit[],
        falses(1,2),Set([(0,0)]),nothing,false)
    @test isempty(partial.extra)
    group=Effects.integrate_members!(report,Set{Effects.Edit}(),Effects.Edit[],Effects.Edit[],
        falses(1,2),Set{Effects.Address}(),nothing,false)
    @test group.extra==[(0,0,2,4),(1,0,2,4)]
    @test group.invented==group.extra==group.eligible
    @test Effects.member_value(port.sites,2,Dict((0,0)=>4)) == -1
    @test Effects.member_value(port.sites,2,Dict((0,0)=>4,(1,0)=>4)) == 4
    with_test_kernel(only(ARGS)) do worker
        context=(conflicts=0,proven=0,confirmed=[],expects_empty=false)
        baseline=(;context...,command=(1,-1,-1),edits=[(0,1,0,2,5)])
        option=(;context...,command=(2,-1,-1),edits=[(0,e...) for e in group.extra],
            quotient=(eligible=group.extra,distinctions=[]))
        previous=(endpoint=[(0,0,4,2)],command=(2,-1,-1))
        decision(base)=Effects.adjacent_decision(worker,previous,[base,option],[]).promotion
        result=decision(baseline)
        @test result.reason==:quotient_experiment
        @test result.targets==[(0,0,0,2,4)]
        opposed=(;baseline...,expects_empty=true,edits=NTuple{5,Int}[])
        @test decision(opposed).reason==:quotient_contrast
    end
end

@testset "click transports only a witnessed whole-member binding" begin
    scope=((true,true,true),:port,0,3)
    point=(scope[1],:point,-1,-1)
    sites=[(2,4),(4,6)]
    reference=Effects.member_binding(scope,sites,(6,1,3))
    @test reference==[(1,1),(3,3)]
    @test reference==Effects.member_binding(scope,[(6,9),(4,7)],(6,3,6))
    @test reference!=Effects.member_binding(scope,sites,(6,1,4))
    @test reference!=Effects.member_binding(scope,sites[1:1],(6,1,3))
    @test isnothing(Effects.member_binding(point,sites,(6,1,3)))
    @test isnothing(Effects.member_binding(scope,sites,(3,-1,-1)))
end

@testset "composed endpoint must retain the entire proposed goal" begin
    targets=[(0,1,2,3,4),(0,1,3,3,4)]
    program(edits)=(generated=(prediction=(;edits),),)
    @test Effects.verify_quotient_goal(program(reverse(targets)),targets)
    @test !Effects.verify_quotient_goal(program(targets[1:1]),targets)
    @test !Effects.verify_quotient_goal(program([(1,1,2,3,4)]),targets[1:1])
    @test !Effects.verify_quotient_goal(program(targets),empty(targets))
end
