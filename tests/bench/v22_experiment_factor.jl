# 求解器只读取行号、相等类及查询投影。操作名、颜色字典、原件绑定在独立复核侧。
using TddESCat, JSON
const T=TddESCat
const N=T.NativeActionCategory

function refine(classes,c)
    ids=Dict{Tuple{Int,Int},Int}()
    [get!(ids,(classes[i],c[i]),length(ids)+1) for i in eachindex(classes)]
end

function partition(n,cols,subset)
    labels=ones(Int,n)
    for p in subset
        labels=refine(labels,cols[p])
    end
    labels
end

function conflict(labels,y)
    firsts=zeros(Int,length(y))
    for (i,k) in pairs(labels)
        j=firsts[k]
        if j==0
            firsts[k]=i
        elseif y[i]!=y[j]
            return (j,i)
        end
    end
    (0,0)
end

# 只对一个冲突对寻找下一项，最大可用列仍无法分开它时即得到否证。
# 去掉冗余后取一个包含极小基，没有声称枚举全部最短程序。
function separate(cols,y,anchor,stats)
    selected=Int[]
    labels=ones(Int,length(y))
    while true
        (i,j)=conflict(labels,y)
        i==0 && break
        stats["splits"]+=1
        p=findfirst(c->(anchor==0 || c[anchor]==last(c)) && c[i]!=c[j],cols)
        isnothing(p) && return (Int[],(i,j))
        push!(selected,p)
        labels=refine(labels,cols[p])
    end
    for p in reverse(selected)
        rest=filter(!=(p),selected)
        if conflict(partition(length(y),cols,rest),y)==(0,0)
            selected=rest
        end
    end
    sort!(selected),(0,0)
end

function check_factor!(cache,labels,y)
    # 缓存的是无名有限集证明。每个实际地址、参数、输入行和使用时刻另行绑定。
    key=T.semantic_hash((labels,y))
    get!(cache,key) do
        T.search_factor(labels,y)
    end
end

function prove!(env,cols,y,selected)
    basis=[cols[p][1:end-1] for p in selected]
    key=T.semantic_hash((basis,y))
    get!(env.proofs,key) do
        bindings=[key*"/"*string(i) for i in eachindex(y)]
        snapshot=(;prefix=key,anchor=key,phase=:after,menu=Int[],generation=0,
                    protection=(),permissions=(),build=env.build,catalog=env.catalog)
        event=T.JointUse(key,bindings,basis,[Set([a]) for a in y])
        answer=T.advance_search!(env.k,snapshot,event)
        while answer.status==:pending
            event=T.resume_search(event,answer)
            answer=T.advance_search!(env.k,snapshot,event)
            env.stats["continued"]+=1
        end
        proof=answer.proof
        answer.status==:ready && proof.minimal==[collect(eachindex(basis))] ||
            error("Missing native inclusion-minimal program")
        env.stats["joint_checked"]+=proof.checked
        removed=only(proof.deletions).remove
        all(i->removed[i].column==i && length(removed[i].core)==2,eachindex(basis)) ||
            error("Unbound native deletion witness")
        [Int.(d.core) for d in removed]
    end
end

function solve!(env,id,y,cols)
    n=length(y)
    length(unique(y))>1 && all(c->length(c)==n+1,cols) || error("Not a conflicting request")
    programs=NamedTuple[]
    failed=NTuple{3,Int}[]
    seen=Set{Int}()
    base,witness=separate(cols,y,0,env.stats)
    if witness!=(0,0)
        labels=partition(n,cols,eachindex(cols))
        pair=check_factor!(env.factors,labels,y)
        pair!=(0,0) || error("Native factor missed contradiction")
        return (;id,status="inconsistent",conflict=collect(pair),blocked=failed,programs)
    end
    # 所有可在第 i 行取值的投影只能使用与查询在该行相等的端口。
    # 对同值的不同来源不投票，只保留一个足以证明可达的程序。
    for (i,v) in pairs(y)
        v in seen && continue
        env.stats["tested_anchors"]+=1
        ports,pair=separate(cols,y,i,env.stats)
        if pair!=(0,0)
            push!(failed,(i,pair...))
            continue
        end
        labels=partition(n,cols,ports)
        check_factor!(env.factors,labels,y)==(0,0) || error("Inconsistent program")
        deletion=prove!(env,cols,y,ports)
        all(p->cols[p][i]==last(cols[p]),ports) || error("Unobserved extrapolation")
        push!(programs,(;anchor=i,value=v,ports,deletion))
        push!(seen,v)
    end
    if isempty(programs)
        check_factor!(env.factors,partition(n,cols,base),y)==(0,0) || error("No training factor")
    end
    blocked=filter(item->y[first(item)] ∉ seen,failed)
    status=isempty(programs) ? "unseen" : length(programs)==1 ? "unique" : "ambiguous"
    (;id,status,programs,blocked,conflict=Int[])
end

function run(input,output,build)
    inventory=T.active_search_inventory()
    T.goal_authority_active() && inventory.digest!="reference" || error("No native CAP verifier")
    stats=Dict("continued"=>0,"joint_checked"=>0,"tested_anchors"=>0,"splits"=>0)
    env=(;k=T.OnlineKnowledge(),stats,build,catalog=inventory.digest,
          proofs=Dict{String,Vector{Vector{Int}}}(),factors=Dict{String,Tuple{Int,Int}}())
    count=0
    pool=Vector{Int}[]
    open(output,"w") do stream
        for line in eachline(input)
            row=JSON.parse(line)
            count+=1
            row["id"]==count && Set(keys(row))==Set(["id","columns","target","append"]) ||
                error("Unexpected input or changed order")
            start=length(pool)
            for c in row["append"]
                push!(pool,collect(Int,c))
            end
            refs=collect(Int,row["columns"])
            filter(>(start),refs)==collect(start+1:length(pool)) || error("Unbound column")
            result=solve!(env,count,collect(Int,row["target"]),pool[refs])
            println(stream,JSON.json(result))
            if count%1000==0
                flush(stream)
                println(stderr,"checked ",count)
            end
        end
    end
    println(JSON.json((;count,inventory,joint=length(env.proofs),factors=length(env.factors),stats)))
end

N.with_backend(N.contract()) do
    run(ARGS...)
end
