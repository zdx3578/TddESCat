# Pure typed finite signatures. A constructor is [kind,A,B,C,table...].
# 1 is equality on A=B, 2 and 3 are supplied unary and binary total maps.
# Tables are zero based, with the last operand varying fastest. No answer
# names, clocks, partial functions or effectful constructors cross this API.
ACCheckTermSignature := function(sizes,ins,outs,ops,rows)
    local sorts,op,width,layout;
    sorts:=[1..Length(sizes)];
    layout:=Concatenation(ins,outs);
    if IsEmpty(sizes) or sizes[1]<>2 or Minimum(sizes)<1 or IsEmpty(ins) or IsEmpty(outs)
        or not IsSubset(sorts,layout) or IsEmpty(rows) then Error("bad finite signature"); fi;
    for op in ops do
        if Length(op)<4 or not op[2] in sorts or not op[4] in sorts then Error("missing operation type"); fi;
        if op[1]=1 and op[2]=op[3] and op[4]=1 then width:=0;
        elif op[1]=2 and op[3]=0 then width:=sizes[op[2]];
        elif op[1]=3 and op[3] in sorts then width:=sizes[op[2]]*sizes[op[3]];
        else Error("incompatible operation interface"); fi;
        if Length(op)<>4+width or ForAny([5..Length(op)],i->op[i]<0 or op[i]>=sizes[op[4]]) then
            Error("operation is not a finite map");
        fi;
    od;
    if ForAny(rows,r->Length(r)<>Length(layout) or
        ForAny([1..Length(layout)],i->r[i]<0 or r[i]>=sizes[layout[i]])) then Error("ill-typed occurrence"); fi;
end;

# Only equality observes a nominal sort. Rename by first occurrence, once
# per sort. Explicit tables break this symmetry and require the actual values.
# Generate restricted growth words directly, never all palette tuples.
ACFiniteDomain := function(f,work)
    local sizes,ins,ops,rows,nominal,reps,prefix,pos,bound,k,t,
          normalize,keys,codes,objects,columns,i,j,op,kept,cols,expected;
    sizes:=f.sizes; ins:=f.ins; rows:=f.rows; ops:=f.ops;
    nominal:=f.nominal; reps:=f.reps;
    # A page boundary is an exact lexicographic successor, including for
    # non-nominal domains too large to materialize in a single invocation.
    while work>0 and f.next<>fail do
        prefix:=f.next;
        Add(reps,ShallowCopy(prefix));
        work:=work-1;
        pos:=Length(ins);
        while pos>0 do
            t:=ins[pos]; bound:=sizes[t];
            if not t in f.required then bound:=1;
            elif t in nominal then
                bound:=1;
                for k in [1..pos-1] do
                    if ins[k]=t then bound:=Maximum(bound,prefix[k]+2); fi;
                od;
                bound:=Minimum(bound,sizes[t]);
            fi;
            if prefix[pos]+1<bound then
                prefix[pos]:=prefix[pos]+1;
                break;
            fi;
            prefix[pos]:=0;
            pos:=pos-1;
        od;
        if pos=0 then f.next:=fail; fi;
    od;
    if f.next<>fail then return 0; fi;
    normalize:=function(row)
        local names,k,t,r,v;
        names:=List(sizes,x->[]);
        r:=[];
        for k in [1..Length(ins)] do
            t:=ins[k]; v:=row[k];
            if not t in f.required then v:=0;
            elif t in nominal then
                if not v in names[t] then Add(names[t],v); fi;
                v:=Position(names[t],v)-1;
            fi;
            Add(r,v);
        od;
        return r;
    end;
    keys:=List(rows,normalize);
    codes:=List(keys,k->PositionSorted(reps,k));
    if reps{codes}<>keys then Error("missing finite representative"); fi;
    # Verify every generating equality over the original labelled objects,
    # including repeated rows. The quotient must preserve the equalizers.
    objects:=FinSet1(Length(rows));
    columns:=List([1..Length(ins)],k->MapOfFinSets(objects,List(rows,r->1+r[k]),FinSet1(sizes[ins[k]])));
    for op in ops do
        if op[1]<>1 or not op[4] in f.required then continue; fi;
        cols:=Positions(ins,op[2]);
        for i in cols do
            for j in cols do
                if i>=j then continue; fi;
                kept:=AsList(EmbeddingOfEqualizer(columns{[i,j]}));
                expected:=Filtered([1..Length(keys)],k->keys[k][i]=keys[k][j]);
                if kept<>expected then Error("invalid transported equalizer"); fi;
            od;
        od;
    od;
    f.codes:=codes;
    return work;
end;

# A canonical term owns its full typed extension. Alternative one-step
# derivations reference canonical terms, never resolve an alias recursively.
ACAddFiniteTerm := function(f,op,a,b,t,values)
    local key,k;
    key:=[t,values];
    k:=LookupDictionary(f.index,key);
    if k=fail then
        k:=Length(f.nodes)+1;
        AddDictionary(f.index,key,k);
        Add(f.nodes,[op,a,b,t]); Add(f.values,values);
        Add(f.bytype[t],k);
    else
        Add(f.routes,[k,op,a,b]);
    fi;
end;

ACEvaluateFiniteTerm := function(f,number,a,b)
    local op,x,y,values,w;
    op:=f.ops[number];
    x:=f.values[a];
    f.attempts:=f.attempts+1;
    if op[1]=2 then
        values:=List(x,v->op[5+v]);
    else
        y:=f.values[b];
        if op[1]=1 then
            values:=List([1..Length(x)],i->Position([false,true],x[i]=y[i])-1);
        else
            w:=f.sizes[op[3]];
            values:=List([1..Length(x)],i->op[5+w*x[i]+y[i]]);
        fi;
    fi;
    ACAddFiniteTerm(f,number,a,b,op[4],values);
