# Generators for a pure subproblem. The input consists of observations
# in one closed scope, partitioned by the already known part of the key.
# A result is indexed by *every* original candidate, including aliases.
# A compiled program is a DAG of equality histograms, with a total map
# from the original four signed obligations per definition to its nodes.
#
# Types: ordered readings, histogram expressions, pair counts, gains,
# observed image of readings, observed image of expressions.
BindGlobal("ACGainTypes",[
    [1,0,0],[2,1,0],[3,2,0],[4,3,0],
    [5,1,0],[6,2,0],[1,5,0],[2,6,0],[4,4,5],[3,3,6]
]);
BindGlobal("ACGainRoot",[[1,0,0],[2,1,0],[3,2,0],[4,3,0]]);

# Type alone cannot show that a pullback reinstates the original index.
# Check the two pure maps and the scopes of their binders explicitly.
ACCheckGenerator := function(code)
    local base,binders,stack,i,r,k;
    ACTypeGraph(code,ACGainTypes);
    base:=[]; binders:=[]; stack:=[];
    for i in [1..Length(code)] do
        r:=code[i]; k:=r[1];
        if r[2]<>i-1 then Error("skipped generator dependency"); fi;
        if k<=4 then Add(base,k);
        elif k<=6 then
            if k in binders or Length(base)<>k-4 then Error("bad image domain"); fi;
            Add(binders,k); Add(stack,i);
        elif k<=8 then
            if code[i-1][1]<>k-2 then Error("unbound image"); fi;
        elif IsEmpty(stack) or Remove(stack)<>r[3] or code[r[3]][1]<>k-4 then
            Error("substituted inverse");
        fi;
    od;
    if base<>[1,2,3,4] or not IsEmpty(stack) then Error("incomplete generator"); fi;
end;

# One rewrite schema for a map A -> B. Factor its argument table through
# the observed image, run the map there, pull the result back along the
# saved surjection. Nested maps are allowed. No executable text is emitted.
ACMapFactor := function(code,site)
    local types,domain,range,first,last,i,r,child,stack,ref;
    ACCheckGenerator(code);
    if not site in [2,3] then Error("effectful or unknown map"); fi;
    types:=ACTypeGraph(code,ACGainTypes);
    first:=PositionProperty(code,r->r[1]=site);
    domain:=types[first-1];
    if code[first-1][1] in [7,8] then Error("map already factored"); fi;
    range:=5-domain;
    last:=First([first..Length(code)],i->types[i]=range);
    # Include any existing inner pullback in the body.
    while last<Length(code) and types[last+1]=range do last:=last+1; od;
    child:=[]; ref:=[];
    for i in [1..Length(code)] do
        if i=first then
            stack:=Length(child)+1;
            Add(child,[4+domain,Length(child),0]);
            Add(child,[6+domain,Length(child),0]);
        fi;
        r:=code[i]; ref[i]:=Length(child)+1;
        if r[3]=0 then Add(child,[r[1],Length(child),0]);
        else Add(child,[r[1],Length(child),ref[r[3]]]); fi;
        if i=last then Add(child,[8+domain,Length(child),stack]); fi;
    od;
    ACCheckGenerator(child);
    return child;
end;

# Replay the modifier from the parent's closed work trace. Rank candidate
# insertions by actually repeated row visits. The caller must still verify
# equality and cost on a later, disjoint task before publication.
ACModifyGenerator := function(code,profile)
    local sites,winner,gain,i,site,avoided;
    ACCheckGenerator(code);
    if IsEmpty(profile) or not ForAll(profile,p->Length(p)=5 and ForAll(p,IsPosInt)
        and p[2]>=p[3] and p[4]>=p[5]) then Error("bad closed profile"); fi;
    sites:=[]; winner:=0; gain:=0;
    for i in [2..Length(code)] do
        site:=code[i][1];
        if not site in [2,3] or code[i-1][1] in [7,8] then continue; fi;
        if site=2 then avoided:=Sum(profile,p->4*p[1]*(p[2]-p[3]));
        else avoided:=Sum(profile,p->p[1]*(p[4]-p[5])); fi;
        Add(sites,[i,site,avoided]);
        if avoided>gain then gain:=avoided; winner:=site; fi;
    od;
    if winner=0 then return rec(sites:=sites,site:=0,code:=code); fi;
    return rec(sites:=sites,site:=winner,code:=ACMapFactor(code,winner));
end;

# Densify by first occurrence. Positive dense labels on entry keep the
# array bounded. Never use the coloring of one candidate as another's.
ACGainKey := function(values)
    local labels,ids,next,k;
    labels:=[]; ids:=[]; next:=0;
    for k in values do
        if not IsBound(labels[k]) then next:=next+1; labels[k]:=next; fi;
        Add(ids,labels[k]);
    od;
    return ids;
