# A typed, closed set of pre-action constructors. A row is [operation,
# operand, operand]. Zero is absent. There is no eval, user function,
# label, history index, exercise ID or writable service in this language.
# Types 1..7: a bound finite member set, legal point, indexed differences
# (grid units), per-member costs, subobject of indices, relation on that
# subobject, observable word. Numeric units belong to a program, never
# to a shared partition. A word is only comparable inside one program.
BindGlobal("ACReadTypes",[
    [1,0,0], [2,0,0], [3,2,1],
    [4,3,0], [4,3,0], [4,3,0], [4,3,0],
    [5,4,0], [6,3,5],
    [7,6,0], [7,6,0], [7,4,0], [7,3,0], [7,6,0], [7,6,0],
    [7,5,0], [7,6,0]
]);

ACTypeGraph := function(code,signature)
    local types,slot,k,row,i,j,op;
    types:=[];
    if IsEmpty(code) then Error("empty action program"); fi;
    for i in [1..Length(code)] do
        row:=code[i]; op:=row[1];
        if not op in [1..Length(signature)] or Length(row)<>3 then Error("unknown constructor"); fi;
        for j in [2,3] do
            k:=row[j]; slot:=signature[op][j];
            if (slot=0 and k<>0) or (slot<>0 and (k<1 or k>=i or types[k]<>slot)) then
                Error("cyclic or incompatible operand");
            fi;
        od;
        Add(types,signature[op][1]);
    od;
    return types;
end;

ACSlice := function(code,root)
    local used,k,i,r,renumber,sub;
    used:=BlistList([1..Length(code)],[root]);
    for k in Reversed([1..root]) do
        if not used[k] then continue; fi;
        for i in code[k]{[2,3]} do if i>0 then used[i]:=true; fi; od;
    od;
    renumber:=[0]; sub:=[];
    for k in [1..root] do
        if used[k] then
            r:=code[k];
            Add(sub,[r[1],renumber[1+r[2]],renumber[1+r[3]]]);
            Add(renumber,Length(sub));
        else Add(renumber,0); fi;
    od;
    return sub;
end;

# Extend a graph by reverse lookup of producers of the required input
# types. There is a single shared node per instruction and operand pair.
# No list of complete projections, shapes or absolute coordinates.
ACGenerateGraphs := function(graph,allowed)
    local t,op,s,step,a,b,ins;
    t:=graph.byType;
    for op in allowed do
        s:=ACReadTypes[op];
        for a in t[s[2]+1] do
            for b in t[s[3]+1] do
                ins:=[op,a,b];
                if not ins in graph.code then
                    Add(graph.code,ins);
                    step:=Length(graph.code);
                    Add(t[s[1]+1],step);
                fi;
            od;
        od;
    od;
end;

ACReadValue := function(op,a,b,sites,click)
    local bound,d;
    if op=1 then return sites;
    elif op=2 then return click;
    elif op=3 then return List(b,p->a-p);
    elif op=4 then return List(a,v->AbsInt(v[1])+AbsInt(v[2]));
    elif op=5 then return List(a,v->Maximum(AbsInt(v[1]),AbsInt(v[2])));
    elif op=6 then return List(a,v->AbsInt(v[1]));
    elif op=7 then return List(a,v->AbsInt(v[2]));
    elif op=8 then return Positions(a,Minimum(a));
    elif op=9 then return SortedList(List(b,i->[a[i][1],a[i][2],i]));
    elif op=10 then return SortedList(List(a,v->v[1]));
    elif op=11 then return SortedList(List(a,v->v[2]));
    elif op=12 then return [Minimum(a)];
    elif op=13 then
        # Distance to the product of the two observed intervals.
        d:=0;
        for bound in [List(a,First),List(a,Last)] do
            d:=d+Maximum(0,Minimum(bound),-Maximum(bound));
        od;
        return [d];
    elif op=14 then return Concatenation(List(a,v->v{[1,2]}));
    elif op=15 then return Concatenation(SortedList(List(a,v->[AbsInt(v[1]),AbsInt(v[2])])));
    elif op=16 then return a;
    elif op=17 then return Flat(a);
    fi;
    Error("constructor has no evaluation");
end;

ACCheckRoles := function(shapes,examples)
    local g,q;
    if IsEmpty(shapes) or IsEmpty(examples) then Error("missing task"); fi;
    for g in shapes do
        if IsEmpty(g) or Set(g)<>g or not ForAll(g,v->Length(v)=2 and ForAll(v,IsInt)) then
            Error("invalid ordered member coordinates");
        fi;
    od;
    for q in examples do
        if Length(q)<>3 or not q[1] in [1..Length(shapes)] or not ForAll(q,IsInt) then
            Error("unbound action argument");
        fi;
    od;
end;

