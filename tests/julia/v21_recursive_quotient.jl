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

with_test_kernel(only(ARGS)) do worker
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
                alt=Dict(:root=>[b])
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
            actual=E.quotient_frontier!(learning,axes,alt,y,search)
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
    @testset "native minimal distinctions" begin
        minimal(c,y)=Effects.materialize_minima(Effects.partition_search(worker,c,y))
        @test minimal([[1,1,2,2],[1,2,2,1]],[1,2,3,4])==[[1,2]]
        @test minimal([[1,1,2,2],[2,2,1,1]],[1,1,2,2])==[[1],[2]]
        @test minimal([[1,1,2,2],[2,2,1,1]],[1,1,2,1])==Vector{Int}[]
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
    baseline=(expects_empty=false,edits=[(0,1,0,2,5)],)
    option=(quotient=(eligible=group.extra,),)
    choices=[(1,-1,-1),(2,-1,-1)]
    owners=Dict((0,edit...)=>Set([last(choices)]) for edit in group.extra)
    evidence=(previous=(endpoint=[(0,0,4,2)],),)
    result=Effects.quotient_control(evidence,[baseline,option],choices,1,owners)
    @test result.reason==:quotient_experiment
    @test result.targets==[(0,0,0,2,4)]
    opposed=(expects_empty=true,edits=NTuple{5,Int}[],)
    @test Effects.quotient_control(evidence,[opposed,option],choices,1,owners).reason==:quotient_contrast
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
    memory=(quotient=(;trials,members),previous=(endpoint=[(0,0,1,0)],windows=[1],command=anchor))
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
    owners=Dict((0,edit...)=>Set([command]) for (command,edit) in zip(commands,edits))
    result=Effects.quotient_control(memory,forecasts,commands,1,owners)
    @test result.index==2 && result.without_distinction==first(commands)
    @test result.targets==[(0,1,0,4,1)]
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
