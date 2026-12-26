# Native service binding. The host transports names, numeric witnesses
# and original occurrence indices. A question ID never carries its rank.
function merit_word(x::AbstractFloat)
    isnan(x) && error("Undefined public service merit")
    raw=reinterpret(Int64,Float64(x))
    raw>=0 ? raw : ~(raw & typemax(Int64))
end
merit_word(x::Real)=merit_word(Float64(x))
service_ratio(x::AbstractFloat)=(merit_word(x),1)
service_ratio(x::Integer)=(x,1)
service_ratio(x::Rational)=(numerator(x),denominator(x))

# Preserve only the order structure of each disclosed string domain.
function agenda_labels(names)
    sorted=sort!(unique(names))
    Dict(name=>i for (i,name) in enumerate(sorted)),sorted
end

function native_leaders(worker,active,version,turn)
    scope_ids,names=agenda_labels(p.comparison_scope for p in active)
    rotated=version==1 && length(names)>1
    sources,reasons,units=if rotated
        (first(agenda_labels(string(p.source) for p in active)),
         first(agenda_labels(string(p.reason) for p in active)),
         first(agenda_labels(string(p.unit) for p in active)))
    else
        (nothing,nothing,nothing)
    end
    input=IOBuffer()
    println(input,"29 ",length(active))
    println(input,version,' ',turn)
    for p in active
        a,x,y=action_key(p.action)
        s=rotated ? sources[string(p.source)] : 1
        r=rotated ? reasons[string(p.reason)] : 1
        u=rotated ? units[string(p.unit)] : 1
        scientific=hasproperty(p,:scientific_question) && p.source==:relation
        print(input,scope_ids[p.comparison_scope],' ',a,' ',x,' ',y,' ',s,' ',r,' ',u,' ',
            merit_word(offer_merit(p)),' ',Int(scientific),' ')
    end
    println(input)
    result=NativeActionCategory.exchange(worker,input,"leaders")
    n,selected,count=result[1:3]
    length(result)==3+n+count && count>=1 && n==length(names) &&
        isperm(result[4:3+n]) && selected==result[4+mod(turn,n)] ||
        error("Incomplete native service rotation")
    scope=names[selected]
    scopes=names[result[4:3+n]]
    leaders=Dict{PublicActionKey,NamedTuple}()
    ordered=PublicActionKey[]
    for i in @view result[4+n:end]
        p=active[i]
        p.comparison_scope==scope || error("Cross-scope leader")
        key=action_key(p.action)
        haskey(leaders,key) && error("Duplicate command leader")
        push!(ordered,key)
        leaders[key]=p
    end
    issorted(ordered) && all(p->p.comparison_scope!=scope || haskey(leaders,action_key(p.action)),active) ||
        error("Incomplete command image")
    (;scope,scopes,leaders,ordered)
end

# Local dictionaries are sufficient because a vote, a receipt and a
# program are each bound to exactly one command. Identical diagrams for
# different commands are sent once. Rebind the answer to each occurrence.
function service_rows(group,choice,priority,ready)
    questions=String[]
    ids=Dict{String,Int}()
    votes=Dict{Any,Int}()
    rows=NTuple{13,Int}[]
    leader=0
    for (i,p) in pairs(group)
        leader==0 && p===choice && (leader=i)
        q=get!(ids,p.question,length(ids)+1)
        length(questions)<q && push!(questions,p.question)
        v=get!(votes,question_vote(p),length(votes)+1)
        ticket=get(p,:planning_service,nothing)
        kind=isnothing(ticket) ? 0 : p.source==:program ? 1 : p.source==:public_goal ? 2 : 3
        numeric=kind==1 && p.reason=="test_program_numeric_step"
        push!(rows,(q,v,Int(p.question in priority),Int(p.question in ready),kind,
            Int(numeric),Int(kind==1 && ticket.repair),kind==1 ? ticket.step : 0,
            kind==1 ? ticket.forecast_length : 0,Int(kind==2 && ticket.linked),
            Int(kind==2 && ticket.binding),Int(hasproperty(p,:receipt_goal)),
            kind in (1,2) ? merit_word(offer_merit(p)) : 0))
    end
    leader>0 || error("Unbound planning leader")
    (;leader,rows,questions)
