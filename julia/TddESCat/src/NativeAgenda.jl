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

function native_deadline(worker,rows,coverage,remaining,index)
    ids,names=agenda_labels(r.question for r in rows)
    input=IOBuffer()
    println(input,"33 ",length(rows))
    println(input,Int(!isempty(coverage)),' ',remaining,' ',index)
    for r in rows
        a,x,y=r.action
        print(input,a,' ',x,' ',y,' ',ids[r.question],' ',Int(r.admitted),' ',r.required,' ')
    end
    println(input)
    raw=NativeActionCategory.exchange(worker,input,"deadline")
    mode,rotation,slot,ticket=raw[1:4]
    mode in 0:2 && (length(raw)-4)%3==0 || error("Invalid native deadline")
    due=PublicActionKey[(raw[k],raw[k+1],raw[k+2]) for k in 5:3:length(raw)]
    issorted(due) && allunique(due) || error("Repeated experimental turn")
    if mode==0
        (rotation,slot,ticket)==(-1,0,0) || error("Unbound deadline")
        return (;due,turn=nothing,rotation=nothing,selected=nothing)
    elseif mode==1
        slot==ticket==0 || error("Coverage acquired an experiment")
        return (;due,turn=:coverage,rotation,selected=nothing)
    end
    selected=(action=due[slot],question=names[ticket])
    any(r->r.question==selected.question && r.action==selected.action &&
        r.admitted && r.required==remaining,rows) || error("Unbound experimental rotation")
    (;due,turn=:experiment,rotation,selected)
end

function native_front_row(p,priority,ready,resolved,reproduced,guided,operators)
    key=action_key(p.action)
    known=key in resolved
    hist=known && p.source==:relation && p.reason=="test_history_response"
    qualified=get(something(get(p,:control_use,nothing),(;)),:mode,nothing)==:adopt
    revived=p.source==:relation && p.reason=="probe_blocked_query" && !isempty(get(last(p.subject),:reopened,()))
    visual=spatial_start_candidate(p) && p.reason!="test_unbound_spatial_action" && !hasproperty(p,:contact_retry)
    flags=(p.question in priority,p.question in ready,known,key in reproduced,p.control,
        p.source==:repeat_confirmation,hasproperty(p,:control_use),p.control && qualified,
        hasproperty(p,:policy_conflict_probe),hasproperty(p,:control_recheck),hist,
        hist && observational_history_start(p),hasproperty(p,:common_probe),
        hasproperty(p,:endpoint_repetition),hasproperty(p,:permutation_probe),
        hasproperty(p,:goal_continuation),hasproperty(p,:visual_continuation),visual,revived,
        hasproperty(p,:operational_probe),hasproperty(p,:slot_probes),hasproperty(p,:pulse_probe),
        guided,hasproperty(p,:operator_probe) && p.question in operators)
    word=0
    for j in eachindex(flags)
        word|=Int(flags[j])<<(j-1)
    end
    rank=hasproperty(p,:operational_probe) ? Tuple(p.operational_probe.priority) : (0,0,0,0,0,0,0)
    (word,rank...)::NTuple{8,Int}
end

function native_front(worker,admissible,priority,service_ready,offers,grouped,settings)
    open=isempty(get(settings,:branches,())) && isempty(get(settings,:history,()))
    policy=(get(settings,:control_routing,false),open,get(settings,:operational_experiments,true),
        get(settings,:common_experiments,true),get(settings,:permutation_experiments,true),
        get(settings,:slot_experiments,true),get(settings,:pulse_experiments,true))
    history=get(settings,:revisits,nothing)
    resolved=isnothing(history) ? Set{PublicActionKey}() : Set(history.resolved)
    reproduced=isnothing(history) ? Set{PublicActionKey}() : Set(get(history,:reproduced,()))
    operators=Set(get(settings,:operator_reopened,()))
    guides=nothing
    if open && last(policy) && isempty(get(settings,:pulse_reopened,())) &&
            any(p->hasproperty(p,:pulse_probe) && hasproperty(p.pulse_probe,:same_command),offers)
        _,guides=transferred_contrasts(grouped,admissible)
    end
    labels=Dict{NTuple{8,Int},Int}()
    ids=Int[]; payload=IOBuffer()
    for p in admissible
        guided=!isnothing(guides) && p.unit==:controlled_contrast && !p.control && p.action["id"]==6 &&
            (p.source==:relation && p.reason=="probe_blocked_query" ||
             p.source==:endpoint && p.reason=="test_endpoint_transform") &&
            !isempty(get(guides,action_key(p.action),()))
        row=native_front_row(p,priority,service_ready,resolved,reproduced,guided,operators)
        n=length(labels)
        id=get!(labels,row,n+1)
        push!(ids,id)
        if id>n
            for x in row
                print(payload,x,' ')
            end
        end
    end
    input=IOBuffer()
    println(input,"32 ",length(labels))
    println(input,join(Int.(policy),' '))
    write(input,take!(payload))
    println(input)
    wire=NativeActionCategory.exchange(worker,input,"service_front")
    mode,wider,deferred=wire[1:3]
    chosen=wire[4:end]
    mode in 0:12 && wider in 0:1 && 0<=deferred<length(labels) &&
        !isempty(chosen) && allunique(chosen) && all(i->1<=i<=length(labels),chosen) ||
        error("Invalid service restriction")
    selected=BitSet(chosen)
    domain=admissible[findall(i->i in selected,ids)]
    preferred=wider==1 ? service_ready : priority
    all(p->p.question in preferred,domain) || error("Service outside the frozen round")
    recheck=mode<10 ? nothing : (purpose=(:qualified,:control_conflict,:local_recheck)[mode-9],)
    (;admissible=domain,priority=preferred,recheck,operational_experiment=mode==2,common_experiment=mode==3,
        permutation_experiment=mode==5,slot_experiment=mode==6,pulse_experiment=mode in (7,8),
        shared_guides=mode==8 ? guides : nothing,operator_experiment=mode==9)
