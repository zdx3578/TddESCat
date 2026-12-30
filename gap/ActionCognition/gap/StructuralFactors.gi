# A request has one already authorised answer per observed row.  The query
# extends the reading maps only.  It never participates in a descent proof.
# Number fibres in first-observation order, independently of CAP's enumeration.
ACFibreNumbers:=function(rows)
    local ids,prior,reps,codes,i;
    ids:=ACCanonical(rows); prior:=[]; reps:=[]; codes:=[];
    for i in [1..Length(ids)] do
        if not IsBound(prior[ids[i]]) then
            Add(reps,i); prior[ids[i]]:=Length(reps);
        fi;
        codes[i]:=prior[ids[i]];
    od;
    return rec(codes:=codes,representatives:=reps);
end;

# Return the first collision in row order. Restrict the kernel pair to this
# two-row witness rather than materialising the square of the whole fibre.
ACFibreConflict:=function(keys,target)
    local prior,i,j,d,reading,answer,p,q,same,bad;
    prior:=[];
    for j in [1..Length(keys)] do
        if not IsBound(prior[keys[j]]) then prior[keys[j]]:=j;
        else
            i:=prior[keys[j]];
            if target[i]<>target[j] then
                d:=FinSet1(2);
                reading:=MapOfFinSets(d,keys{[i,j]},FinSet1(Length(keys)));
                answer:=MapOfFinSets(d,target{[i,j]},FinSet1(Length(keys)));
                p:=ProjectionInFactorOfFiberProduct([reading,reading],1);
                q:=ProjectionInFactorOfFiberProduct([reading,reading],2);
                same:=EmbeddingOfEqualizer(Source(p),[PreCompose(p,answer),PreCompose(q,answer)]);
                bad:=Difference([1..Length(AsList(p))],AsList(same));
                if Set(List(bad,k->[AsList(p)[k],AsList(q)[k]]))<>[[1,2],[2,1]] or
                   IsColiftable(reading,answer) then Error("unproved fibre collision"); fi;
                return [i,j];
            fi;
        fi;
    od;
    return fail;
end;

# For deletion, only the equivalence on history matters. Prefix and suffix
# classes keep one scan per distinct reading, even if it has many aliases.
ACFibreDeletions:=function(columns,labels,conflict)
    local n,rows,histories,classes,counts,ids,k,prefix,suffix,merge,without,proofs;
    if IsEmpty(columns) or Maximum(labels)=1 then return List(columns,x->fail); fi;
    n:=Length(labels); rows:=[1..n];
    histories:=List(columns,x->x{rows});
    classes:=Set(histories);
    ids:=List(histories,x->PositionSorted(classes,x));
    counts:=List(classes,x->0);
    for k in ids do counts[k]:=counts[k]+1; od;
    merge:=function(a,b)
        return ACCanonical(List(rows,i->[a[i],b[i]]));
    end;
    prefix:=[List(rows,i->1)];
    for k in [1..Length(classes)] do Add(prefix,merge(prefix[k],classes[k])); od;
    suffix:=prefix[1]; proofs:=[];
    for k in Reversed([1..Length(classes)]) do
        if counts[k]>1 then proofs[k]:=conflict;
        else
            without:=merge(prefix[k],suffix);
            proofs[k]:=ACFibreConflict(without,labels);
        fi;
        suffix:=merge(classes[k],suffix);
    od;
    return proofs{ids};
end;