end;

ACGainImage := function(table)
    local image;
    image:=Set(table);
    return rec(values:=image,projection:=List(table,x->PositionSorted(image,x)));
end;

# The image of the four histogram obligations is known from their
# producers. Construct it before expanding repeated (group) and
# (group,answer) nodes. Order exactly as Set([[1,0],[3,i],[5,0],[7,i]]).
ACGainTermImage := function(width)
    local values,projection,i;
    values:=[[1,0]]; projection:=[];
    for i in [1..width] do
        values[i+1]:=[3,i];
        values[width+2+i]:=[7,i];
        Append(projection,[1,i+1,width+2,width+2+i]);
    od;
    values[width+2]:=[5,0];
    return rec(values:=values,projection:=projection);
end;

# An injective encoding of all three operands, not an authority or a
# digest. Keep at most the last checked immutable definition per service.
# Columns, coefficients, costs and evidence are never cached here.
ACGainDefinition := function(state,key)
    local value,code;
    if not IsPosInt(key) or key>=2*16^30 then Error("oversized gain definition"); fi;
    if IsBound(state.gainKey) and state.gainKey=key then return state.gainCode; fi;
    value:=key; code:=[];
    while value>1 do
        Add(code,[QuoInt(value,256) mod 16,QuoInt(value,16) mod 16,value mod 16]);
        value:=QuoInt(value,4096);
    od;
    if value<>1 then Error("truncated gain definition"); fi;
    code:=Reversed(code);
    ACCheckGenerator(code);
    state.gainCode:=Immutable(code);
    state.gainKey:=key;
    return state.gainCode;
end;

# Called only with a type-checked definition from the current request
# or the release proof. Inputs are checked anew even on a definition hit.
ACInstantiateGain := function(code,group,readings,aliases,answer)
    local n,program,i,r,op,table,maps,j;
    n:=Length(group);
    if n=0 or IsEmpty(readings) or not ForAll(Concatenation([group,answer],readings),
       v->Length(v)=n and ForAll(v,x->IsInt(x) and x>0 and x<=n)) then
        Error("expected a total bounded categorical table");
    fi;
    if Set(aliases)<>[1..Length(readings)] then Error("missing gain definition"); fi;
    program:=rec(group:=group,answer:=answer,readProjection:=[],termProjection:=[]);
    maps:=[];
    for i in [1..Length(code)] do
        r:=code[i]; op:=r[1];
        if op=1 then
            table:=List(readings,ACGainKey);
            # Image along an onto alias map has the very same values.
            # Move only the projection through the map, never the labels.
            if code[i+1][1]<>5 then table:=table{aliases}; fi;
        elif op=2 then
            program.readings:=table;
            if code[i+1][1]<>6 then
                table:=[];
                for j in [1..Length(program.readings)] do
                    Append(table,[[1,0],[3,j],[5,0],[7,j]]);
                od;
            fi;
        elif op=3 then program.terms:=table;
        elif op=4 then program.signs:=[1,-1,-1,1];
        elif op=5 then
            if Length(table)=1 then maps[i]:=rec(values:=table,projection:=aliases);
            else
                maps[i]:=ACGainImage(table);
                maps[i].projection:=maps[i].projection{aliases};
            fi;
        elif op=6 then maps[i]:=ACGainTermImage(Length(program.readings));
        elif op in [7,8] then table:=maps[r[2]].values;
        elif op=9 then program.readProjection:=maps[r[3]].projection;
        elif op=10 then program.termProjection:=maps[r[3]].projection;
        fi;
    od;
    return program;
end;

ACGenerateGain := function(code,group,readings,aliases,answer)
    ACCheckGenerator(code);
    return ACInstantiateGain(code,group,readings,aliases,answer);
end;

# Mixed radix is injective on this scope. Each histogram contributes
# sum_f binom(f,2) without materializing a list of unordered pairs.
ACGainPairs := function(keys)
    return Sum(Collected(keys),p->QuoInt(p[2]*(p[2]-1),2));
end;