end

# Bind exact historical evidence first. Equal boolean profiles can use
# a common decision while retaining all of their independent questions.
function native_round(worker,available,service,endpoint_pending,protect,remaining,control_index,priorities,
                      history,visual,branches,starts_history)
    facts=Dict{String,NTuple{3,Int}}()
    for p in available
        q=p.question
        v=get(facts,q,(0,0,0))
        root=get(p,:root_consequence,nothing)
        funded=protect && p.control && !isnothing(root) && !isnothing(root.guaranteed) &&
            root.guaranteed<remaining
        metered=hasproperty(p,:metered_offer)
        confirmation=p.source==:repeat_confirmation
        first_check=p.control && metered && p.reason==REVISIT_SPATIAL_CONTROL &&
            first_metered_encounter(control_index,p,priorities)
        review=p.source==:relation && p.reason=="test_context_transfer" &&
            get(last(p.subject),:revision_review,false)
        opening=hasproperty(p,:endpoint_repetition) || hasproperty(p,:common_probe) ||
            hasproperty(p,:operational_probe) && first(p.operational_probe.priority)==1
        flags=(q in service.remaining,haskey(service.blocked,q) || q in endpoint_pending,
            q in history,q in visual,q in branches,funded,p.control || confirmation,
            confirmation || p.control && !metered,first_check,review,opening,p.source===:operational,
            starts_history(p))
        mask=v[1]
        for k in eachindex(flags)
            mask|=Int(flags[k])<<(k-1)
        end
        phase=motion_phase(p)
        facts[q]=(mask,v[2]+(phase===:restore_input),v[3]+(phase===:validate_return))
    end
    # Only uniqueness matters for immediate reversal. Two identical
    # witnesses are two options, so count them before interning.
    classes=Dict{NTuple{3,Int},Vector{String}}()
    for (q,(mask,a,b)) in facts
        push!(get!(Vector{String},classes,(mask,min(a,2),min(b,2))),q)
    end
    profile=sort!(collect(keys(classes)))
    # If one class has multiple questions carrying a motion witness,
    # mark it as nonexclusive. Do not let grouping create uniqueness.
    rows=NTuple{3,Int}[]
    inverse=Dict{NTuple{3,Int},Int}()
    ids=Int[]
    for key in profile
        mask,a,b=key
        n=length(classes[key])
        row=(mask,min(n*a,2),min(n*b,2))
        slot=get!(inverse,row,length(inverse)+1)
        slot>length(rows) && push!(rows,row)
        push!(ids,slot)
    end
    isempty(rows) && error("Empty public service round")
    input=IOBuffer()
    println(input,"34 ",length(rows))
    for (mask,a,b) in rows
        print(input,mask,' ',a,' ',b,' ')
    end
    println(input)
    wire=NativeActionCategory.exchange(worker,input,"round")
    length(wire)==length(rows)+2 && all(x->x in 0:1,wire[1:2]) && all(x->x in 0:7,@view wire[3:end]) ||
        error("Invalid native service round")
    ready=Set{String}(); next=Set{String}(); starts=Set{String}()
    for (key,slot) in zip(profile,ids)
        code=wire[2+slot]
        code&1!=0 && union!(ready,classes[key])
        code&2!=0 && union!(next,classes[key])
        code&4!=0 && union!(starts,classes[key])
    end
    !isempty(ready) && issubset(branches,next) || error("Native round lost a paid continuation")
    (;round_ready=ready,fresh=wire[1]==1,committed_control=wire[2]==1,
       branch_continuations=next,history_starts=starts)