ACStructureFactor:=function(columns,answers,query)
    local n,rows,domain,reads,k,reading,column,joined,raw,image,projection,
          representatives,codes,position,index,support,labels,target,answer,conflict,
          factor,rule,localValue,inclusion,restricted,subtarget,embedding;
    n:=Length(answers); rows:=[1..n];
    if Length(columns)<>Length(query) or not ForAll(answers,IsInt) or not ForAll(query,IsInt) or
       ForAny(columns,c->Length(c)<>n or not ForAll(c,IsInt)) then
        Error("unbound structure request");
    fi;
    if n=0 then
        return rec(projection:=[],representatives:=[],index:=0,support:=[],factor:=[],
                   conflict:=fail,local_value:=fail,deletions:=List(columns,x->fail));
    fi;
    domain:=FinSet1(n+1);
    reads:=List([1..Length(columns)],j->ACFibreNumbers(Concatenation(columns[j],[query[j]])).codes);
    reading:=MapOfFinSets(domain,List([1..n+1],i->1),FinSet1(1));
    # Take each binary product only on the observed domain, then immediately
    # pass to the image. The product of all nominal codomains is never built.
    for k in Set(reads) do
        if Maximum(k)>1 then
            column:=MapOfFinSets(domain,k,FinSet1(Maximum(k)));
            joined:=UniversalMorphismIntoDirectProduct([reading,column]);
            reading:=CoastrictionToImage(joined);
            if PreCompose(reading,ImageEmbedding(joined))<>joined then Error("lost joint reading"); fi;
            if Length(Set(AsList(reading)))=n+1 then break; fi;
        fi;
    od;
    raw:=MapOfFinSets(FinSet1(n),AsList(reading){rows},Range(reading));
    projection:=CoastrictionToImage(raw); embedding:=ImageEmbedding(raw);
    if PreCompose(projection,embedding)<>raw then Error("lost observation image"); fi;
    image:=ACFibreNumbers(AsList(projection)); codes:=image.codes;
    representatives:=image.representatives;
    position:=Position(AsList(embedding),AsList(reading)[n+1]);
    if position=fail then index:=0; support:=[];
    else
        support:=Positions(AsList(projection),position);
        index:=codes[support[1]];
    fi;
    labels:=ACFibreNumbers(answers);
    target:=answers{labels.representatives};
    answer:=MapOfFinSets(Source(projection),labels.codes,FinSet1(Length(target)));
    conflict:=ACFibreConflict(codes,labels.codes);
    if IsColiftable(projection,answer)<>(conflict=fail) then Error("wrong descent obstruction"); fi;
    factor:=[]; localValue:=fail;
    if conflict=fail then
        rule:=Colift(projection,answer);
        if PreCompose(projection,rule)<>answer then Error("factor does not recover observations"); fi;
        factor:=target{AsList(rule){AsList(projection){representatives}}};
        if index>0 then localValue:=factor[index]; fi;
    elif index>0 then
        # A local descent does not confer a global function.
        inclusion:=MapOfFinSets(FinSet1(Length(support)),support,Source(projection));
        restricted:=CoastrictionToImage(PreCompose(inclusion,projection));
        subtarget:=PreCompose(inclusion,answer);
        if IsColiftable(restricted,subtarget) then
            rule:=Colift(restricted,subtarget);
            if PreCompose(restricted,rule)<>subtarget then Error("lost current fibre"); fi;
            localValue:=target[AsList(rule)[1]];
        fi;
    fi;
    return rec(projection:=codes,representatives:=representatives,index:=index,support:=support,
               factor:=factor,conflict:=conflict,local_value:=localValue,
               deletions:=ACFibreDeletions(reads,labels.codes,conflict));
end;

ACStructureReply:=function(streamed)
    local fields,pair,p;
    pair:=function(x)
        if x=fail then return [0,0]; fi;
        return x;
    end;
    fields:=[Length(streamed.representatives),streamed.index,Length(streamed.support)];
    Append(fields,pair(streamed.conflict));
    if streamed.local_value=fail then Append(fields,[0,0]);
    else Append(fields,[1,streamed.local_value]); fi;
    Append(fields,streamed.projection); Append(fields,streamed.representatives);
    Append(fields,streamed.factor); Append(fields,streamed.support);
    for p in streamed.deletions do Append(fields,pair(p)); od;
    return fields;
end;

# Work over the actual common endpoint. After restricting to one left
# edge, the pullback over that endpoint is 1 times k. Isomorphic fibres
# share the CAP projections, never the physical endpoint identities.
ACFibreJoinShape:=function(k)
    local one,left,right,p,q;
    one:=FinSet1(1);
    left:=MapOfFinSets(one,[1],one);
    right:=MapOfFinSets(FinSet1(k),List([1..k],i->1),one);
    p:=ProjectionInFactorOfFiberProduct([left,right],1);
    q:=ProjectionInFactorOfFiberProduct([left,right],2);
    if PreCompose(p,left)<>PreCompose(q,right) or Set(AsList(q))<>[1..k] or
       Length(AsList(p))<>k then Error("incomplete restricted pullback"); fi;
    return AsList(q);