end;

# Each unordered pair becomes eligible once, at its larger index. For
# noncommuting tables evaluate both well-typed orders. Preserve the cursor
# and the independent derivations when the caller's slice is exhausted.
ACAdvanceFiniteTerms := function(f,work)
    local a,b,i,op,t;
    while work>0 and f.cursor<=Length(f.nodes) do
        a:=f.cursor; t:=f.nodes[a][4];
        for i in [1..Length(f.ops)] do
            op:=f.ops[i];
            if not op[4] in f.required then continue; fi;
            if op[1]=2 then
                if op[2]=t then ACEvaluateFiniteTerm(f,i,a,0); fi;
                continue;
            fi;
            if t=op[2] then
                for b in f.bytype[op[3]] do
                    if b>a then break; fi;
                    ACEvaluateFiniteTerm(f,i,a,b);
                od;
            fi;
            if op[1]=3 and t=op[3] then
                for b in f.bytype[op[2]] do
                    if b>=a then break; fi;
                    ACEvaluateFiniteTerm(f,i,b,a);
                od;
            fi;
        od;
        work:=work-1;
        f.cursor:=a+1;
    od;
end;

ACFiniteTermResults := function(f,handle)
    local n,result,projection,j,s,labels,answer,i,prior,conflict,t,matching,factor;
    n:=Length(f.rows);
    result:=[1,handle,Length(f.reps),Length(Set(f.codes)),Length(f.nodes),Length(f.routes),f.cursor-1,f.attempts];
    if handle<>0 then return result; fi;
    Append(result,f.codes); Append(result,Flat(f.reps));
    Append(result,Flat(f.nodes)); Append(result,Flat(f.routes));
    projection:=CoastrictionToImage(MapOfFinSets(FinSet1(n),f.codes,FinSet1(Length(f.reps))));
    for j in [1..Length(f.outs)] do
        t:=f.outs[j];
        labels:=List(f.rows,r->r[Length(f.ins)+j]);
        answer:=MapOfFinSets(Source(projection),List(labels,x->x+1),FinSet1(f.sizes[t]));
        if not IsColiftable(projection,answer) then
            prior:=[]; conflict:=fail;
            for i in [1..n] do
                s:=f.codes[i];
                if not IsBound(prior[s]) then prior[s]:=i;
                elif labels[prior[s]]<>labels[i] then conflict:=[0,0,prior[s],i]; break; fi;
            od;
            if conflict=fail then Error("factor rejection without witness"); fi;
            Append(result,conflict);
            continue;
        fi;
        factor:=Colift(projection,answer);
        if PreCompose(projection,factor)<>answer then Error("wrong image factor"); fi;
        matching:=Filtered(f.bytype[t],k->f.values[k]{f.codes}=labels);
        if IsEmpty(matching) then Append(result,[0,0,0,0]);
        else Append(result,[matching[1],Length(matching),0,0]); fi;
    od;
    return result;
end;

ACFiniteTerms := function(state,sizes,ins,outs,ops,rows,token,work)
    local f,k,scope,handle,op,required,old,slots,slot;
    # A bounded working set of consumable handles. The caller can always
    # replay an older exact prefix. Slot reuse never revives the old token.
    slots:=16;
    if work<1 or token<0 then Error("invalid finite frontier"); fi;
    scope:=[sizes,ins,outs,ops,rows];
    if token=0 then
        ACCheckTermSignature(sizes,ins,outs,ops,rows);
        required:=Set(outs);
        repeat
            old:=Length(required);
            for op in ops do
                if op[4] in required then UniteSet(required,Difference(op{[2,3]},[0])); fi;
            od;
        until old=Length(required);
        f:=rec(reps:=[],codes:=[],next:=List(ins,x->0),required:=required);
        f.nominal:=Difference([2..Length(sizes)],outs);
        for op in ops do
            if op[4] in required and op[1]<>1 then f.nominal:=Difference(f.nominal,op{[2..4]}); fi;
        od;
        f.problem:=scope; f.sizes:=sizes; f.ins:=ins; f.outs:=outs; f.ops:=ops; f.rows:=rows;
        f.nodes:=[]; f.routes:=[]; f.values:=[]; f.index:=NewDictionary([1,[0]],true);
        f.cursor:=1; f.attempts:=0;
        f.bytype:=List(sizes,x->[]);
    else
        slot:=1+(token-1) mod slots;
        if not IsBound(state.finiteTerms) or not IsBound(state.finiteTerms[slot]) or
           state.finiteTerms[slot].token<>token then Error("expired finite cursor"); fi;
        f:=state.finiteTerms[slot].frontier;
        if scope<>f.problem then Error("changed finite task"); fi;
        Unbind(state.finiteTerms[slot]);
    fi;
    if f.next<>fail then
        work:=ACFiniteDomain(f,work);
        if f.next=fail then
            for k in [1..Length(ins)] do
                if ins[k] in f.required then
                    ACAddFiniteTerm(f,0,k,0,ins[k],List(f.reps,row->row[k]));
                fi;
            od;
        fi;
    fi;
    ACAdvanceFiniteTerms(f,work);
    handle:=0;
    if f.next<>fail or f.cursor<=Length(f.nodes) then
        if not IsBound(state.finiteTerms) then state.finiteTerms:=[]; state.nextFinite:=0; fi;
        state.nextFinite:=state.nextFinite+1; handle:=state.nextFinite;
        slot:=1+(handle-1) mod slots;
        state.finiteTerms[slot]:=rec(token:=handle,frontier:=f);
    fi;
    return ACFiniteTermResults(f,handle);
end;
