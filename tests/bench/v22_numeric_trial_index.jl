# 输入由 v22_checkpoint_frontiers.jl extract 生成。第二个参数来自生成端的只读回执。
using TddESCat
const T=TddESCat

function replay_historical_rows(rows,cache)
    values=Union{Nothing,Int}[]
    for item in rows
        f=item.f
        for event in f.order
            row=f.rows[event]
            guard=get(row,:guard_input,nothing)
            instance=isnothing(guard) ? nothing : guard.instance
            answer=if isnothing(cache)
                T.numeric_consensus(T.numeric_successors(f,row.state,row.before;upper=row.capacity,instance))
            else
                T.trial_consensus!(cache,f,row.state,row.before,row.capacity,instance)
            end
            push!(values,answer)
        end
    end
    values
end

function replay_cost(rows)
    # 假设、证据和适用域均留在各自的原件里。跨轮次不共用索引。
    build=@timed T.TrialProgramCache(item.f=>T.TrialProgramIndex(item.f) for item in rows)
    indexed=@timed replay_historical_rows(rows,build.value)
    plain=@timed replay_historical_rows(rows,nothing)
    @assert isequal(plain.value,indexed.value)
    summary(t)=(;t.time,t.bytes,t.gctime,t.compile_time)
    println(T.JSON.json((;frontiers=length(rows),claims=sum(length(r.f.claims) for r in rows),
        events=length(plain.value),unknown=count(isnothing,plain.value),answers=T.content_hash(T.JSON.json(plain.value)),
        build=summary(build),indexed=summary(indexed),plain=summary(plain),peak=Sys.maxrss())))
    flush(stdout)
end

function audit(path,seal)
    data=read(path,String)
    T.content_hash(data)==seal || error("Unexpected frontier source")
    rows=T.unpack_cognition(T.parse_json(data))
    isempty(rows) && error("No numeric frontiers")
    Base.ScopedValues.with(T.NUMERIC_GUARD_COVER=>true,T.NUMERIC_RELEVANCE=>true,T.NUMERIC_ROLE_DEMAND=>true) do
        replay_cost(rows[1:1])
        replay_cost(rows)
    end
end

audit(ARGS...)