end
function native_duties(worker,leaders,missing,duties,joint,deferred)
    tiers=map(duties) do d
        k=Int(first(d)-'0')+1
        k==5 ? 6 : k==4 && d ∉ deferred ? 5 : k
    end
    classes=Dict{BitSet,Int}()
    ids=Int[]
    payload=IOBuffer()
    for gaps in missing
        n=length(classes)
        id=get!(classes,gaps,n+1)
        if id>n
            println(payload,length(gaps))
            isempty(gaps) || println(payload,join(gaps,' '))
        end
        push!(ids,id)
    end
    input=IOBuffer()
    println(input,"35 ",length(classes))
    println(input,Int(joint),' ',length(tiers))
    println(input,join(tiers,' '))
    write(input,take!(payload))
    wire=NativeActionCategory.exchange(worker,input,"duties")
    status=first(wire)
    status in (0,1+Int(joint)) && (status==0)==any(isempty,missing) || error("Wrong service obligation verdict")
    cut=status==2 ? 8 : 2
    conflict=nothing
    if status!=0
        n=wire[cut]
        cut+=1
        0<n<=length(duties) && cut+2n<=length(wire) || error("Missing duty witnesses")
        selected=wire[cut:2:cut+2n-1]
        slots=wire[cut+1:2:cut+2n-1]
        cut+=2n
        issorted(selected) && allunique(selected) && last(selected)<=length(duties) && first(selected)>0 ||
            error("Invalid duty conflict")
        representatives=zeros(Int,length(classes))
        for i in eachindex(ids)
            representatives[ids[i]]==0 && (representatives[ids[i]]=i)
        end
        chosen=BitSet(selected)
        all(row->!isdisjoint(chosen,row),keys(classes)) || error("Duty set did not cover the conflict")
        deletion=NamedTuple[]
        for (column,id) in zip(selected,slots)
            row=representatives[id]
            intersect(chosen,missing[row])==BitSet([column]) || error("Wrong deletion witness")
            push!(deletion,(;column,source=leaders[row]))
        end
        requirements=[(;source=i,columns=collect(gaps)) for (i,gaps) in zip(leaders,missing)]
        conflict=(;status=:covered,selected,requirements,deletion,unresolved=Int[])
    end
    winners=BitSet(@view wire[cut:end])
    !isempty(winners) && first(winners)>0 && last(winners)<=length(classes) &&
        length(winners)==length(wire)-cut+1 || error("Unbound continuation winner")
    eligible=leaders[findall(i->i in winners,ids)]
    status==2 && return (;duties,eligible,conflict,unserved_by_priority=Tuple(wire[2:7]))
    (;duties,eligible,conflict)
end

const COMPARISON_UNITS=(:fair_service,:guaranteed_actions,:worst_remaining_fraction,
    :goal_and_guaranteed_exclusions,:guaranteed_exclusions,:conditional_exclusions)

function comparison_classes(rows,bounds,compact)
    goals=Dict{Any,Int}()
    scopes=Dict{Any,Int}()
    contracts=Dict{Any,Int}()
    labels=Dict{NTuple{8,Int},Int}()
    ids=Int[]
    label!(d,k)=get!(d,k,length(d)+1)
    for (i,r) in pairs(rows)
        g,s=r.goal,r.science
        goal=isnothing(g) ? 0 : label!(goals,g.domain)
        steps=isnothing(g) ? -1 : something(g.guaranteed,-1)
        b=isnothing(bounds) ? nothing : bounds[i]
        key=if isnothing(s) || s.status!=:compared || (!isnothing(b) && b.status!=:compared)
            (goal,steps,isnothing(s) ? 0 : -1,0,0,0,0,0)
        else
            contract=compact ? Set((c.reader,c.family,c.window,c.phase,c.required) for c in s.readers) :
                Set((c.family,c.window,c.phase) for c in s.readers)
            (goal,steps,label!(scopes,s.domain),s.guaranteed,s.conditional,label!(contracts,contract),
             isnothing(b) ? 0 : b.population,isnothing(b) ? 0 : b.worst)
        end
        push!(ids,label!(labels,key))
    end
    classes=Vector{NTuple{8,Int}}(undef,length(labels))
    for (k,i) in labels
        classes[i]=k
    end
    (;classes,ids)
end

function native_scores(worker,rows,merits,bounds;tradeoffs=false,compact=false)
    (;classes,ids)=comparison_classes(rows,bounds,compact)
    n=length(classes)
    input=IOBuffer()
    println(input,"36 ",n)
    println(input,Int(tradeoffs),' ',Int(!isnothing(bounds)))
    for row in classes, x in row
        print(input,x,' ')
    end
    println(input)
    result=NativeActionCategory.exchange(worker,input,"comparison")
    code=first(result)
    if code in (0,1)
        length(result)==1 || error("Unexpected fair-service scale")
        return (;unit=:fair_service,values=code==0 ? merits : zeros(Int,length(rows)))
    end
    2<=code<=length(COMPARISON_UNITS) && length(result)==2*n+1 ||
        error("Incomplete command comparison")
    nums=@view result[2:n+1]
    dens=@view result[n+2:end]
    all(d->code==3 ? d>0 : d==1,dens) || error("Invalid comparison denominators")
    values=code==3 ? [nums[i]//dens[i] for i in ids] : nums[ids]
    (;unit=COMPARISON_UNITS[code],values)
end
