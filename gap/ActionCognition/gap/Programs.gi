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
