# Emit only the closed relation language. No host text, row numbers or
# witnesses obtain authority to participate in learning.
using TddESCat
const T=TddESCat
bits(data)=join(Int.(data))
function wire(view,program)
    code=join([join([node.symbol;string(node.port);string.(node.args)],',') for node in program],';')
    join((T.BINDING_LANGUAGE,view.phase,Int(view.complete),view.domain[2],
        join(view.headers),join(view.roles),1,bits.(view.inputs)...,code),'|')
end

function corpus()
    programs=Vector{NamedTuple}[]
    push!(programs,NamedTuple[(;symbol="input//1/0",port=1,args=Int[])])
    push!(programs,NamedTuple[(;symbol="input//1/0",port=2,args=Int[])])
    difference=NamedTuple[programs[1];programs[2];(;symbol="difference/1.1/1/0",port=0,args=[1,2])]
    push!(programs,difference)
    push!(programs,NamedTuple[programs[1];programs[2];(;symbol="complement/1/1/0",port=0,args=[2]);
        (;symbol="meet/1.1/1/0",port=0,args=[1,3])])
    # Two differing scalar predicates combined via all three binary adapters.
    for name in ("meet","union","difference")
        push!(programs,NamedTuple[programs[1];(;symbol="image/1/0/1",port=0,args=[1]);
            programs[2];(;symbol="image/1/0/1",port=0,args=[3]);
            (;symbol="$name/0.0/0/0",port=0,args=[2,4]);(;symbol="meet/0.1/1/0",port=0,args=[5,1])])
    end
    a=T.binding_pair_view([2,0,2])
    b=T.binding_pair_view([0,1,0])
    training=[T.relation_example(a,1,[true,false,true]),T.relation_example(b,1,[false,true,false])]
    solved=T.advance_relation!(T.relation_search(training),training)
    solved.state=="complete" || error("Lost original training solution")
    append!(programs,solved.programs)
    scope=T.binding_target(training)
    push!(programs,scope.known,scope.answer)
    append!(programs,T.binding_program.(T.binding_bit.(1:32)))
    for g in programs
        println(wire(a,g))
        println(wire(b,g))
    end
    v=wire(a,programs[1])
    # Keep one unmodified witness and four single fault injections. The
    # third replaces existential projection by its dual, still well typed.
    println(replace(v,"|101|000|"=>"|000|101|"))
    println(v,";complement/1/1/0,0,1")
    println(v,";image/1/0/1,0,1;meet/0.1/1/0,0,2,1")
    println(v,";complement/1/1/0,0,1;image/1/0/1,0,2;complement/0/0/0,0,3;meet/0.1/1/0,0,4,1")
    println(replace(v,"|12|1|"=>"|21|1|"))
    for edit in ("lexicographic/v1"=>"lexicographic/v2","|before|"=>"|receipt|",
                 "|1|1|11|"=>"|0|1|11|","|1|1|11|"=>"|1|2|11|","|11|12|"=>"|31|12|",
                 "|12|1|"=>"|12|0|","|101|000|"=>"|10?|000|",
                 "|101|000|"=>"|101|00|","input//1/0,1"=>"input//1/0,3")
        println(replace(v,edit))
    end
    for op in ("input//1/0,2","count/1/1/0,0,1","image/1/0/2,0,1","image/1/0/1,0,1",
               "complement/1/1/0,0,2","input//1/0,2;meet/1.1/1/0,0,2,1")
        println(v,";",op)
    end
end

function check(line)
    fields=split(line,'|')
    length(fields)==10 || return "shape"
    lang,phase,complete,second,headers,roles,out,a,b,program=fields
    lang==T.BINDING_LANGUAGE || return "version"
    (phase,complete,second,headers,roles,out)==("before","1","1","11","12","1") || return "shape"
    !isempty(a) && length(a)==length(b) && all(in("01"),a*b) || return "domain"
    graph=NamedTuple[]
    for term in split(program,';')
        name,port,args...=split(term,',')
        push!(graph,(;symbol=String(name),port=parse(Int,port),args=parse.(Int,args)))
    end
    view=T.binding_pair_view(Int[2(x=='1')+(y=='1') for (x,y) in zip(a,b)])
    try
        signature=T.check_binding(graph)
        value=T.execute_relation(graph,view,1)
        value==T.binding_projection(signature,T.binding_indices(view)) || error("Lost training value")
        "ok|"*bits(value)*"|"*bits(T.binding_projection(signature,1:32))
    catch e
        e isa ArgumentError || rethrow()
        "graph"
    end
end

open(ARGS[1],"w") do io
    redirect_stdout(corpus,io)
    for path in ARGS[3:end]
        for line in eachline(path)
            println(io,line)
        end
    end
end
open(ARGS[2],"w") do io
    for line in eachline(ARGS[1])
        println(io,check(line))
    end
end
