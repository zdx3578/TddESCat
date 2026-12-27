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

ACReaderGraph := function(shapes,examples,answers)
    local graph,baseline,n;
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
    graph.baseline:=baseline;
    return graph;
end;

# A decision is local to this evidence cut. Keep every successful recipe
# even if several share a factor. The first word is a stable class address.
# ACInterpretSections checks every explanation before reusing an answer.
ACReaderSelection := function(shapes,examples,answers)
    local graph,policies,r,code,row,words;
    graph:=ACReaderGraph(shapes,examples,answers);
    policies:=[];
    for r in graph.roots do
        if graph.proofs[r[2]][2]=0 then
            code:=ACSlice(graph.code,r[1]);
            Add(policies,[graph.proofs[r[2]][1],r[3],code,r[1]]);
        fi;
    od;
    Sort(policies);
    row:=[Length(graph.roots),Length(graph.proofs),Length(policies)];
    if IsEmpty(policies) then return rec(wire:=row,words:=fail); fi;
    for r in policies do
        Append(row,r{[1,2]});
        Append(row,Flat(r[3]));
    od;
    words:=graph.values[1+policies[1][4]];
    for r in words do Add(row,Length(r)); Append(row,r); od;
    return rec(wire:=row,words:=words);
end;

ACReaderPolicy := function(shapes,examples,answers)
    return ACReaderSelection(shapes,examples,answers).wire;
end;