ACRunGain := function(p)
    local radix,base,terms,term,keys,counts,gains,i;
    radix:=Length(p.group)+1;
    base:=radix*p.group;
    counts:=[];
    for term in p.terms do
        if term[1]=1 then keys:=p.group;
        elif term[1]=3 then keys:=base+p.readings[term[2]];
        elif term[1]=5 then keys:=base+p.answer;
        elif term[1]=7 then keys:=radix*(base+p.readings[term[2]])+p.answer;
        else Error("unrecognized count projection"); fi;
        Add(counts,ACGainPairs(keys));
    od;
    gains:=[];
    if IsEmpty(p.termProjection) then
        for i in [1..Length(p.readings)] do Add(gains,p.signs*counts{[4*i-3..4*i]}); od;
    else
        # Pull back by index in place. The proof still exposes the whole
        # ordered surjection, including each repeated signed occurrence.
        terms:=p.termProjection;
        for i in [1..Length(p.readings)] do
            Add(gains,counts[terms[4*i-3]]-counts[terms[4*i-2]]
                      -counts[terms[4*i-1]]+counts[terms[4*i]]);
        od;
    fi;
    if not IsEmpty(p.readProjection) then gains:=gains{p.readProjection}; fi;
    return rec(counts:=counts,gains:=gains);
end;

ACGainReport := function(state,definition,group,readings,aliases,answer,verbose)
    local start,compiled,ended,program,result,header,stats,code;
    start:=NanosecondsSinceEpoch();
    if IsInt(definition) then
        code:=ACGainDefinition(state,definition);
        program:=ACInstantiateGain(code,group,readings,aliases,answer);
    else
        program:=ACGenerateGain(definition,group,readings,aliases,answer);
    fi;
    compiled:=NanosecondsSinceEpoch();
    result:=ACRunGain(program);
    ended:=NanosecondsSinceEpoch();
    header:=[Length(program.readings),Length(program.terms),compiled-start,ended-compiled];
    if not verbose then return Concatenation(header,result.gains); fi;
    # Discovery-only diagnostics. No speculative profiling in live calls.
    stats:=[Length(group),Length(program.readings),Length(Set(program.readings)),
            Length(program.terms),Length(Set(program.terms))];
    return Concatenation(header,result.gains,stats,
        [Length(program.readProjection)],program.readProjection,
        [Length(program.termProjection)],program.termProjection,
        Flat(program.terms),result.counts);
end;

ACPackedGain := function(state,code,group,keys,aliases,answer,verbose)
    if not verbose in [0,1] then
        Error("unknown gain mode");
    fi;
    return ACGainReport(state,code,group,keys,aliases,answer,verbose=1);
end;

ACModifierWire := function(code,profile)
    local edit;
    edit:=ACModifyGenerator(code,profile);
    return Concatenation([edit.site,Length(edit.sites),Length(edit.code)],Flat(edit.sites),Flat(edit.code));
end;

# Load only the two independently accepted sets of numeric profiles.
# Reapply the very same modifier to its own previous output. A missing
# ancestor, malformed record or different generated graph fails closed.
ACReleaseGain := function(payload)
    local lines,code,line,data,columns,edit;
    lines:=SplitString(payload,"","\n");
    if Length(lines)<3 or Int(lines[1])<>Length(lines)-2 then Error("missing method ancestor"); fi;
    code:=ACGainRoot;
    for line in lines{[2..Length(lines)-1]} do
        data:=List(SplitString(line,""," "),Int);
        if not ForAll(data,IsPosInt) or Length(data)<>5*data[1]+1 then Error("unsealed method"); fi;
        columns:=List([1..data[1]],i->data{[5*i-3..5*i+1]});
        edit:=ACModifyGenerator(code,columns);
        if edit.site=0 then Error("no closed improvement"); fi;
        code:=edit.code;
    od;
    if Concatenation([Length(code)],Flat(code))<>List(SplitString(Last(lines),""," "),Int) then
        Error("stale published method");
    fi;
    return code;
end;

BindGlobal("ACPublishedGain",Immutable(ACReleaseGain(StringFile(
    Filename(DirectoriesPackageLibrary("ActionCognition","gap"),"gain.proof")))));

ACGainSelect := function(group,columns,aliases,answer)
    local p,result,best,winners;
    p:=ACInstantiateGain(ACPublishedGain,group,columns,aliases,answer);
    result:=ACRunGain(p);
    best:=Maximum(result.gains);
    winners:=Positions(result.gains,best);
    return Concatenation([Length(p.readings),Length(p.terms),best],winners);
end;

