module StructureFactorTests
using TddESCat, Test
const N=TddESCat.NativeActionCategory

# Independent direct row-pair oracle on tiny inputs only.
function brute(ask)
    (;columns,answers,query)=ask
    rows=eachindex(answers)
    function witness(ignored)
        for j in rows, i in 1:j-1
            answers[i]==answers[j] && continue
            all(c->c==ignored || columns[c][i]==columns[c][j],eachindex(columns)) && return (i,j)
        end
        nothing
    end
    keys=[Int[x[i] for x in columns] for i in rows]
    values=unique(keys)
    projection=Int[findfirst(==(v),values) for v in keys]
    representatives=Int[findfirst(==(v),keys) for v in values]
    index=something(findfirst(==(query),values),0)
    support=findall(==(query),keys)
    conflict=witness(0)
    deletions=[witness(c) for c in eachindex(columns)]
    factor=isnothing(conflict) ? answers[representatives] : Int[]
    local_value=length(unique(answers[support]))==1 ? answers[first(support)] : nothing
    status=isempty(answers) ? :empty : !isnothing(conflict) ? :conflict : index==0 ? :outside : :defined
    value=status==:defined ? factor[index] : nothing
    (;status,projection,representatives,factor,index,support,value,local_value,conflict,deletions)
end

request(columns,answers,query)=(;columns,answers,query)
function problems()
    cases=NamedTuple[
        request([[9,9,8,8,9],[-1,2,-1,2,-1]],[4,5,5,4,4],[9,-1]),
        request([[5,5,4],[9,9,7]],[8,6,-2],[4,7]),
        request([[0,0,1],[8,8,9]],[2,2,6],[0,9]),
        request(Vector{Int}[],[-3,-3],Int[]),
        request(Vector{Int}[],[2,1],Int[]),
        request([Int[]],Int[],[0]),
        request(Vector{Int}[],Int[],Int[]),
        request([[0,0,0]],[2,3,2],[0]),
        request([[typemin(Int),typemax(Int)]],[typemax(Int),typemin(Int)],[typemax(Int)])]
    for a in 0:255
        x=Int[(a>>i)&1 for i in 0:7]
        push!(cases,request([x[1:2],x[3:4]],x[5:6],x[7:8]))
    end
    cases
end

@testset "独立有限下降、当前支持与每列撤回" begin
    @test isdefined(N,:structure_factors!)
    cases=problems()
    @test N.structure_factors!(nothing,cases)==brute.(cases)
    @test isempty(N.structure_factors!(nothing,NamedTuple[]))
    for bad in (request([[1]],[2,3],[1]),request([[1]],[1],Int[]),request([1],[1],[1]),
                request([[1]],[true],[1]),request([[1]],[1],[nothing]))
        @test_throws ArgumentError N.structure_factors!(nothing,[bad])
    end
    row=N.structure_request(request([[-2,0]],[-4,0],[0]))
    proof=[2,2,1,0,0,1,0,1,2,1,2,-4,0,2,1,2]
    @test only(N.structure_reply(proof,[row]))==brute(row)
    for i in eachindex(proof)
        forged=copy(proof)
        forged[i]+=1
        @test_throws ErrorException N.structure_reply(forged,[row])
    end
    @test_throws ErrorException N.structure_reply(proof[1:end-1],[row])
    @test_throws ErrorException N.structure_reply([proof;0],[row])
end