ACInterpret := function(code,shapes,examples)
    local types,answer,q,values,ins;
    types:=ACTypeGraph(code,ACReadTypes);
    if Last(types)<>7 or ACSlice(code,Length(code))<>code then Error("unused or incomplete program"); fi;
    ACCheckRoles(shapes,examples);
    answer:=[];
    for q in examples do
        values:=[[]];
        for ins in code do
            Add(values,ACReadValue(ins[1],values[ins[2]+1],values[ins[3]+1],shapes[q[1]],q{[2,3]}));
        od;
        Add(answer,Last(values));
    od;
    return answer;
end;

ACProgramWire := function(code,shapes,examples)
    local words;
    words:=ACInterpret(code,shapes,examples);
    return Concatenation(List(words,w->Concatenation([Length(w)],w)));
end;

ACPartitionKey := function(words)
    local classes,id,next,remap,i;
    classes:=ACCanonical(words); remap:=[]; next:=1;
    for i in [1..Length(classes)] do
        id:=classes[i];
        if not IsBound(remap[id]) then remap[id]:=next; next:=next+1; fi;
        classes[i]:=remap[id];
    od;
    return classes;
end;

# Computing node values and coalescing answers are deliberately separate.
# Different words can agree on all training fibres, then separate later.
ACGrowReaders := function(graph,shapes,examples,answers,allowed)
    local firstNew,i,ins,word,q,j,k,key,proof,slot;
    firstNew:=Length(graph.code)+1;
    ACGenerateGraphs(graph,allowed);
    for i in [firstNew..Length(graph.code)] do
        ins:=graph.code[i];
        word:=[];
        for j in [1..Length(examples)] do
            q:=examples[j];
            Add(word,ACReadValue(ins[1],graph.values[1+ins[2]][j],graph.values[1+ins[3]][j],
                                 shapes[q[1]],q{[2,3]}));
        od;
        Add(graph.values,word);
        if ACReadTypes[ins[1]][1]<>7 then continue; fi;
        key:=ACPartitionKey(word);
        slot:=Position(graph.keys,key);
        if slot=fail then
            proof:=ACFactor(key,answers);
            if proof{[2,3]}=[0,0] then
                if ACCollision(key,answers)<>[] then Error("incomplete factor witness"); fi;
            elif key[proof[2]]<>key[proof[3]] or answers[proof[2]]=answers[proof[3]] then
                Error("invalid program obstruction");
            fi;
            Add(graph.keys,key); Add(graph.proofs,proof); slot:=Length(graph.keys);
        fi;
        k:=Length(ACSlice(graph.code,i));
        Add(graph.roots,[i,slot,k]);
        if graph.proofs[slot][2]=0 then Add(graph.sufficient,i); fi;
    od;
end;

ACSynthesize := function(shapes,examples,answers)
    local graph,baseline,output,proof,n;
    ACCheckRoles(shapes,examples);
    n:=Length(examples);
    if n<>Length(answers) or Set(answers)<>[1..Maximum(answers)] then Error("invalid target table"); fi;
    graph:=rec(code:=[],byType:=Concatenation([[0]],List([1..7],i->[])),keys:=[],proofs:=[],
               values:=[List(examples,q->[])],roots:=[],sufficient:=[]);
    ACGrowReaders(graph,shapes,examples,answers,[1,2,3,4,12,13]);
    baseline:=Length(graph.roots);
    if IsEmpty(graph.sufficient) then
        ACGrowReaders(graph,shapes,examples,answers,[5..Length(ACReadTypes)]);
    fi;
    ACTypeGraph(graph.code,ACReadTypes);
    output:=[Length(graph.code),Length(graph.roots),Length(graph.proofs),baseline,
             Length(graph.sufficient),n*Length(graph.code)];
    Append(output,Flat(graph.code)); Append(output,Flat(graph.roots));
    for proof in graph.proofs do Add(output,Length(proof)); Append(output,proof); od;
    return output;
end;

# Abstract only corresponding, type-equal instructions in an already
# checked expression. A varying column becomes a parameter. Correlated
# parameters keep their original substitutions, not their product.
ACDerivedCode := function(family,slot)
    local k,i,inst,code;
    code:=[];
    for inst in family.body do
        i:=inst[1];
        if i<0 then
            k:=family.bindings[slot][-i];
            if ACReadTypes[k]<>family.types[-i] then Error("rebound parameter changed type"); fi;
        else k:=i; fi;
        Add(code,[k,inst[2],inst[3]]);
    od;
    return code;
end;