# Infer the smallest sufficient reader of a finite sequence. The inputs
# describe a pure computation, not syntax positions. A proposed merger
# must survive every later symbol, including symbols absent in this batch.
# Keep a concrete separating pair and letter at each split.
ACGenerateFold := function(outputs, transitions, start)
    local n, alphabet, states, step, ids, first, edits, cols, refined, k,
          i, peer, a, left, right, read, carriers, target, collapse, maps,
          report, terminal, labels, classes, program;
    n:=Length(outputs);
    states:=[1..n];
    if n=0 or not start in states or IsEmpty(transitions) or
       not ForAll(outputs,IsPosInt) or
       not ForAll(transitions,t->Length(t)=n and ForAll(t,x->x in states)) then
        Error("incomplete observation or successor");
    fi;
    alphabet:=[1..Length(transitions)];
    ids:=ACGainImage(outputs).projection;
    edits:=[];
    while true do
        first:=List([1..Maximum(ids)],j->Position(ids,j));
        cols:=List(transitions,t->ids{t});
        refined:=ACGainImage(List(states,j->Concatenation([ids[j]],List(cols,c->c[j])))).projection;
        if refined=ids then break; fi;
        for i in states do
            peer:=first[ids[i]];
            if refined[peer]<>refined[i] then
                a:=First(alphabet,j->cols[j][peer]<>cols[j][i]);
                Add(edits,[peer,i,a,transitions[a][peer],transitions[a][i]]);
            fi;
        od;
        ids:=refined;
    od;
    # Check each square in FinSets. Equality of the observations at
    # the representatives alone would miss later distinguishing words.
    k:=Length(first);
    carriers:=FinSet1(n);
    target:=FinSet1(k);
    collapse:=MapOfFinSets(carriers,ids,target);
    labels:=Set(outputs);
    left:=MapOfFinSets(carriers,List(outputs,x->PositionSorted(labels,x)),FinSet1(Length(labels)));
    read:=outputs{first};
    right:=MapOfFinSets(target,List(read,x->PositionSorted(labels,x)),Range(left));
    if PreCompose(collapse,right)<>left then Error("lost observation"); fi;
    maps:=[];
    for a in alphabet do
        step:=MapOfFinSets(carriers,transitions[a],carriers);
        report:=MapOfFinSets(target,cols[a]{first},target);
        if PreCompose(step,collapse)<>PreCompose(collapse,report) then Error("broken action transfer"); fi;
        Add(maps,AsList(report));
    od;
    classes:=ACGainImage(maps);
    terminal:=List([1..k],j->ForAll(classes.values,c->c[j]=j));
    program:=rec(start:=ids[start], read:=read, successors:=classes.values,
                 letters:=classes.projection, terminal:=terminal);
    return Immutable(rec(program:=program, projection:=ids, splits:=edits, representatives:=first));
end;

# Induce a reader for finite sets of simultaneous obligations. Commuting,
# repeatable observations are required by this particular presentation.
# Context-sensitive computations instead supply their ordered transitions.
ACGenerateSetFold := function(symbols, outputs)
    local supports, steps;
    if not IsPosInt(symbols) or Length(outputs)<>2^symbols then
        Error("incomplete set observations");
    fi;
    supports:=Set(Combinations([1..symbols]));
    steps:=List([1..symbols],a->List(supports,s->PositionSorted(supports,Union(s,[a]))));
    return ACGenerateFold(outputs,steps,PositionSorted(supports,[]));
end;

# Consult the existing finite diagram for every generating support.
# No control, event, permission or timing is part of the residual code.
ACGoalObservation := function()
    local supports,n,values,columns,answer,out,i;
    supports:=Set(Combinations([1..3]));
    n:=Length(supports);
    values:=List(supports,s->Concatenation(s,List([1..3-Length(s)],i->3)));
    columns:=TransposedMat(values);
    answer:=ACObserveGoalStatus(n,List([1..n],i->2),columns);
    out:=List([1..n],i->1);
    for i in [1..answer[1]] do out[answer[3+i]]:=3; od;
    for i in [1..answer[2]] do out[answer[3+answer[1]+i]]:=2; od;
    return out;
end;

ACFoldWire := function(g)
    local p,stops,entry;
    p:=g.program;
    stops:=[];
    for entry in p.terminal do
        if entry then Add(stops,1); else Add(stops,0); fi;
    od;
    return Concatenation([Length(p.read),p.start,Length(p.successors)],
        p.read,p.letters,Flat(p.successors),stops,g.projection);
end;

# Rebuild from the mathematical observation, not from a dispatch trace.
# The external checker binds each digest to all timings, sources, answers
# and disjoint domains. A new task never inherits action eligibility.
ACReleaseGoalFold := function(payload)
    local lines,rows,g;
    lines:=SplitString(payload,"","\n");
    if Length(lines)<>4 then Error("incomplete fold release"); fi;
    rows:=List(lines,s->List(SplitString(s,""," "),Int));
    if not ForAll(rows{[2..4]},x->Length(x)=4 and ForAll(x,IsPosInt) and
            x[2]>x[3] and x[4]<2^256) or Length(Set(List([2..4],i->rows[i][4])))<>3 then
        Error("unverified fold improvement");
    fi;
    g:=ACGenerateSetFold(3,ACGoalObservation());
    if rows[1]<>ACFoldWire(g) then Error("changed observation or program"); fi;
    return g.program;
