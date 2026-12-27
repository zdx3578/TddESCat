# Offline only. Read this after the ordinary package in a disposable copy.
# No trial, grant, statistics or alternative opcode enters the live server.

# Recover the preimage of a set of output ports through the reader.
# A stable predicate t must satisfy t(step(x,a)) = t(x) AND t(step(start,a)).
# Check that equation in FinSets on *all* parent states and input symbols.
# A single observation has no continuation obligation.
FibrePredicate := function(section,program,words)
    local labels,quotient,observation,truth,read,steps,states,accept,zero,left,
          allowed,a,ps;
    labels:=FinSet1(section.width);
    quotient:=MapOfFinSets(labels,section.classes,FinSet1(Length(section.paths)));
    observation:=MapOfFinSets(Range(quotient),List(section.paths,
        w->1+ACDecisionBit(w in words)),FinSet1(2));
    truth:=PreCompose(quotient,observation);
    if program=fail then return Positions(AsList(truth),2); fi;
    states:=FinSet1(Length(program.read));
    read:=MapOfFinSets(states,program.read,labels);
    accept:=PreCompose(read,truth);
    if AsList(accept)[program.start]<>2 then return fail; fi;
    zero:=MapOfFinSets(states,List(program.read,v->1),Range(accept));
    steps:=program.successors{program.letters};
    allowed:=[];
    for a in [1..Length(steps)] do
        ps:=MapOfFinSets(states,steps[a],states);
        left:=PreCompose(ps,accept);
        if left=accept then Add(allowed,a);
        elif left<>zero then return fail; fi;
    od;
    return allowed;
end;

# Search the order of observable classes. Cumulative successful predicates
# factor through intersection. Their successive differences recover each
# demanded fibre, including aliased output ports, in original port order.
FibreProgram := function(section,program,profile)
    local outputs,extend,truth,k,letters,rank,symbol,paths;
    if section=fail or profile[1]<2 or profile[4]<2 then return fail; fi;
    outputs:=Filtered(section.paths,x->not IsEmpty(x));
    if IsEmpty(outputs) then return fail; fi;
    if program=fail then letters:=section.width;
    else letters:=Length(program.letters); fi;
    # Do not expand permutations with an invalid prefix.
    truth:=[]; paths:=[];
    extend:=function()
        local word,cut;
        if Length(paths)=Length(outputs) then return true; fi;
        for word in outputs do
            if word in paths then continue; fi;
            Add(paths,word);
            cut:=FibrePredicate(section,program,paths);
            if cut<>fail then
                Add(truth,cut);
                if extend() then return true; fi;
                Remove(truth);
            fi;
            Remove(paths);
        od;
        return false;
    end;
    if not extend() then return fail; fi;
    rank:=[];
    for symbol in [1..letters] do
        k:=PositionProperty(truth,t->symbol in t);
        if k=fail then k:=Length(truth)+1; fi;
        Add(rank,k);
    od;
    return Immutable(rec(rank:=rank,paths:=paths,cuts:=truth,
        width:=Length(section.ports),route:=Concatenation(paths,[[]]){rank}));
end;

# For increasing predicates, intersection of supports is maximum of
# entry ranks. Terminal rows and the intermediate observation table vanish.
FibreRows := function(plan,active,columns)
    local outside,outputs,i,j,k,c,group,visits;
    outside:=Length(plan.paths)+1;
    outputs:=List([1..plan.width],i->[]);
    if Length(columns)=1 then
        c:=columns[1];
        for i in active do
            for group in plan.route[c[i]] do Add(outputs[group],i); od;
        od;
        return rec(ports:=outputs,visits:=Length(active));
    fi;
    visits:=0;
    for i in active do
        k:=1;
        for c in columns do
            visits:=visits+1;
            j:=plan.rank[c[i]];
            if j>k then
                k:=j;
                if k=outside then break; fi;
            fi;
        od;
        if k<>outside then
            for group in plan.paths[k] do Add(outputs[group],i); od;
        fi;
    od;
    return rec(ports:=outputs,visits:=visits);