end;

ACComposedImage:=function(n,pairs,left,right)
    local d,v,slot,first,last,p,q,a,b,joined,image,endpoints,i;
    if IsEmpty(left) then return []; fi;
    d:=FinSet1(Length(pairs)); v:=FinSet1(n); slot:=FinSet1(Length(left));
    first:=MapOfFinSets(d,List(pairs,x->x[1]),v);
    last:=MapOfFinSets(d,List(pairs,x->x[2]),v);
    p:=MapOfFinSets(slot,left,d); q:=MapOfFinSets(slot,right,d);
    if PreCompose(p,last)<>PreCompose(q,first) then Error("unbound composition"); fi;
    a:=PreCompose(p,first); b:=PreCompose(q,last);
    joined:=UniversalMorphismIntoDirectProduct([a,b]);
    image:=AsList(ImageEmbedding(joined));
    if Length(image)<>Length(left) or Set(AsList(joined))<>Set(image) then
        Error("lost a composition witness");
    fi;
    endpoints:=NewDictionary(0,true);
    for i in [1..Length(left)] do
        AddDictionary(endpoints,AsList(joined)[i],[AsList(a)[i],AsList(b)[i]]);
    od;
    return Set(List(image,k->LookupDictionary(endpoints,k)));
end;

# A sparse total-order generator has a unique head and visits every
# vertex. An arbitrary non-transitive DAG is not a closed strict order.
ACChainDomain:=function(n,pairs,out)
    local targets,head,i,steps;
    if Length(pairs)<>n-1 or ForAny(out,row->Length(row)>1) then return false; fi;
    targets:=Set(List(pairs,x->x[2]));
    if Length(targets)<>n-1 then return false; fi;
    head:=Difference([1..n],targets)[1];
    i:=head; steps:=0;
    while not IsEmpty(out[i]) and steps<n do
        i:=pairs[out[i][1]][2]; steps:=steps+1;
    od;
    return steps=n-1;
end;

ACRelationCovers:=function(n,edges)
    local pairs,out,k,i,j,index,targets,seen,chain,first,second,shapes,pre,post,
          next,selected,degree,composite,edgesFrom;
    pairs:=Set(edges);
    if n<0 or Length(pairs)<>Length(edges) or ForAny(pairs,x->Length(x)<>2 or
       Minimum(x)<1 or Maximum(x)>n or x[1]=x[2]) then Error("invalid strict comparison"); fi;
    out:=List([1..n],i->[]);
    for k in [1..Length(pairs)] do Add(out[pairs[k][1]],k); od;
    chain:=ACChainDomain(n,pairs,out);
    degree:=List(out,Length);
    if not chain and ForAny(pairs,x->degree[x[1]]<=degree[x[2]]) then
        Error("not a strict closed order");
    fi;
    targets:=List(out,x->0); seen:=List(out,x->0);
    first:=[]; second:=[]; shapes:=[];
    for i in [1..n] do
        edgesFrom:=out[i];
        for k in edgesFrom do targets[pairs[k][2]]:=i; od;
        # A covered middle vertex has only endpoints already accounted
        # for: its upper cone is contained in the earlier one. Process
        # larger cones first. Keep just one path for each image pair.
        SortBy(edgesFrom,k->-degree[pairs[k][2]]);
        for pre in edgesFrom do
            j:=pairs[pre][2];
            if seen[j]=i then continue; fi;
            selected:=[];
            for post in out[j] do
                next:=pairs[post][2];
                if not chain and targets[next]<>i then Error("incomplete transitive order"); fi;
                if seen[next]<>i then
                    seen[next]:=i; Add(selected,post);
                fi;
            od;
            k:=Length(selected);
            if k>0 then
                if not IsBound(shapes[k]) then shapes[k]:=ACFibreJoinShape(k); fi;
                for index in shapes[k] do
                    Add(first,pre); Add(second,selected[index]);
                od;
            fi;
        od;
    od;
    composite:=ACComposedImage(n,pairs,first,second);
    return rec(composite:=composite,direct:=Difference(pairs,composite));
end;

ACOrderedCovers:=function(n)
    if n<0 then Error("invalid order size"); fi;
    return ACRelationCovers(n,List([1..n-1],i->[i,i+1])).direct;
end;
