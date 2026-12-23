# Hashes name the captured request. Rebind all atoms from the response named
# by that request, then compare three independently initialized readers.
using Test, TddESCat
const T=TddESCat

function original_join(store,id)
    occursin(r"^[0-9a-f]{64}$",id) || error("Invalid operation")
    path=T.store_path(store,"learning","operations",id*".json")
    @assert T.content_hash_file(path)==id
    op=T.read_json(path)
    @assert op["operation"]=="Join" && op["family"]=="relations" && op["cutoff"]==op["body"]["scope"][2]
    return op["body"]
end

function path_problem(store,c)
    inner,outer=[original_join(store,first(c[k])) for k in ("inner","outer")]
    @assert inner["output"]==outer["inputs"][1] && inner["scope"]==outer["scope"]==c["scope"]
    im,om=[x["join"]["maintenance"] for x in (inner,outer)]
    @assert im["request"]==om["request"] && om["request"]["ref"]==c["request"]
    ref=c["event"]
    @assert ref==c["scope"][2] && T.valid_id(ref)
    event=T.read_json(T.store_path(store,"events",ref*".json"))
    @assert event["completion"]=="confirmed" && event["event_id"]==ref
    response=T.parse_json(String(T.read_blob(store,event["response_blob"])))
    frame=T.matrix_frame(last(response["frame"]))
    shapes=unique!(vcat([T.color_components(frame,n).groups for n in (4,8)]...))
    shape=only(g for g in shapes if "color-support-"*T.semantic_hash(g)==c["scope"][4])
    binding=T.MotionBinding(shape,T.anchor(shape))
    conn,color=c["connectivity"],c["pigment"]
    sig=Dict{String,Any}("schema_version"=>3,"operators"=>Dict{String,Any}[],"sorts"=>Dict{String,Any}[])
    query=T.path_condition!(sig,conn,color,2)
    program=T.render_term(query.term)
    @assert program==om["term"]==im["request"]["program"]
    compiled=T.prepare_relation_query(query.term,sig;slots=["SceneBefore"])
    @assert T.wire_text(first(compiled.wire["args"]))==im["term"]
    function setup()
        observed=T.observed_relation_context(frame,binding,ref)
        env=observed.context
        @assert T.scope_identity(env.scope)==c["scope"] && observed.subjects[conn]==c["subject"]
        request=T.relation_request(env,["SceneBefore"],:observation,program,(nothing,))
        @assert request.ref==c["request"]
        edge=env.atoms["adjacent-$conn"]
        pigments=env.atoms["color-$conn"]
        selected=T.apply_relation_operator(env,"SelectEqual",[pigments],Dict("left"=>1,"value"=>color))
        for (table,raw) in ((edge,inner["inputs"][1]),(selected,outer["inputs"][2]))
            @assert table.rows==Dict(Tuple(x["values"])=>x["witness"] for x in raw["rows"])
            @assert table.completion_ref==raw["completion_ref"]
        end
        return (;env,edge,selected,first=(;request,term=im["term"]),last=(;request,term=om["term"]))
    end
    return (;setup,compiled,inner=inner["layout"],outer=outer["layout"])
end

# Derive the same fingerprint from the actual conjunction graph, including
# the hidden role of each pair. Do not substitute the projected row count.
function fingerprint(env,table,width)
    digest(x)=T.content_hash(T.canonical_bytes(x))
    paths=Tuple[]
    for witness in values(table.rows)
        node=env.witnesses[witness]
        for id in (node["kind"]=="or" ? node["parents"] : (witness,))
            pair=env.witnesses[id]
            @assert pair["kind"]=="and" && T.relation_support(env,id).valid
            row=Tuple(last(pair["detail"]))
            push!(paths,(row[1:width],row[width+1:end]))
        end
    end
    @assert allunique(paths) && table.domain_complete==table.enumerated==!isnothing(table.completion_ref)
    rows=sort!([(r,v) for (r,v) in table.rows];by=T.canonical_bytes)
    return (;pairs=length(paths),pairing=digest(sort!(paths;by=T.canonical_bytes)),rows=length(rows),
        proof=digest(rows),completion=table.completion_ref)
end

function physical(left,right,layout,expected;galley=false)
    xs,ys=collect(keys(left.rows)),collect(keys(right.rows))
    keys_at(items,side)=Tuple[Tuple(row[pair[side]+1] for pair in layout["shared"]) for row in items]
    a,b=keys_at(xs,1),keys_at(ys,2)
    routes=filter(!isnothing,collect(T.exact_join_routes(length(a),length(b))))
    if galley && !isempty(a) && !isempty(b) && !("galley" in routes)
        push!(routes,"galley")
    end
    for route in routes
        material=T.execute_join_backend(a,b,route,"default")
        pairs=sort!([(xs[i],ys[j]) for (i,j) in material.pairs];by=T.canonical_bytes)
        @assert material.backend==route && length(pairs)==expected.pairs &&
            T.content_hash(T.canonical_bytes(pairs))==expected.pairing
    end
    return routes