end;

FibreGoal := function(plan,n,permitted,columns)
    local active,classified;
    ACCheckGoalInput(n,permitted,columns);
    active:=Positions(permitted,2);
    classified:=FibreRows(plan,active,columns);
    # Conflict witnesses are order sensitive. They still read all original
    # columns, in particular even columns after an absorbing transition.
    return rec(answer:=ACGoalWitness(active,columns,classified.ports[1],classified.ports[2]),
               visits:=classified.visits,rows:=Length(active));
end;

# A sparse characteristic map is supplied as an injection and queried
# along a prefix inclusion. An absent label may be skipped only after
# checking it routes to no output. Never identify positions of two sources.
FibreJoin := function(n,right)
    local carrier,locations,keep,j,r,p,q,query;
    if n<1 or IsEmpty(right) or Length(Set(right))<>Length(right) or
       Minimum(right)<1 or Maximum(right)>n+Length(right) then Error("invalid join support"); fi;
    carrier:=FinSet1(n+Length(right));
    query:=MapOfFinSets(FinSet1(n),[1..n],carrier);
    r:=MapOfFinSets(FinSet1(Length(right)),right,carrier);
    locations:=[];
    for j in [1..Length(right)] do locations[right[j]]:=j; od;
    keep:=Set(Filtered(right,i->i<=n));
    p:=MapOfFinSets(FinSet1(Length(keep)),keep,Source(query));
    q:=MapOfFinSets(Source(p),locations{AsList(p)},Source(r));
    if PreCompose(p,query)<>PreCompose(q,r) then Error("broken restricted pullback"); fi;
    return Concatenation(AsList(p),AsList(q));
end;

FibreWire := function(section,program,plan)
    local result,word,part;
    if plan=fail then return [0]; fi;
    result:=[Length(plan.paths),Length(plan.rank)];
    Append(result,plan.rank);
    for part in [plan.paths,plan.cuts] do
        for word in part do Add(result,Length(word)); Append(result,word); od;
    od;
    Append(result,ACSectionWire(section));
    if program<>fail then
        Append(result,ACFoldWire(rec(program:=program,projection:=[])));
    fi;
    return result;
end;