ACSynthesize := function(shapes,examples,answers)
    local graph,output,proof,n;
    graph:=ACReaderGraph(shapes,examples,answers);
    n:=Length(examples);
    output:=[Length(graph.code),Length(graph.roots),Length(graph.proofs),graph.baseline,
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

ACProgramGraph := function(programs)
    local code,leaves,reader,r,row,to,pos,full;
    code:=[]; leaves:=[]; full:=0;
    for reader in programs do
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

ACDemandGraph := function(state,generation,wanted)
    local bank,programs,k,slot;
    if state.generation<>generation or state.readers=fail then Error("crossed reader generation"); fi;
    if Length(Set(wanted))<>Length(wanted) or IsEmpty(wanted) then Error("repeated or missing purpose"); fi;
    bank:=state.readers; programs:=[];
    for k in wanted do
        if not k in [1..Length(bank.indices)] or not IsEmpty(Intersection(bank.roots[k],bank.withdrawn))
        then Error("withdrawn or unknown reader"); fi;
        slot:=bank.indices[k];
        Add(programs,ACDerivedCode(bank.catalog[slot[1]],slot[2]));
    od;
    return ACProgramGraph(programs);
end;

# Bind the same derived operation at multiple real sites. Keep the
# concrete question map even when several observations ask the same
# mathematical question, and keep all original suppliers for settlement.
ACSharedWords := function(plan,shapes,examples)
    local reps,answers,k,q,values,ins,id;
    ACCheckRoles(shapes,examples);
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
    return rec(ids:=reps,values:=answers);
end;

# Execute every sufficient definition over a shared graph. Intern equal
# supports before transfer without equating the identities of programs.
ACInterpretSections := function(programs,shapes,training,queries)
    local labels,points,plan,work,index,rows,table,word,refs,sources,lookup,
          i,j,q,k,hits,r,section,wire,code,classes,values,entry;
    labels:=List(training,Last); points:=List(training,r->r{[1..3]});
    if IsEmpty(training) or Minimum(labels)<1 or IsEmpty(programs)
       or Length(Set(programs))<>Length(programs) then Error("unbound reader family"); fi;
    for code in programs do
        if Last(ACTypeGraph(code,ACReadTypes))<>7 or ACSlice(code,Length(code))<>code
        then Error("invalid reader family"); fi;
    od;
    plan:=ACProgramGraph(programs);
    work:=ACSharedWords(plan,shapes,Concatenation(points,queries));
    index:=[]; classes:=[];
    for j in [1..Length(programs)] do
        table:=NewDictionary([],true); k:=0;
        for i in [1..Length(training)] do
            word:=work.values[work.ids[i]][j]; entry:=LookupDictionary(table,word);
            if entry=fail then
                AddDictionary(table,word,[labels[i],[i]]); k:=k+1;
            elif entry[1]<>labels[i] then
                Error("counterexample to a declared sufficient reader");
            else
                Add(entry[2],i);
            fi;
        od;
        Add(index,table); Add(classes,k);
    od;
    wire:=[1,Length(programs),Length(work.values),plan.full,Length(plan.code)];
    Append(wire,classes);
    sources:=[]; rows:=[];
    for q in [1..Length(queries)] do
        values:=work.values[work.ids[Length(training)+q]];
        hits:=[]; refs:=[];
        for j in [1..Length(programs)] do
            entry:=LookupDictionary(index[j],values[j]);
            if entry=fail then Add(refs,0); continue; fi;
            k:=Position(sources,entry[2]);
            if k=fail then Add(sources,entry[2]); k:=Length(sources); fi;
            Add(hits,[j,[entry[1]],entry[2]]); Add(refs,k);
        od;
        section:=ACLocalSections(Length(programs),hits);
        # The address is useful only for a fully determined answer.
        if section.code>0 then word:=values[1]; else word:=[]; fi;
        Append(rows,[section.code,Length(word)]); Append(rows,word); Append(rows,refs);
    od;
    Add(wire,Length(sources));
    for r in sources do Add(wire,Length(r)); Append(wire,r); od;
    Append(wire,rows);
    return wire;
end;

ACUseReaders := function(state,generation,wanted,shapes,examples)
    local plan,readings,answers,answer,row,j;
    plan:=ACDemandGraph(state,generation,wanted);
    readings:=ACSharedWords(plan,shapes,examples); answers:=readings.values;
    answer:=[generation,Length(wanted),Length(answers),plan.full,Length(plan.code)];
    Append(answer,readings.ids); Append(answer,wanted);
    for row in answers do
        for j in row do Add(answer,Length(j)); Append(answer,j); od;
    od;
    return answer;
end;

# Columns are grouped before candidate combinations. Preserve each
# concrete vocabulary so a later binding may separate equivalent readers.
ACScopeRegister := function(bank,definition,values)
    local col,index,labels,i,key;
    col:=ACPartitionKey(values); index:=Position(bank.columns,col);
    if index=fail then
        Add(bank.columns,col); Add(bank.aliases,[]); index:=Length(bank.columns);
    fi;
    labels:=[];
    for i in [1..Length(col)] do labels[col[i]]:=values[i]; od;
    Add(bank.aliases[index],rec(definition:=definition,labels:=labels));
    bank.full:=ACSplitColumn(ACClassRows(bank.full),col);
    Add(bank.definitions,Concatenation([index],definition));
end;

ACScopeTrain := function(state,generation,wanted,shape,frames,origins,questions,answers)
    local plan,data,words,n,bank,j,i,witness,seen,frontier,level,maximum,offset,
          old,upper,fit,key,tuples,labels,proofs,p,slot,wire,k,relations,r,table;
    data:=ACScopeInput(shape,frames,origins,questions); n:=Length(answers);
    if Set(answers)<>[1..Maximum(answers)] or n<>Length(questions) then Error("invalid scope targets"); fi;
    plan:=ACDemandGraph(state,generation,wanted);
    words:=ACSharedWords(plan,[data.sites],data.queries);
    bank:=rec(columns:=[],aliases:=[],full:=List(answers,i->1),definitions:=[],generation:=generation,
              wanted:=wanted,shape:=shape,actions:=[]);
    for j in [1..Length(wanted)] do
        ACScopeRegister(bank,[0,j,0],List(words.ids,i->words.values[i][j]));
    od;
    old:=ACCollision(bank.full,answers); witness:=old;
    upper:=ACSplitColumn(ACClassRows(bank.full),ACPartitionKey(data.ids));
    level:=0; frontier:=data.sites; seen:=frontier;
    maximum:=Maximum(List(frames,f->f[1]+f[2]));
    if IsEmpty(ACCollision(upper,answers)) then
        while not IsEmpty(witness) and level<maximum do
            level:=level+1;
            frontier:=ACScopeBoundary(frontier,seen); seen:=Union(seen,frontier);
            for offset in frontier do
                ACScopeRegister(bank,Concatenation([1],offset),ACScopeColumn(data,offset));
            od;
            witness:=ACCollision(bank.full,answers);
        od;
    fi;
    fit:=ACMinima(bank.columns,answers,[[]]);
    proofs:=[]; relations:=[];
    for key in fit.seeds do
        tuples:=List([1..n],i->List(key,k->bank.columns[k][i]));
        labels:=ACPartitionKey(tuples);
        slot:=Position(relations,labels);
        if slot=fail then
            p:=ACFactor(labels,answers);
            if p{[2,3]}<>[0,0] then Error("unstable scope action"); fi;
            Add(relations,labels); Add(proofs,p); slot:=Length(proofs);
        fi;
        table:=[];
        for i in [1..n] do
            j:=labels[i];
            if not IsBound(table[j]) then table[j]:=[tuples[i],answers[i],[]]; fi;
            Add(table[j][3],i);
        od;
        Add(bank.actions,rec(key:=key,table:=table,slot:=slot));
    od;
    if IsEmpty(old) then old:=[0,0]; fi;
    if IsEmpty(witness) then witness:=[0,0]; fi;
    if not IsBound(state.revision) then state.revision:=0; fi;
    state.revision:=state.revision+1; state.scope:=bank;
    wire:=[state.revision,level,Length(bank.definitions),Length(bank.columns),Length(proofs),
           Length(words.values),Length(plan.code)*Length(words.values),
           (Length(bank.definitions)-Length(wanted))*Length(origins)];
    Append(wire,old); Append(wire,witness);
    Append(wire,Flat(bank.definitions)); Append(wire,fit.wire);
    for p in proofs do Add(wire,Length(p)); Append(wire,p); od;
    for r in bank.actions do Add(wire,r.slot); od;
    return wire;
end;

# Mixed-radix ranks make unknown ranges reconstructible without visiting
# the unobserved Cartesian product. The axes are the sorted alias labels.
ACScopeLookup := function(action,choices)
    local cells,facts,r,k,pos,j;
    cells:=choices{action.key}; facts:=[];
    for r in action.table do
        pos:=0;
        for k in [1..Length(cells)] do
            j:=PositionSorted(cells[k],r[1][k]);
            if j>Length(cells[k]) or cells[k][j]<>r[1][k] then pos:=fail; break; fi;
            pos:=pos*Length(cells[k])+j-1;
        od;
        if pos<>fail then Add(facts,[pos+1,[r[2]],r[3]]); fi;
    od;
    return ACLocalSections(Product(cells,Length),facts);
end;

ACScopeCertificate := function(wire,section,includeRows)
    local r;
    Add(wire,section.size); Add(wire,Length(section.values)); Append(wire,section.values);
    Add(wire,Length(section.gaps)); Append(wire,Flat(section.gaps));
    Add(wire,Length(section.conflict)); Append(wire,section.conflict);
    if includeRows then
        Add(wire,Length(section.rows));
        for r in section.rows do
            Append(wire,[r[1],r[2][1],Length(r[3])]); Append(wire,r[3]);
        od;
    fi;
end;

ACScopeApply := function(state,generation,revision,frames,origins,questions)
    local bank,plan,data,words,needed,k,d,v,i,choices,features,rows,wire,
          reads,values,alias,common,positions,id,sections,part,joined;
    if not IsBound(state.scope) or revision<>state.revision or generation<>state.scope.generation
    then Error("stale scope"); fi;
    bank:=state.scope;
    if IsEmpty(bank.actions) then Error("unresolved action"); fi;
    plan:=ACDemandGraph(state,generation,bank.wanted);
    data:=ACScopeInput(bank.shape,frames,origins,questions);
    words:=ACSharedWords(plan,[data.sites],data.queries);
    needed:=Set(Concatenation(List(bank.actions,r->r.key)));
    features:=[]; reads:=0;
    for k in needed do
        features[k]:=List(questions,q->[]);
        for alias in bank.aliases[k] do
            d:=alias.definition;
            if d[1]=0 then values:=List(words.ids,j->words.values[j][d[2]]);
            else
                values:=ACScopeColumn(data,d{[2,3]});
                reads:=reads+Length(origins);
            fi;
            for i in [1..Length(questions)] do
                v:=Position(alias.labels,values[i]);
                if v=fail then v:=0; fi;
                AddSet(features[k][i],v);
            od;
        od;
    od;
    choices:=List([1..Length(questions)],i->List(needed,k->features[k][i]));
    common:=ACPartitionKey(choices); rows:=[];
    for i in [1..Length(questions)] do
        id:=common[i];
        if IsBound(rows[id]) then continue; fi;
        positions:=[];
        for k in needed do positions[k]:=features[k][i]; od;
        rows[id]:=List(bank.actions,r->ACScopeLookup(r,positions));
    od;
    wire:=[revision,Length(bank.actions),Length(words.values),Length(plan.code)*Length(words.values),
           reads,Length(rows)];
    Append(wire,common);
    for sections in rows do Append(wire,List(sections,s->s.code)); od;
    Add(wire,1);
    for sections in rows do
        for part in sections do ACScopeCertificate(wire,part,true); od;
        joined:=ACSectionAlternatives(sections);
        Add(wire,joined.code); ACScopeCertificate(wire,joined,false);
    od;
    return wire;
end;

ReadPackage("ActionCognition","gap/MethodGeneration.gi");

# Evaluate a partial Mealy machine only on observed paths. A missing edge is
# unknown, not a contradiction. A failed parent closes every descendant
# without looking up another edge or replacing the first witness.
ACHistoryPaths := function(initial,edges,nodes,leaves)
    local table,r,key,answers,depths,parent,from,step,edge,evaluated,answer,i;
    table:=NewDictionary([1,1],true);
    for r in edges do
        key:=r{[1,2]};
        if Minimum(r)<0 or r[2]=0 or LookupDictionary(table,key)<>fail then
            Error("nondeterministic history graph");
        fi;
        AddDictionary(table,key,r{[3,4]});
    od;
    answers:=[[1,initial,0]]; depths:=[0]; evaluated:=0;
    for r in nodes do
        parent:=r[1]+1;
        if parent<1 or parent>Length(answers) or Minimum(r[2],r[3])<1 then
            Error("unbound history prefix");
        fi;
        from:=answers[parent]; step:=depths[parent]+1; Add(depths,step);
        if from[1]<>1 then
            Add(answers,from);
        else
            edge:=LookupDictionary(table,[from[2],r[2]]);
            evaluated:=evaluated+1;
            if edge=fail then Add(answers,[2,from[2],step]);
            elif edge[1]<>r[3] then Add(answers,[3,from[2],step]);
            else Add(answers,[1,edge[2],0]); fi;
        fi;
    od;
    answer:=[evaluated];
    for i in leaves do
        if i<0 or i>Length(nodes) then Error("invalid history leaf"); fi;
        Append(answer,answers[i+1]);
    od;
    return answer;
end;

# Select independent roots before constructing owners, readers, or solvers.
# Each input contains distinct requirement rows and source-group incidence.
# A strict implication pair takes precedence over an equal-row pair.
ACRevisionPair := function(material)
    local pending,equalPair,i,sources,rows,kind,pair,j;
    pending:=[[],[]]; equalPair:=fail;
    for i in [1..Length(material)] do
        sources:=Set(material[i][1]); rows:=material[i][2];
        if IsEmpty(sources) or Minimum(sources)<1 or IsEmpty(rows) or Length(rows)>64
           or not ForAll(rows,r->IsSet(r) and not IsEmpty(r) and Minimum(r)>0) then
            Error("unbound derivation material");
        fi;
        if Length(rows)=1 then
            if equalPair<>fail then continue; fi;
            kind:=2;
        elif ForAny(rows,a->ForAny(rows,b->Length(a)<Length(b) and IsSubset(b,a))) then
            kind:=1;
        else
            continue;
        fi;
        pair:=First(pending[kind],j->IsEmpty(Intersection(material[j][1],sources)));
        if pair<>fail then
            if kind=1 then return [pair,i]; fi;
            equalPair:=[pair,i];
        fi;
        if not ForAny(pending[kind],j->Set(material[j][1])=sources) then Add(pending[kind],i); fi;
    od;
    if equalPair<>fail then return equalPair; fi;
    for j in pending do
        if not IsEmpty(j) then return [j[1]]; fi;
    od;
    return [];
end;

# Only a reconstructed parent-child-parent run with the same answers may
# reduce the rows consumed by the solver. Times never grant an adoption.
ACRevisionTrial := function(arms)
    if Length(arms)<>3 or not ForAll(arms,a->a[1]>=1 and a[2] in [0,1]) then
        Error("unbound revision measurements");
    fi;
    if ForAny(arms,a->a[2]=0) then return [1]; fi;
    if arms[1][1]=arms[3][1] and arms[2][1]<arms[1][1] then return [2]; fi;
    return [3];
end;

# The diagonal is independent of the set of measurements. Only abstract
# port positions enter this code. No evidence, observed target or authority
# is included in a compiled expression.
ACScalarPair := function(code)
    local d,y;
    d:=QuoInt(RootInt(8*code+1,2)-1,2);
    y:=code-QuoInt(d*(d+1),2);
    return [d-y,y];
end;

ACScalarArity := function(code)
    local tag,payload,children;
    if code=0 then return 1; fi;
    tag:=(code-1) mod 8;
    if tag=0 then return 0; fi;
    payload:=QuoInt(code-1,8);
    if tag<=2 then return ACScalarArity(payload); fi;
    children:=ACScalarPair(payload);
    return ACScalarArity(children[1])+ACScalarArity(children[2]);
end;

ACIntegerExpressions := function(units)
    local result,u,pair,mask,arity,ports,next;
    if ForAny(units,u->u<0) or Length(Set(units))<>Length(units) then
        Error("invalid integer syntax batch");
    fi;
    result:=[];
    for u in units do
        pair:=ACScalarPair(u);
        Append(result,pair);
        mask:=pair[2]; ports:=[];
        if mask>0 then
            arity:=ACScalarArity(pair[1]);
            while mask>0 and Length(ports)<arity do
                next:=ACScalarPair(mask-1);
                Add(ports,next[2]);
                mask:=next[1];
            od;
        fi;
        if mask>0 then
            Add(result,-1);
        else
            while not IsEmpty(ports) and Last(ports)=0 do Remove(ports); od;
            Add(result,Length(ports)); Append(result,ports);
        fi;
    od;
    return result;
end;

# A table contains requests in issue order. A reset (-1) starts a new
# binding. 0 allocates a pure node, 1 executes an unbound request. All
# other tokens name an earlier source and one of four consumption modes.
# Count physical executions separately from consumers of the same input.
ACProducerNodes := function(tokens)
    local counts, busiest, uses, ordinal, code, source, mode, branch;
    counts:=[1,0,0,0,0,0,0,0]; # scopes, requests, first, reuse, check, observe, denied, unknown
    busiest:=[0,0,0,0];
    uses:=[]; ordinal:=0; branch:=0;
    for code in tokens do
        if code=-1 then
            counts[1]:=counts[1]+1;
            uses:=[]; ordinal:=0;
        else
            ordinal:=ordinal+1;
            counts[2]:=counts[2]+1;
            if code=0 then
                uses[ordinal]:=1;
                counts[3]:=counts[3]+1;
            elif code=1 then
                counts[8]:=counts[8]+1;
            else
                source:=QuoInt(code,4); mode:=code mod 4;
                if source<1 or source>=ordinal or not IsBound(uses[source]) then
                    return [0,0,0,0,0,0,0,0,0,0,0,0,0];
                fi;
                counts[4+mode]:=counts[4+mode]+1;
                uses[source]:=uses[source]+1;
                if uses[source]=2 then branch:=branch+1; fi;
                if uses[source]>busiest[4] then
                    busiest:=[counts[1],source,ordinal,uses[source]];
                fi;
            fi;
        fi;
    od;
    return Concatenation(counts,busiest,[branch]);
end;

# Interned nodes [sort, tag, symbol, children...] are postordered. Output
# is a preorder recipe over existing source nodes and fresh parameters.
# Identical free slots are parameters too. Their runtime bindings can move.
ACAntiUnify := function(nodes,roots)
    local args, slots, result, count, walk, i, p, left, right;
    if Length(roots)<>2 or not ForAll(roots,i->i in [1..Length(nodes)]) then Error("invalid roots"); fi;
    for i in [1..Length(nodes)] do
        p:=nodes[i];
        if Length(p)<3 or p[1]<1 or p[3]<1 or not p[2] in [1..3] or
           (p[2]<>3 and Length(p)<>3) or
           ForAny([4..Length(p)],j->p[j]<1 or p[j]>=i) then Error("ill-founded term"); fi;
    od;
    args:=[]; slots:=NewDictionary([1,1],true); result:=[]; count:=0;
    walk:=function(a,b)
        local x,y,j,k;
        x:=nodes[a]; y:=nodes[b];
        if x[1]<>y[1] then return false; fi;
        if x[2]=3 and y[2]=3 and x[3]=y[3] then
            if Length(x)<>Length(y) then return false; fi;
            Add(result,a);
            for j in [4..Length(x)] do
                if not walk(x[j],y[j]) then return false; fi;
            od;
        elif x[2]=1 and x=y then
            Add(result,a);
        else
            k:=LookupDictionary(slots,[a,b]);
            if k=fail then
                count:=count+1; k:=count;
                AddDictionary(slots,[a,b],k);
                Append(args,[a,b]);
            fi;
            Add(result,-k);
        fi;
        return true;
    end;
    left:=roots[1]; right:=roots[2];
    if not walk(left,right) then return [-1]; fi;
    return Concatenation([count],args,result);
end;

# Each reading has a stable constructor number. Keep the sparse indices
# so that a missing optional constructor cannot change another's meaning.
# 1 command, 2 radius, 3 generated, 4 offsets, 5 preceding, 6 binding.
ACRoleJoint := function(columns,key,n)
    local joint,k;
    joint:=List([1..n],i->1);
    for k in key do joint:=ACSplitColumn(ACClassRows(joint),columns[k]); od;
    return joint;
end;

# Coalesce before search and recover all names only at sufficient minima.
# Each alias has its own future binding even when its observed image agrees.
ACRoleBasis := function(columns,names,answers)
    local distinct,aliases,j,i,search,minimal,keys,alternatives,rank,k,groups,wire,witness;
    distinct:=[]; aliases:=[];
    for j in names do
        if Maximum(columns[j])=1 then continue; fi;
        i:=Position(distinct,columns[j]);
        if i=fail then
            Add(distinct,columns[j]); Add(aliases,[j]);
        else Add(aliases[i],j); fi;
    od;
    search:=ACMinima(distinct,answers,[[]]);
    keys:=[];
    for minimal in search.seeds do
        groups:=Maximum(ACRoleJoint(distinct,minimal,Length(answers)));
        if IsEmpty(minimal) then alternatives:=[[]];
        else alternatives:=Cartesian(aliases{minimal}); fi;
        for k in alternatives do
            k:=Set(k);
            rank:=[Position([false,true],6 in k),Length(k),Position([false,true],5 in k),groups,k];
            Add(keys,rank);
        od;
    od;
    if IsEmpty(keys) then Error("no consistent role on observed image"); fi;
    Sort(keys);
    wire:=[Length(keys)];
    for rank in keys do
        k:=rank[5]; Add(wire,Length(k)); Append(wire,k);
    od;
    k:=keys[1][5];
    for i in k do
        witness:=ACCollision(ACRoleJoint(columns,Difference(k,[i]),Length(answers)),answers);
        if IsEmpty(witness) then Error("missing role deletion witness"); fi;
        Append(wire,witness);
    od;
    return rec(wire:=wire,keys:=List(keys,t->t[5]));
end;

# A deletion can change the answer on the known image, or only prevent
# crossing into a contradictory fibre. Keep both witnesses when present.
# Each guard points to a known row and two real, opposing rows in one
# full-input class. A missing answer is never used as an observed colour.
ACRoleScopeCuts := function(columns,keys,labels,full,failed)
    local n,mask,known,i,groups,key,j,col,seen,proof,answer,guard,x,y,z,result;
    if IsEmpty(failed) then return []; fi;
    n:=Length(labels); mask:=BlistList([1..n],failed);
    known:=Filtered([1..n],i->not mask[i]);
    groups:=ACClassRows(full);
    seen:=NewDictionary([],true); result:=[];
    for key in keys do
        for j in key do
            col:=ACRoleJoint(columns,Difference(key,[j]),n);
            proof:=LookupDictionary(seen,col);
            if proof=fail then
                answer:=ACCollision(col{known},labels{known});
                guard:=ACCollision(col,mask);
                if IsEmpty(answer) and IsEmpty(guard) then Error("redundant role dimension"); fi;
                if IsEmpty(answer) then proof:=[0,0]; else proof:=known{answer}; fi;
                if IsEmpty(guard) then Append(proof,[0,0,0]);
                else
                    if mask[guard[1]] then x:=guard[2]; y:=guard[1];
                    else x:=guard[1]; y:=guard[2]; fi;
                    z:=First(groups[full[y]],i->labels[i]<>labels[y]);
                    if z=fail then Error("unwitnessed role conflict"); fi;
                    Append(proof,[x,y,z]);
                fi;
                AddDictionary(seen,col,proof);
            fi;
            Append(result,proof);
        od;
    od;
    return result;
end;

# Relative questions are unique. The evidence rows retain their own
# predecessor, binding and response. No event number or future site enters
# the search. Widen the vocabulary only at an actual collision.
ACFitRole := function(sites,questions,rows,invent)
    local n,m,refs,labels,click,words,columns,names,distances,word,full,
          obstruction,readout,points,policy,groups,failed,i,group,purpose,wire,basis;
    n:=Length(rows); m:=Length(questions);
    refs:=List(rows,First); labels:=List(rows,Last);
    if n<1 or not invent in [0,1] or Set(refs)<>[1..m] or Length(Set(questions))<>m
       or not ForAll(rows,r->Length(r)=4 and r[2] in [0..7] and r[3] in [1..n])
       or Set(labels)<>[1..Maximum(labels)] then Error("unbound role example"); fi;
    words:=ACRoleWords([sites],questions);
    columns:=[ACPartitionKey(List(questions,q->q[2]){refs})]; names:=[1];
    click:=ForAny(questions,q->q[2]=6);
    if click then
        distances:=[];
        for word in words do
            if IsEmpty(word) then Add(distances,-1);
            else Add(distances,Sum(word[1],AbsInt)); fi;
        od;
        Add(names,2); columns[2]:=ACPartitionKey(distances{refs});
    fi;
    full:=ACRoleJoint(columns,names,n);
    obstruction:=ACCollision(full,labels);
    readout:=[];
    if click and not IsEmpty(obstruction) then
        if invent=1 and ForAll(questions,q->q[2]=6) and IsEmpty(ACCollision(refs,labels)) then
            points:=List(questions,q->[1,q[3],q[4]]);
            policy:=ACReaderSelection([sites],points{refs},labels);
            readout:=policy.wire;
            if policy.words<>fail then
                Add(names,3); columns[3]:=ACPartitionKey(policy.words);
                full:=ACSplitColumn(ACClassRows(full),columns[3]);
            fi;
        fi;
        Add(names,4); columns[4]:=ACPartitionKey(words{refs});
        full:=ACSplitColumn(ACClassRows(full),columns[4]);
    fi;
    if not IsEmpty(ACCollision(full,labels)) then
        for i in [5,6] do
            Add(names,i); columns[i]:=ACPartitionKey(List(rows,r->r[i-3]));
            full:=ACSplitColumn(ACClassRows(full),columns[i]);
        od;
    fi;
    failed:=[]; groups:=ACClassRows(full);
    for group in groups do
        if ForAny(group,j->labels[j]<>labels[group[1]]) then Append(failed,group); fi;
    od;
    if Length(failed)=n then
        # A completely blocked image has no executable program. Keep the
        # first opposing pair in every full input class for the bound query.
        return rec(wire:=[0],pairs:=List(groups,g->[g[1],First(g,j->labels[j]<>labels[g[1]])]));
    fi;
    purpose:=ShallowCopy(labels);
    for i in failed do purpose[i]:=0; od;
    if not IsEmpty(failed) then Sort(failed); purpose:=ACPartitionKey(purpose); fi;
    if IsEmpty(obstruction) then obstruction:=[0,0]; fi;
    wire:=Concatenation([1],obstruction,[Length(failed)],failed,[Length(readout)],readout,
                        ACRoleWordsWire(words));
    basis:=ACRoleBasis(columns,names,purpose);
    Append(wire,basis.wire);
    Append(wire,ACRoleScopeCuts(columns,basis.keys,labels,full,failed));
    return rec(wire:=wire,keys:=basis.keys,columns:=columns,words:=words,failed:=failed);
end;

# A joint answer is checked on every sufficient reading. The first name
# addresses the frozen class only. Previous action and binding are inputs,
# never extrapolated from the first explanation that happens to apply.
ACRoleSections := function(fit,rows)
    local sections,key,table,classes,values,i,k,v,n,axes;
    n:=Length(rows); sections:=[];
    for key in fit.keys do
        table:=NewDictionary([],true);
        classes:=[]; values:=[]; axes:=Filtered(key,j->j<=4);
        for i in [1..n] do
            k:=List(axes,j->fit.columns[j][i]);
            if 5 in key then Add(k,rows[i][2]); fi;
            if 6 in key then Add(k,rows[i][3]); fi;
            v:=LookupDictionary(table,k);
            if v=fail then
                v:=Length(values)+1;
                AddDictionary(table,k,v);
                if i in fit.failed then Add(values,-1);
                else Add(values,rows[i][4]); fi;
            fi;
            Add(classes,v);
        od;
        Add(sections,rec(axes:=axes,previous:=5 in key,binding:=6 in key,
            table:=table,values:=values,classes:=classes));
    od;
    return sections;
end;

ACRoleAnswer := function(fit,sections,i,previous,binding,hold)
    local group,unknown,conflict,values,key,s,v,code;
    group:=0; unknown:=false; conflict:=false; values:=[];
    for s in sections do
        key:=List(s.axes,j->fit.columns[j][i]);
        if s.previous then Add(key,previous); fi;
        if s.binding then Add(key,binding); fi;
        v:=LookupDictionary(s.table,key);
        if v=fail then unknown:=true;
        else
            if IsIdenticalObj(s,sections[1]) then group:=v; fi;
            if s.values[v]<0 then conflict:=true;
            else AddSet(values,s.values[v]); fi;
        fi;
    od;
    # 0 unanimous, 1 missing, 2 conflict, 3 both. Different images with
    # a common change/hold decision still provide no exact write licence.
    conflict:=conflict or Length(values)>1;
    code:=ACDecisionBit(unknown)+2*ACDecisionBit(conflict);
    if code=0 then return [0,group,values[1],0]; fi;
    return [code,group,0,ACDecisionBit(Length(values)>1 and not hold in values)];
end;

# Invert distinct measured effects once per geometry. An observed word
# is sufficient for every non-context coordinate. A generated reading
# may distinguish two otherwise identical offsets, so keep its point.
ACRoleInverse := function(sites,questions,rows,fit,legal,hold,exposure)
    local generated,ordinary,points,classes,words,i,q,ref,word,result,inverse,at,n,j;
    generated:=ForAny(fit.keys,k->3 in k);
    ordinary:=[]; points:=[]; classes:=[]; words:=[];
    for i in [1..Length(rows)] do
        ref:=rows[i][1]; q:=questions[ref];
        # A receipt at the destination may correct the answer or veto it.
        # Only an anchored effect can originate a transported command.
        if rows[i][3]=exposure or legal[q[2]]=0 or rows[i][4]=hold or i in fit.failed then continue; fi;
        if q[2]<>6 then
            if not IsBound(ordinary[q[2]]) then ordinary[q[2]]:=[i,-1,-1]; fi;
        elif generated then
            if not IsBound(points[ref]) then points[ref]:=[i,q[3],q[4]]; fi;
        else
            word:=fit.words[ref];
            if not word in words then Add(words,word); Add(classes,i); fi;
        fi;
    od;
    result:=Compacted(ordinary);
    if generated then Append(result,Compacted(points));
    elif not IsEmpty(words) then
        inverse:=ACInverseOffsets(sites,words); at:=1;
        for i in classes do
            n:=inverse[at]; at:=at+2;
            for j in [1..n] do
                Add(result,[i,inverse[at],inverse[at+1]]);
                at:=at+2;
            od;
        od;
        if at<>Length(inverse)+1 then Error("lost inverse extent"); fi;
    fi;
    return result;
end;

# Only raw rows, legal commands and visible bindings enter this routine.
# Return one evidence pool per class and action, not a copied proof for
# every point in an inverse fibre. All indices refer to pre-action rows.
ACBoundRole := function(sites,questions,rows,scope,locations,hold,review)
    local legal,previous,i,j,r,q,contrast,fit,sections,classes,inverse,
          answer,totals,wire,origin,opponents,positive,bucket,
          key,point,a,x,y,group,verdict,pools,located,n,neg,known,project,exposure;
    legal:=scope{[4..9]}; previous:=scope[3]; n:=Length(rows);
    if Minimum(scope{[1,2]})<1 or Maximum(scope{[1,2]})>64 or not previous in [0..7]
       or not ForAll(legal,k->k in [0,1]) or hold<0 or hold>n
       or not ForAll(questions,t->t[2] in [1..6]) or not ForAll(rows,t->t[1] in [1..Length(questions)])
       or not ForAll(locations,t->t[1] in [0..scope[1]-1] and t[2] in [0..scope[2]-1] and AbsInt(t[3]) in [0..n])
       or Length(Set(List(locations,t->t{[1,2]})))<>Length(locations) then Error("invalid role scope"); fi;
    # Negative site ids tag a non-structural location with real responses.
    # The label is positive inside the relation. It can refine a transfer,
    # but it cannot create its own source contrast or inverse image.
    exposure:=0;
    if ForAny(locations,t->t[3]<0) then
        exposure:=-locations[1][3];
        if Length(locations)<>1 or not ForAny(rows,r->r[3]=exposure) then
            Error("unbound transfer site");
        fi;
    fi;
    contrast:=[false,false];
    for r in rows do
        if r[3]<>exposure and legal[questions[r[1]][2]]=1 then
            contrast[1+ACDecisionBit(r[4]<>hold)]:=true;
        fi;
    od;
    if contrast<>[true,true] then
        if exposure>0 then return [-2]; fi;
        return [-1];
    fi;
    fit:=ACFitRole(sites,questions,rows,1);
    if fit.wire=[0] then
        if review=2 then return Concatenation([-3],Concatenation(fit.pairs)); fi;
        return [0];
    fi;
    if IsEmpty(Intersection(fit.keys[1],[1..4])) then return [0]; fi;
    sections:=ACRoleSections(fit,rows);
    classes:=sections[1].classes;
    inverse:=ACRoleInverse(sites,questions,rows,fit,legal,hold,exposure);
    positive:=[]; pools:=[]; opponents:=[];
    for i in [1..n] do
        r:=rows[i]; q:=questions[r[1]]; a:=q[2];
        if i in fit.failed or legal[a]=0 then continue; fi;
        if r[4]=hold then Add(opponents,i);
        else
            key:=6*(classes[i]-1)+a;
            if not IsBound(positive[key]) then
                Add(pools,[]); positive[key]:=Length(pools);
            fi;
            Add(pools[positive[key]],i);
        fi;
    od;
    # preimages, outside, unresolved, no opponent, unknown, conflict,
    # both, different answers with equal control, unmapped action.
    totals:=List([1..9],i->0); wire:=[];
    for origin in locations do
        located:=[]; neg:=[];
        # A translated input is just a join on the current context.
        # Reuse it for all candidates, opponents and repeated word names.
        known:=[];
        project:=function(i)
            local ref;
            ref:=rows[i][1];
            if not IsBound(known[ref]) then
                known[ref]:=ACRoleAnswer(fit,sections,i,previous,AbsInt(origin[3]),hold);
            fi;
            return known[ref];
        end;
        for i in opponents do
            q:=questions[rows[i][1]];
            if q[2]=6 and not (origin[1]+q[3] in [0..scope[1]-1] and
                                origin[2]+q[4] in [0..scope[2]-1]) then continue; fi;
            verdict:=project(i);
            if verdict[1]=0 and verdict[2]=classes[i] and verdict[3]=hold then Add(neg,i); fi;
        od;
        for point in inverse do
            totals[1]:=totals[1]+1;
            i:=point[1]; a:=questions[rows[i][1]][2]; x:=point[2]; y:=point[3];
            if a=6 and not (origin[1]+x in [0..scope[1]-1] and origin[2]+y in [0..scope[2]-1]) then
                totals[2]:=totals[2]+1; continue;
            fi;
            verdict:=project(i); group:=verdict[2];
            key:=6*(group-1)+a;
            if verdict[1]<>0 or verdict[3]=hold or not IsBound(positive[key]) then
                totals[3]:=totals[3]+1;
                if verdict[1]<>0 then
                    j:=4+verdict[1]; totals[j]:=totals[j]+1;
                    totals[8]:=totals[8]+verdict[4];
                else totals[9]:=totals[9]+1; fi;
                continue;
            fi;
            if IsEmpty(neg) then totals[4]:=totals[4]+1; continue; fi;
            Append(located,[i,x,y,group,positive[key]]);
        od;
        Add(wire,Length(neg)); Append(wire,neg);
        Add(wire,Length(located)/5); Append(wire,located);
    od;
    answer:=Concatenation([Length(fit.wire)],fit.wire,totals,[Length(pools)]);
    for bucket in pools do Add(answer,Length(bucket)); Append(answer,bucket); od;
    Append(answer,wire);
    # Mixed scopes already carry cuts for all keys. In a fully observed
    # scope only the leading key was certified in the legacy fit wire.
    if review=2 and IsEmpty(fit.failed) and Length(fit.keys)>1 then
        for key in fit.keys{[2..Length(fit.keys)]} do
            for i in key do
                verdict:=ACCollision(ACRoleJoint(fit.columns,Difference(key,[i]),n),List(rows,Last));
                if IsEmpty(verdict) then Error("missing alternative role witness"); fi;
                Append(answer,verdict);
            od;
        od;
    fi;
    return answer;
end;