end

function native_plans(worker,groups,choices,priority,ready,compatible)
    jobs=Dict{Tuple{Int,Vector{NTuple{13,Int}}},Int}()
    instances=Tuple{Int,Vector{String}}[]
    payload=IOBuffer()
    for (group,choice) in zip(groups,choices)
        (;leader,rows,questions)=service_rows(group,choice,priority,ready)
        key=(leader,rows)
        prior=length(jobs)
        slot=get!(jobs,key,prior+1)
        if slot>prior
            println(payload,leader)
            println(payload,length(rows))
            for row in rows
                for x in row
                    print(payload,x,' ')
                end
            end
            println(payload)
        end
        push!(instances,(slot,questions))
    end
    input=IOBuffer()
    println(input,"30 ",length(jobs))
    println(input,Int(compatible))
    write(input,take!(payload))
    numbers=NativeActionCategory.exchange(worker,input,"service_plan")
    answers=Tuple{Int,Int,Int,Vector{Int}}[]
    i=1
    for _ in 1:length(jobs)
        program,goal,votes,n=numbers[i:i+3]
        n>=0 && votes>=0 && i+3+n<=length(numbers) || error("Invalid service projection")
        covered=numbers[i+4:i+3+n]
        issorted(covered) && allunique(covered) || error("Repeated service question")
        push!(answers,(program,goal,votes,covered))
        i+=4+n
    end
    i==length(numbers)+1 || error("Unbound service plan")
    results=NamedTuple[]
    for (group,(slot,names)) in zip(groups,instances)
        a,b,votes,ids=answers[slot]
        program=a==0 ? nothing : group[a]
        goal=b==0 ? nothing : group[b]
        questions=Set(names[ids])
        for (p,source) in ((program,:program),(goal,:public_goal))
            isnothing(p) || (p.source==source && hasproperty(p,:planning_service) && p.question in questions) ||
                error("Planning answer lost its provider")
        end
        votes<=length(group) || error("Unbound service vote")
        push!(results,(;votes,plan=(;program,goal,questions)))
    end
    (;results,diagrams=length(jobs))
end

function native_domain(worker,active,grouped,priority,ready,version,turn,compatible)
    (;scope,scopes,leaders,ordered)=native_leaders(worker,active,version,turn)
    groups=[grouped[k] for k in ordered]
    choices=[leaders[k] for k in ordered]
    reply=native_plans(worker,groups,choices,priority,ready,compatible)
    counts=Dict{PublicActionKey,Int}()
    plans=Dict{PublicActionKey,NamedTuple}()
    for (key,r) in zip(ordered,reply.results)
        counts[key]=r.votes
        plans[key]=r.plan
    end
    (;scope,scopes,leaders,counts,plans,keys_in_order=ordered,diagrams=reply.diagrams)
end

function native_service_order(worker,commands,scores,counts)
    n=length(commands)
    n==length(scores) && n>0 || error("Empty service ranking")
    input=IOBuffer()
    println(input,"31 ",n)
    for (k,s) in zip(commands,scores)
        a,x,y=k
        num,den=service_ratio(s)
        print(input,a,' ',x,' ',y,' ',num,' ',den,' ',counts[k],' ')
    end
    println(input)
    raw=NativeActionCategory.exchange(worker,input,"service_order")
    tied=first(raw)
    1<=tied<=n && length(raw)==1+n+tied || error("Invalid service order")
    order=raw[2:n+1]
    isperm(order) && raw[n+2:end]==order[1:tied] || error("Lost service or tie")
    (;order,ties=raw[n+2:end])
end