# One mode records actual parent demand. Other modes replay a frozen
# proposal in a fresh benchmark process; no dispatch can grant it rights.
FibreAttach := function()
    local dir,settings,trace,out,oldgoal,oldjoin,programs,sections,plans,wire,
          permission,i,mode,remaining,record;
    dir:=DirectoriesPackageLibrary("ActionCognition","gap")[1];
    settings:=List(SplitString(StringFile(Filename(dir,"probe.in")),"","\n"),
        s->List(SplitString(s,""," "),Int));
    if ForAny(settings,r->fail in r) then Error("invalid bench input"); fi;
    mode:=settings[1][1];
    oldgoal:=ACJointGoalStatus; oldjoin:=ACJoinSupport;
    if mode=0 then
        trace:=Filename(dir,"observed.rows");
        ACJointGoalStatus:=function(program,n,permitted,columns)
            local result,sent;
            result:=oldgoal(program,n,permitted,columns);
            sent:=result.answer[1]+result.answer[2];
            AppendTo(trace,1," ",result.rows," ",sent," ",result.visits,"\n");
            return result;
        end;
        ACJoinSupport:=function(n,right)
            local result;
            result:=oldjoin(n,right);
            AppendTo(trace,2," ",n," ",QuoInt(Length(result),2)," ",n+Length(right),"\n");
            return result;
        end;
        return;
    fi;
    if not mode in [1,2] or Length(settings)<>1+2*mode then Error("invalid trial"); fi;
    if Length(settings[1])<>4 then Error("expected a trial size"); fi;
    programs:=[ACPublishedGoalFold,fail];
    sections:=List([[3,[3,2]],[2,[2]]],s->First(ACPublishedSections,
        r->r.width=s[1] and r.ports=s[2]));
    plans:=[];
    out:=OutputTextFile(Filename(dir,"inferred.rows"),false);
    SetPrintFormattingStatus(out,false);
    for i in [1,2] do
        if i=1 and programs[i]=fail then plans[i]:=fail;
        else plans[i]:=FibreProgram(sections[i],programs[i],settings[i+1]); fi;
        wire:=FibreWire(sections[i],programs[i],plans[i]);
        permission:=settings[1][i+1];
        if not permission in [0,1] then Error("invalid applicability"); fi;
        if permission=0 or plans[i]=fail or (mode=2 and settings[i+3]<>wire) then
            plans[i]:=fail;
            wire:=[0];
        fi;
        AppendTo(out,JoinStringsWithSeparator(List(wire,String)," "),"\n");
    od;
    CloseStream(out);
    # The audited prefix is outside all timing windows. Collect one row
    # per actual call, including a proposal which has lost its parent.
    trace:=Filename(dir,"actual.rows");
    remaining:=settings[1][4];
    record:=function(task,used,visits)
        AppendTo(trace,task," ",ACDecisionBit(used)," ",visits,"\n");
        remaining:=remaining-1;
    end;
    ACJointGoalStatus:=function(program,n,permitted,columns)
        local result,used;
        used:=plans[1]<>fail and IsIdenticalObj(program,programs[1]);
        if used then result:=FibreGoal(plans[1],n,permitted,columns);
        else result:=oldgoal(program,n,permitted,columns); fi;
        if remaining>0 then record(1,used,result.visits); fi;
        return result;
    end;
    if plans[2]<>fail and (plans[2].paths<>[[1]] or plans[2].rank<>[2,1]) then
        Error("missing sparse domain proof");
    fi;
    ACJoinSupport:=function(n,right)
        local result;
        if plans[2]<>fail then
            result:=FibreJoin(n,right);
            if remaining>0 then record(2,true,Length(right)); fi;
        else
            result:=oldjoin(n,right);
            if remaining>0 then record(2,false,n+Length(right)); fi;
        fi;
        return result;
    end;
end;

# Independent of the public split. All two-state machines on two letters,
# every start and every word through length four, plus repeated ports.
FibreChecks := function()
    local shape,enabled,trs,s,program,child,word,state,u,got,p,accepted,rows;
    shape:=ACGenerateSections(2,[2]);
    enabled:=[2,6,2,2];
    accepted:=0;
    for trs in Tuples(Tuples([1,2],2),2) do
        for s in [1,2] do
            program:=ACGenerateFold([1,2],trs,s).program;
            child:=FibreProgram(shape,program,enabled);
            if child=fail then continue; fi;
            accepted:=accepted+1;
            for word in Concatenation(List([0..4],n->Tuples([1,2],n))) do
                state:=s;
                for u in word do state:=trs[u][state]; od;
                got:=FibreRows(child,[1],List(word,i->[i])).ports;
                if got<>[Positions([state],2)] then Error("changed ordered transition"); fi;
            od;
        od;
    od;
    if accepted<>4 or FibreProgram(shape,fail,[1,6,2,2])<>fail or
       FibreProgram(shape,fail,[2,6,6,0])<>fail or
       FibreProgram(shape,ACGenerateFold([1,2],[[1,1],[2,2]],2).program,enabled)<>fail then
        Error("unwarranted factorization");
    fi;
    p:=FibreProgram(ACGenerateSections(3,[2,3,2]),ACPublishedGoalFold,enabled);
    rows:=FibreRows(p,[1..5],[[2,3,3,2,1],[3,3,2,1,3]]).ports;
    if rows<>[[1,3],[2],[1,3]] or FibreRows(p,[5,4,1],[[2,1,2,2,3]]).ports<>
            [[4,1],[5],[4,1]] then Error("changed port order or duplicate"); fi;
end;