end;

BindGlobal("ACPublishedGoalFold",ACReleaseGoalFold(StringFile(
    Filename(DirectoriesPackageLibrary("ActionCognition","gap"),"goal.proof"))));

# Generate a classifier for a family of finite point pullbacks. Probe the
# coproduct of all points, not just labels present on a training task.
# Its action is determined on every input by restriction along the reader.
# The column image merges only points that feed exactly the same ports.
ACGenerateSections := function(width,wanted)
    local domain,basis,paths,k,i,image,projection,port,truth,induced;
    if not IsPosInt(width) or IsEmpty(wanted) or not ForAll(wanted,x->x in [1..width]) then
        Error("invalid finite observation");
    fi;
    domain:=[1..width];
    basis:=ACConstructLabelFibres(domain,domain,width,wanted);
    paths:=List(domain,x->[]);
    for k in [1..Length(basis)] do
        for i in basis[k] do Add(paths[i],k); od;
    od;
    image:=ACGainImage(paths);
    projection:=MapOfFinSets(FinSet1(width),image.projection,FinSet1(Length(image.values)));
    for k in [1..Length(basis)] do
        port:=k;
        truth:=MapOfFinSets(Source(projection),
            List(domain,i->Position([false,true],i in basis[port])),FinSet1(2));
        induced:=MapOfFinSets(Range(projection),
            List(image.values,word->Position([false,true],port in word)),FinSet1(2));
        if PreCompose(projection,induced)<>truth then Error("non-natural finite section"); fi;
    od;
    return Immutable(rec(width:=width,ports:=wanted,classes:=image.projection,paths:=image.values));
end;

# A classifier holds no command, binding, answer or claim. Even two
# indistinguishable points keep both source occurrences, in input order.
ACRunSections := function(method,active,labels)
    local result,i,port;
    if Length(active)<>Length(labels) then Error("wrong finite carrier"); fi;
    result:=List(method.ports,x->[]);
    for i in [1..Length(active)] do
        for port in method.paths[method.classes[labels[i]]] do Add(result[port],active[i]); od;
    od;
    return result;
end;

ACSectionWire := function(method)
    local result,word;
    result:=Concatenation([method.width,Length(method.ports)],method.ports,method.classes,[Length(method.paths)]);
    for word in method.paths do Add(result,Length(word)); Append(result,word); od;
    return result;
end;

# The compact file contains no game or answers. Rebuild every method
# from CAP, check the complete wire and require lower costs for each
# independent family and phase. A retired release uses the original CAP
# implementation, including for inputs not covered by a generated method.
ACReleaseSections := function(payload)
    local rows,n,programs,i,wire,program,measures;
    rows:=List(SplitString(payload,"","\n"),s->List(SplitString(s,""," "),Int));
    if rows=[[0]] then return []; fi;
    if IsEmpty(rows) or Length(rows[1])<>1 or not IsPosInt(rows[1][1]) then
        Error("invalid section release");
    fi;
    n:=rows[1][1];
    if Length(rows)<>n+7 then Error("missing section evaluation"); fi;
    programs:=[];
    for i in [2..n+1] do
        wire:=rows[i];
        if Length(wire)<4 or not IsPosInt(wire[2]) or wire[2]+2>=Length(wire) or
            not IsPosInt(wire[1]) or wire[1]>Length(wire) then Error("missing section diagram"); fi;
        program:=ACGenerateSections(wire[1],wire{[3..2+wire[2]]});
        if ACSectionWire(program)<>wire or program in programs then Error("stale section program"); fi;
        Add(programs,program);
    od;
    measures:=rows{[n+2..n+7]};
    if not ForAll(measures,r->Length(r)=7 and ForAll(r,IsPosInt) and r[3]>r[4] and
        r[5]>r[6] and r[7]<2^256) or Length(Set(measures,Last))<>6 then
        Error("unverified section costs");
    fi;
    return Immutable(programs);
end;

BindGlobal("ACPublishedSections",ACReleaseSections(StringFile(Filename(DirectoriesPackageLibrary("ActionCognition","gap"),"sections.proof"))));

InstallGlobalFunction(ACLabelFibres,function(active,labels,width,wanted)
    local method;
    for method in ACPublishedSections do
        if method.width=width and method.ports=wanted then return ACRunSections(method,active,labels); fi;
    od;
    return ACConstructLabelFibres(active,labels,width,wanted);
end);