ACDerive := function(state,programs,roots)
    local skeletons,code,ids,group,first,i,j,types,family,definitions,parameters,
          ops,pos,row,wire,catalog,indices;
    skeletons:=[];
    for code in programs do
        types:=ACTypeGraph(code,ACReadTypes);
        if Last(types)<>7 or ACSlice(code,Length(code))<>code then Error("unverified reader shape"); fi;
        Add(skeletons,List(code,r->[ACReadTypes[r[1]],r[2],r[3]]));
    od;
    if Length(programs)<>Length(roots) or not ForAll(roots,s->not IsEmpty(s) and Set(s)=s and Minimum(s)>0)
    then Error("missing reader support"); fi;
    ids:=ACClassRows(ACPartitionKey(skeletons));
    wire:=[state.generation+1,Length(ids)];
    catalog:=[]; indices:=[];
    for group in ids do
        first:=programs[group[1]];
        family:=rec(members:=group,body:=[],types:=[],bindings:=[]);
        parameters:=[];
        for i in [1..Length(first)] do
            row:=ShallowCopy(first[i]);
            ops:=List(group,j->programs[j][i][1]);
            if Length(Set(ops))>1 then
                pos:=Position(parameters,ops);
                if pos=fail then
                    Add(parameters,ops); pos:=Length(parameters);
                    Add(family.types,ACReadTypes[row[1]]);
                fi;
                row[1]:=-pos;
            fi;
            Add(family.body,row);
        od;
        definitions:=[];
        for i in [1..Length(group)] do
            j:=group[i];
            Add(family.bindings,List(parameters,v->v[i]));
            code:=ACDerivedCode(family,i);
            if code<>programs[j] then Error("failed concrete reconstruction"); fi;
            indices[j]:=[Length(catalog)+1,i];
            AddSet(definitions,code);
        od;
        Append(wire,[Length(group),Length(first),Length(parameters),Length(definitions)]);
        Append(wire,group); Append(wire,Flat(family.body)); Append(wire,Flat(family.bindings));
        Add(catalog,family);
    od;
    state.generation:=state.generation+1;
    state.readers:=rec(catalog:=catalog,indices:=indices,roots:=roots,withdrawn:=[]);
    return wire;
end;

ACRemoveRoots := function(state,generation,removed)
    local bank,before,after,lost;
    if generation<>state.generation or state.readers=fail then Error("stale program generation"); fi;
    if removed<>Set(removed) or IsEmpty(removed) or Minimum(removed)<1 then Error("invalid evidence cut"); fi;
    bank:=state.readers;
    before:=bank.withdrawn;
    after:=Union(before,removed);
    lost:=Filtered([1..Length(bank.roots)],i->IsEmpty(Intersection(before,bank.roots[i])) and
        not IsEmpty(Intersection(after,bank.roots[i])));
    bank.withdrawn:=after;
    return Concatenation([generation,Length(lost)],lost);
end;

ACDemandGraph := function(state,generation,wanted)
    local bank,code,leaves,k,slot,reader,r,row,to,pos,full;
    if state.generation<>generation or state.readers=fail then Error("crossed reader generation"); fi;
    if Length(Set(wanted))<>Length(wanted) or IsEmpty(wanted) then Error("repeated or missing purpose"); fi;
    bank:=state.readers;
    code:=[]; leaves:=[]; full:=0;
    for k in wanted do
        if not k in [1..Length(bank.indices)] or not IsEmpty(Intersection(bank.roots[k],bank.withdrawn))
        then Error("withdrawn or unknown reader"); fi;
        slot:=bank.indices[k];
        reader:=ACDerivedCode(bank.catalog[slot[1]],slot[2]);
        full:=full+Length(reader);
        to:=[0];
        for r in reader do
            row:=[r[1],to[r[2]+1],to[r[3]+1]];
            pos:=Position(code,row);
            if pos=fail then Add(code,row); pos:=Length(code); fi;
            Add(to,pos);
        od;
        Add(leaves,Last(to));
    od;
    return rec(code:=code,leaves:=leaves,full:=full);
end;

# Bind the same derived operation at multiple real sites. Keep the
# concrete question map even when several observations ask the same
# mathematical question, and keep all original suppliers for settlement.
ACUseReaders := function(state,generation,wanted,shapes,examples)
    local plan,reps,answers,k,q,values,ins,row,id,answer,j;
    ACCheckRoles(shapes,examples);
    plan:=ACDemandGraph(state,generation,wanted);
    reps:=ACPartitionKey(examples); answers:=[];
    for k in [1..Length(examples)] do
        id:=reps[k];
        if IsBound(answers[id]) then continue; fi;
        q:=examples[k]; values:=[[]];
        for ins in plan.code do
            Add(values,ACReadValue(ins[1],values[ins[2]+1],values[ins[3]+1],shapes[q[1]],q{[2,3]}));
        od;
        answers[id]:=List(plan.leaves,j->values[j+1]);
    od;
    answer:=[generation,Length(wanted),Length(answers),plan.full,Length(plan.code)];
    Append(answer,reps); Append(answer,wanted);
    for row in answers do
        for j in row do Add(answer,Length(j)); Append(answer,j); od;
    od;
    return answer;
end;