end

function retire!(context,cut)
    env=context.env
    next=Set{String}(context.edge.rows[Tuple(r)] for r in cut)
    if isempty(next)
        empty!(env.withdrawn)
    else
        @assert issubset(env.withdrawn,next)
        fresh=setdiff(next,env.withdrawn)
        isempty(fresh) || T.withdraw_relation_premises!(env,collect(fresh))
    end
    @assert env.withdrawn==next
end

function pair_run(context,problem,tracked)
    (;env,edge,selected)=context
    routes=String[]
    request(x)=tracked ? merge(x,(;delivery=Ref{Union{Nothing,String}}(nothing))) : nothing
    one,two=request(context.first),request(context.last)
    inner=T.exact_relation_join(env,edge,edge,problem.inner;route=routes,maintenance_request=one)
    outer=T.exact_relation_join(env,inner,selected,problem.outer;route=routes,maintenance_request=two)
    refs=tracked ? [one.delivery[]::String,two.delivery[]::String] : String[]
    return (;inner,outer,routes,refs)
end

function check_path(store,c,destination;galley=false)
    p=path_problem(store,c)
    direct,tracked,reader=p.setup(),p.setup(),p.setup()
    results=Any[]
    for row in c["stages"]
        if row["stage"]=="reopened"
            direct,tracked,reader=p.setup(),p.setup(),p.setup()
        end
        function run(context,mode)
            measurement=@timed begin
                retire!(context,row["cut"])
                if mode==:reader
                    T.evaluate_prepared_relation(p.compiled,context.env,:observation;consumer="path-reader")
                else
                    # A query has two steps. Keep a common store across
                    # revisions so both predecessor receipts remain addressable.
                    recorder=(;store=T.RunStore(joinpath(destination,String(mode))),before_ref=c["event"])
                    capture=T.OperationReceipts(recorder,ReentrantLock(),Dict(),Set())
                    Base.ScopedValues.with(T.OPERATION_RECEIPTS=>capture) do
                        pair_run(context,p,mode==:maintain)
                    end
                end
            end
            return measurement.value,(;ns=round(Int,measurement.time*1e9),measurement.bytes)
        end
        a,flat=run(direct,:direct)
        b,maintained=run(tracked,:maintain)
        output,bound=run(reader,:reader)
        @test T.same_relation(a.inner,b.inner) && T.same_relation(a.outer,b.outer) && T.same_relation(a.outer,output)
        @test a.routes==b.routes
        inner,outer=fingerprint(direct.env,a.inner,2),fingerprint(direct.env,a.outer,2)
        @test T.canonical_bytes(inner)==T.canonical_bytes(row["inner"])
        @test T.canonical_bytes(outer)==T.canonical_bytes(row["outer"])
        edges=T.live_relation_table(direct.env,direct.edge)
        routes=(physical(edges,edges,p.inner,inner;galley),physical(a.inner,direct.selected,p.outer,outer;galley))
        @test all(a.routes[i]==first(routes[i]) for i in 1:2)
        target=Tuple(c["target"])
        @test haskey(a.inner.rows,target)==row["path"] && haskey(output.rows,(target[1],))==row["read"]
        @test haskey(output.rows,(c["subject"],))==row["subject"]
        push!(results,(;stage=row["stage"],inner,outer,routes,flat,maintained,bound,b.refs,
            path=haskey(a.inner.rows,target),read=haskey(output.rows,(target[1],)),
            subject=haskey(output.rows,(c["subject"],))))
    end
    return (;request=c["request"],results)
end

function run_paths(public,cases,out,limit)
    store=T.RunStore(public)
    x=T.read_json(cases)
    trials=first(x["cases"],min(limit,length(x["cases"])))
    @assert !isempty(trials) && !ispath(out)
    report=Any[]
    destination=out*".receipts"
    mkdir(destination)
    @testset "原始两跳关系的行对、投影证明、撤证与读者" begin
        for (i,c) in enumerate(trials)
            push!(report,check_path(store,c,destination;galley=i==1))
            i%10==0 && (println("checked ",i);flush(stdout))
        end
    end
    T.atomic_json(out,(;source=T.content_hash_file(cases),cases=report))
end

if abspath(PROGRAM_FILE)==@__FILE__
    run_paths(ARGS[1:3]...,length(ARGS)>3 ? parse(Int,ARGS[4]) : typemax(Int))
end
