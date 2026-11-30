using Test, TddESCat
const V = TddESCat
const KERNEL = get(ENV,"TDDESC_TEST_FACTOR_KERNEL",abspath(joinpath(@__DIR__,"../../target/release/factor-kernel")))
coeff(x) = (string(numerator(x)),string(denominator(x)))
matrix(rows) = (;rows=length(rows),columns=length(first(rows)),entries=[coeff(x) for row in rows for x in row])
channels(v,b) = (b ? -(v+2)//(v+3) : 1//(v+2),b ? 2//(v+1) : (v-1)//(v+2))

# Build explicit binary tensors for -7/3 ∏ aᵢ + 4/9 ∏ bᵢ. Shared bond
# coordinates have both signs. Independent marginals below enumerate assignments.
function tensor_blocks(order,style)
    nodes = Any[]
    function visit(vars,root=false)
        if length(vars)==1
            v = only(vars)
            cols = [channels(v,b) for b in (false,true)]
            push!(nodes,(;kind="leaf",matrix=matrix([[c[i] for c in cols] for i in 1:2])))
            return
        end
        cut = style=="balanced" ? div(length(vars),2) : 1
        visit(vars[1:cut])
        visit(vars[cut+1:end])
        slices = root ? [matrix([[-7//3,0],[0,4//9]])] :
            [matrix([[1,0],[0,0]]),matrix([[0,0],[0,1]])]
        push!(nodes,(;kind="internal",slices))
    end
    visit(order,true)
    return (;kind="tree",blocks=nodes)
end

config=(;compute=Dict("factor_kernel"=>KERNEL),learning=nothing,execution=Dict(),path=@__FILE__)
V.with_compute(config) do workers
    worker=workers["factor_kernel"]
    @testset "Ordinary rational tensor contractions on different cuts match independent enumeration" begin
        @test "rational_sum_product" in worker.capabilities["algebras"]
        width=4
        rows=collect(Iterators.product(fill((false,true),width)...))
        assignments=collect(Iterators.product(fill((nothing,false,true),width)...))
        value(row) = -7//3 * prod(channels(i-1,row[i])[1] for i in 1:width) +
            4//9 * prod(channels(i-1,row[i])[2] for i in 1:width)
        for order in ([0,1,2,3],[2,0,3,1]),style in ("balanced","right_linear")
            tree=tensor_blocks(order,style)
            for pattern in assignments
                fixes=[(i-1,b) for (i,b) in enumerate(pattern) if !isnothing(b)]
                expected=sum(value(row) for row in rows if all(isnothing(p) || p==b for (p,b) in zip(pattern,row)))
                computed=V.rational_marginal!(worker,"signed-joint",(;order,style),tree,fixes)
                @test computed.value==expected && computed.result.result_kind=="Rational" &&
                    computed.result.semantic_status=="available"
            end
        end
        empty=(;order=Int[],style="balanced")
        for val in (0,1,-3//7, (big(1)<<120)//11)
            @test V.rational_marginal!(worker,"scalar",empty,(;kind="scalar",value=coeff(val)),[]).value==val
        end
        invalid=(;kind="tree",blocks=[(;kind="leaf",matrix=matrix([[1,2],[3,4]]))])
        @test isnothing(V.rational_marginal!(worker,"bad",(;order=[0],style="balanced"),invalid,[]).value)
        @test isnothing(V.rational_marginal!(worker,"bad",empty,(;kind="scalar",value=("1","0")),[]).value)
    end

    @testset "Boolean existence, natural model count and signed summation keep distinct algebra" begin
        layout=(;order=[0],style="balanced")
        call(op,payload) = V.compute_request!(worker,"algebras",op,payload)
        indicator=V.require_compute_value(call("compile_bool",(;layout,formula=(;op="constant",value=true))))
        n=call("count_models",(;value=indicator))
        projected=V.require_compute_value(call("project_bool",(;value=indicator,bits=[0])))
        b=call("evaluate_bool",(;value=projected,assignment=[]))
        @test n.result_kind=="Integer" && n.value=="2"
        @test b.result_kind=="Boolean" && b.value===true
        terms=[(;literals=[(0,false)],weight=coeff(-2//3)),(;literals=[(0,true)],weight=coeff(2//3))]
        q=V.rational_marginal!(worker,"algebras",layout,(;kind="terms",terms),[])
        @test q.result.result_kind=="Rational" && q.value==0 && q.result.semantic_status=="available"
        @test call("evaluate_bool",(;value=q.result.value,assignment=[])).execution_status=="invalid_input"
        @test isnothing(V.rational_marginal!(worker,"algebras",layout,indicator,[]).value)
    end

    @testset "Finite goal preimages and the planning consumer use the qualified exact marginal" begin
        relation=V.finite_relation([:current],[:left,:wait,:right],[(:current,s,["origin"]) for s in (:left,:wait,:right)])
        weights=Dict(:left=>1//6,:wait=>1//2,:right=>1//3)
        goal=Set([:left,:right]); belief=Set([:current])
        stamp=worker.request_id
        answer=V.probability_precondition(relation,goal,belief,belief,belief,Dict(:current=>weights))
        @test isempty(answer.unresolved) && answer.mass[:current]==1//2 && worker.request_id>stamp
        scope=V.transition_view(relation,:current;weights)
        allstates=union(scope.states,belief)
        model=V.PlanningModel(allstates,Dict(:current=>Set([:step])),
            Dict((:current,:step)=>scope),Dict(s=>Set([s]) for s in allstates),Dict("origin"=>"v1"))
        stamp=worker.request_id
        observation=V.observable_successors(model,belief,:step;goal)
        @test observation.probabilities[:current]==1//2 && worker.request_id>stamp
        @test observation.possible==belief && isempty(observation.guaranteed)
        partition=Dict(:left=>1,:right=>1,:wait=>2)
        stamp=worker.request_id
        @test V.projected_transition(scope,partition)[3]==(1=>(1//2),2=>(1//2))
        @test worker.request_id>=stamp+2
        signed=V.transition_view(relation,:current;weights=Dict(:left=>-1//6,:wait=>1//2,:right=>2//3))
        stamp=worker.request_id
        @test V.transition_goal(signed,goal).mass===nothing && worker.request_id==stamp
        @test isnothing(V.projected_transition(signed,partition)) && worker.request_id==stamp
        unknown=V.SuccessorScope(scope.states,V.proven,false,scope.dependencies;weights)
        @test V.transition_goal(unknown,goal).mass===nothing && worker.request_id==stamp
        V.close(worker)
        blocked=V.transition_goal(scope,goal)
        @test blocked.mass===nothing && blocked.possible && !blocked.guaranteed
    end
end