# Public pre-action labels in article 17, restricted to a direct
# verification fixture. The native interface receives only integer columns.
function historical_cases(worker)
    examples=([5,5,11,11,5,11,5,11,5,11,5,11],[fill(10,7);0;fill(10,7)],[fill(11,4);0;fill(11,4)])
    for (values,depth,support,answer) in zip(examples,(3,7,4),([7,9,11],[8],[5]),(5,0,0))
        steps=collect(1:length(values)+1)
        predecessor=Dict(j=>i for (i,j) in N.ordered_covers!(worker,length(steps)))
        requests=NamedTuple[]
        columns=Vector{Int}[]
        query=Int[]
        for _ in eachindex(values)
            steps=Int[get(predecessor,i,0) for i in steps]
            active=Int[i==0 ? -1 : values[i] for i in steps]
            push!(columns,active[1:end-1]); push!(query,last(active))
            push!(requests,request(copy(columns),values,copy(query)))
        end
        plans=N.structure_factors!(worker,requests)
        @test plans==brute.(requests)
        @test findfirst(x->x.status==:defined,plans)==depth
        @test plans[depth].value==answer && plans[depth].support==support
        @test all(!isnothing,plans[depth].deletions)
        @test plans[end].status==:outside && isnothing(plans[end].value)
        if depth==3
            @test plans[2].conflict==(4,7)
            @test plans[3].deletions==[(5,8),(2,3),(4,7)]
        end
    end
end

function posets()
    candidates=[(i,j) for i in 1:4 for j in i+1:4]
    examples=Set{Vector{Tuple{Int,Int}}}()
    for mask in 0:(1<<length(candidates))-1
        r=Set(candidates[k] for k in eachindex(candidates) if !iszero(mask & (1<<(k-1))))
        for a in 1:4, b in 1:4, c in 1:4
            (a,b) in r && (b,c) in r && push!(r,(a,c))
        end
        push!(examples,sort!(collect(r)))
    end
    examples
end

@testset "原生批次、等价输入与偏序相邻关系" begin
    N.with_backend(N.contract()) do
        worker=N.CHANNEL[]
        cases=problems()
        expected=brute.(cases)
        before=worker.kernel.sequence
        @test N.structure_factors!(worker,cases)==expected
        @test worker.kernel.sequence==before+1
        @test isempty(N.structure_factors!(worker,NamedTuple[]))
        @test worker.kernel.sequence==before+1
        repeated=N.structure_factors!(worker,[first(cases),first(cases)])
        push!(repeated[1].support,99)
        @test repeated[2]==first(expected)
        # Many equal labels and many aliases must not allocate a pair product.
        width=512
        y=N.structure_factors!(worker,[request(fill([0,1,0],width),[5,9,5],zeros(Int,width)),
            request([fill(1,8192)],fill(-2,8192),[1])])
        @test y[1].deletions==fill(nothing,width)
        @test y[2].support==1:8192 && y[2].value==-2
        historical_cases(worker)
        for pairs in posets()
            composite=sort!(unique([(i,l) for (i,j) in pairs for (k,l) in pairs if k==j]))
            direct=setdiff(pairs,composite)
            for w in (nothing,worker)
                @test N.relation_covers!(w,4,reverse(pairs))==(;composite,direct)
            end
        end
        for w in (nothing,worker)
            sparse=[(4,2),(3,1),(2,3)]
            @test N.relation_covers!(w,4,sparse)==(;composite=[(2,1),(4,3)],direct=sort(sparse))
            @test N.relation_covers!(w,0,Tuple{Int,Int}[])==(;composite=[],direct=[])
            @test N.ordered_covers!(w,0)==N.ordered_covers!(w,1)==Tuple{Int,Int}[]
            @test_throws ArgumentError N.ordered_covers!(w,-1)
            @test_throws ArgumentError N.relation_covers!(w,4,[(1,2),(2,3)])
            for edges in ([(1,1)],[(0,2)],[(2,4)],[(1,2),(2,1)],[(1,2),(1,2)])
                @test_throws ArgumentError N.relation_covers!(w,3,edges)
            end
        end
        n=4096
        chain=N.ordered_covers!(worker,n)
        @test chain==[(i,i+1) for i in 1:n-1]
        before=worker.kernel.sequence
        pop!(chain)
        @test N.ordered_covers!(worker,n)==N.ordered_covers!(nothing,n)
        @test worker.kernel.sequence==before
    end
end
end
