# A prior is a finite action on observed role signatures. The source alphabet
# has no action numbers, colours, game names, coordinates or control grants.
# The local alphabet contains all four quarter turns and two failure values:
# no complete landing (5), and more than one complete landing (6).
ACTransferSignature := function(r)
    return r[1] in [0,1] and r[2] in [0,1] and r[3] in [0..3] and
        r[4] in [1..15] and r[5] in [0..6] and
        (not r[5] in [1..4] or QuoInt(r[4],2^(r[5]-1)) mod 2 = 1);
end;

ACTransferFit := function(rows)
    local keys,one,solution,out,i;
    if not ForAll(rows,r->ACTransferSignature(r) and r[5]>0) then
        Error("invalid prior observation");
    fi;
    keys:=ACCanonical(List(rows,r->r{[1..4]}));
    one:=List(rows,r->1);
    solution:=ACFiniteAction(keys,List(rows,Last),one,one);
    out:=[];
    # Preserve a concrete obstruction for every row in a disputed fibre.
    for i in [1..Length(rows)] do
        if solution[4*i+3]=2 then Append(out,[0,solution[4*i+4]]);
        else Append(out,[rows[i][5],0]); fi;
    od;
    return out;
end;

ACTransferMoves := function(d)
    return [d,[-d[2],d[1]],-d,[d[2],-d[1]]];
end;

# The new action must have its own measured correspondence in this target.
# Compare every member under that correspondence; an equal size is insufficient.
ACTransferAgreement := function(rows,u,v,a,b)
    local x,y,n,k;
    n:=Length(rows);
    x:=List(rows,r->[r[1]-rows[1][1],r[2]-rows[1][2],r[5],u,v]);
    y:=List(rows,r->[r[3]-rows[1][3],r[4]-rows[1][4],u,a,b]);
    k:=ACCanonical(Concatenation(x,y));
    return Length(ActionMatch(k{[1..n]},k{[n+1..2*n]}));
end;

ACTransferLookup := function(rows,keys,key,agreement,n,live)
    local i,r;
    if agreement<>n then return [6,0]; fi;
    if key[3]<0 then return [7,0]; fi;
    if key[4]=0 then return [8,0]; fi;
    i:=Position(keys,key);
    if i=fail then return [2,0]; fi;
    r:=rows[i];
    if r[5]=0 then return [3,0]; fi;
    if r[5] in [5,6] then return [r[5]-1,0]; fi;
    if live=0 then return [9,0]; fi;
    return [1,r[5]];
end;

ACTransferApply := function(rows,p,table)
    local n,moves,rotation,mask,k,keys,key,good,wrong,real,misbound,empty,
          u,v,a,b,output,r,delta,at,other,inside;
    n:=Length(rows);
    moves:=ACTransferMoves(p{[3,4]});
    u:=p[7]; v:=p[8]; a:=p[9]; b:=p[10];
    at:=List(rows,r->r{[1,2]});
    other:=List(rows,r->r{[3,4]});
    inside:=q->Minimum(q)>=0 and Maximum(q)<64;
    keys:=List(table,t->t{[1..4]});
    if not (ForAll(p{[1,2,11]},x->x in [0,1]) and
            ForAll(p{[7..10]},x->x in [0..255]) and u<>v and a<>b and
            p{[3,4]}<>[0,0] and p{[5,6]}<>[0,0] and
            IsSet(at) and IsSet(other) and
            ForAll(at,q->inside(q) and inside(q-moves[1])) and
            ForAll(other,q->inside(q) and inside(q-p{[5,6]})) and
            ForAll(rows,r->r[5] in [0..255] and Minimum(r{[6..9]})>=-1 and Maximum(r{[6..9]})<256) and
            Length(Set(keys))=Length(keys) and ForAll(table,ACTransferSignature))
    then Error("invalid target role"); fi;
    rotation:=Position(moves,p{[5,6]});
    if rotation=fail then rotation:=-1; else rotation:=rotation-1; fi;
    mask:=0;
    for k in [1..4] do
        if ForAll(rows,r->r[5+k]=v and inside(r{[1,2]}+moves[k])) then
            if not IsEmpty(Intersection(at,List(at,q->q+moves[k]))) then
                Error("inconsistent landing input");
            fi;
            mask:=mask+2^(k-1);
        fi;
    od;
    key:=[p[1],p[2],rotation,mask];
    good:=ACTransferAgreement(rows,u,v,a,b);
    wrong:=ACTransferAgreement(rows,u,v,v,u);
    real:=ACTransferLookup(table,keys,key,good,n,p[11]);
    misbound:=ACTransferLookup(table,keys,key,wrong,n,p[11]);
    empty:=ACTransferLookup([],[],key,good,n,p[11]);
    if misbound[2]<>0 or empty[2]<>0 then Error("unearned target authority"); fi;
    output:=[real[1],misbound[1],empty[1],rotation,mask,real[2],good];
    if real[1]<>1 then return output; fi;
    delta:=moves[real[2]];
    for r in rows do
        Append(output,[r[1],r[2],u,v,r[1]+delta[1],r[2]+delta[2],v,u]);
    od;
    return output;
end;

# The actual post-action colours are sent only after binding has been frozen.
ACTransferAnswer := function(rows,p)
    local k,hits;
    if not (p[1] in [1..15] and p[2] in [0..255] and p[3] in [0..255] and p[2]<>p[3]
        and ForAll(rows,r->r[1]>=0 and Minimum(r)>=-1 and Maximum(r)<256)) then
        Error("invalid role settlement");
    fi;
    hits:=[];
    for k in [1..4] do
        if QuoInt(p[1],2^(k-1)) mod 2 = 1 and ForAll(rows,r->r[1]=p[3] and r[1+k]=p[2]) then
            Add(hits,k);
        fi;
    od;
    if Length(hits)=1 then return hits; fi;
    if IsEmpty(hits) then return [5]; fi;
    return [6];
end;

# Recover reciprocal legs on the observed image, retaining disconnected
# members. A tied population is unresolved; it supplies no chosen orientation.
ACTransferRoles := function(rows)
    local groups,r,counts,i,p,pairs,pair,u,v,left,right,delta,output;
    groups:=NewDictionary([1,1],true);
    counts:=[];
    pairs:=[];
    if not IsSet(List(rows,r->r{[1,2]})) then Error("unordered endpoint"); fi;
    for i in [1..Length(rows)] do
        r:=rows[i];
        if Minimum(r)<0 or Maximum(r{[1,2]})>=64 or Maximum(r{[3,4]})>=256 or
           Maximum(r{[5,6]})>4096 or r[3]=r[4] then Error("invalid endpoint"); fi;
        for p in [3,4] do
            if IsBound(counts[r[p]+1]) and counts[r[p]+1]<>r[p+2] then
                Error("inconsistent public population");
            fi;
            counts[r[p]+1]:=r[p+2];
        od;
        pair:=r{[3,4]};
        if LookupDictionary(groups,pair)=fail then
            AddDictionary(groups,pair,[]);
            if r[5]<r[6] then Add(pairs,pair); fi;
        fi;
        Add(LookupDictionary(groups,pair),i);
    od;
    output:=[];
    for pair in pairs do
        u:=pair[1]; v:=pair[2];
        left:=LookupDictionary(groups,pair);
        right:=LookupDictionary(groups,[v,u]);
        if right=fail or Length(left)<>Length(right) then continue; fi;
        delta:=rows[right[1]]{[1,2]}-rows[left[1]]{[1,2]};
        if ForAll([1..Length(left)],i->rows[left[i]]{[1,2]}+delta=rows[right[i]]{[1,2]}) then
            Append(output,[u,v,delta[1],delta[2],Length(right)]);
            Append(output,right);
        fi;
    od;
    return output;
end;

# The bridge indexes the public prefix by the measured command and the
# ordered, colour-labelled member correspondence. Row 1 is the question
# (unknown answer = 0); all subsequent rows are earlier receipts of that
# same correspondence. An obstruction affects only its own purpose.
ACTransferAdmission := function(rows,p)
    local query,key,answered,eligible,chosen,flags,used,denied,side,s,v,i,r,mask,result;
    query:=rows[1];
    key:=query{[1..4]};
    if not (query[5]=0 and key[1] in [0,1] and key[2] in [0,1] and
            key[3] in [-1..3] and key[4] in [0..15] and
            ForAll(rows,r->Minimum(r{[6,7]})>=0 and Maximum(r{[6,7]})<64)) then
        Error("invalid transfer assignment");
    fi;
    flags:=[p[1],p[3]]; answered:=[p[2],p[4]];
    denied:=[[],[]]; used:=0;
    for side in [1,2] do
        s:=flags[side]; v:=answered[side];
        if not (s in [1..8] and ((s<>1 and v=0) or
                (s=1 and v in [1..4] and ACTransferSignature(Concatenation(key,[v]))))) then
            Error("invalid prior outcome");
        fi;
    od;
    for i in [2..Length(rows)] do
        r:=rows[i];
        if not ACTransferSignature(r) or r[5]=0 then Error("invalid witnessed outcome"); fi;
        if r{[1..4]}<>key then continue; fi;
        if r{[6,7]}=query{[6,7]} then used:=1; fi;
        for side in [1,2] do
            if flags[side]=1 and answered[side]<>r[5] then Add(denied[side],i-1); fi;
        od;
    od;
    eligible:=[];
    for side in [1,2] do
        if not IsEmpty(denied[side]) then flags[side]:=9; fi;
        if flags[side]=1 then Add(eligible,side); fi;
    od;
    mask:=Sum(eligible,i->2^(i-1));
    if mask=0 then chosen:=0;
    elif mask=3 and answered[1]<>answered[2] then chosen:=-1;
    else chosen:=eligible[1]; fi;
    result:=[flags[1],flags[2],mask,chosen,used,Length(denied[1]),Length(denied[2])];
    return Concatenation(result,denied[1],denied[2]);
end;

# First ask which commands may be expanded. When eligible, the second
# pass consumes only locally witnessed questions, in the original order.
ACTransferExplore := function(rows,p)
    local keys,candidates,i,slot;
    keys:=List(rows,First);
    if not (p[1] in [0,1] and p[2] in [0,1] and p[3]>=0 and p[4] in [0,1] and
            IsSortedList(keys) and Last(keys)<=Length(keys) and Set(keys)=[1..Last(keys)] and
            ForAll(rows,r->r[3] in [-1..2] and r[4] in [0,1])) then
        Error("invalid transfer exploration domain");
    fi;
    if p[4]=0 and (not IsSet(keys) or ForAny(rows,r->r[3]<>0 or r[4]<>0)) then
        Error("premature transfer expansion");
    fi;
    if p[1]<>0 or p[2]<>0 or p[3]<>0 or Last(keys)<2 or ForAny(rows,r->r[2]<>0) then
        return [];
    fi;
    if p[4]=0 then return keys; fi;
    candidates:=Filtered([1..Length(rows)],i->rows[i][3]>0 and rows[i][4]=0);
    if IsEmpty(candidates) then return []; fi;
    slot:=keys[First(candidates)];
    return Concatenation([slot],candidates);
end;

# Reject a competing write as a whole. Only proposals that have survived
# local validity and holds participate in the global overlap test.
ACTransferResolve := function(rows,p)
    local groups,status,locations,emitted,answers,slot,i,g,r,k,extra,
          available,site,conflict;
    if not ForAll(p,x->x in [0,1]) then Error("invalid prior safeguards"); fi;
    groups:=[]; status:=[];
    for i in [1..Length(rows)] do
        r:=rows[i]; slot:=r[1];
        if slot=Length(groups)+1 then Add(groups,[]); fi;
        if slot<>Length(groups) or slot<1 or not r[2] in [-1..1] then
            Error("noncontiguous prior groups");
        fi;
        if r[2]<>1 then
            if not ForAll(r{[3..11]},IsZero) then Error("unadmitted write"); fi;
        elif not (Minimum(r{[3,4]})>=0 and Maximum(r{[3,4]})<64 and r[5]<>r[6] and
                Minimum(r{[5,6]})>=0 and Maximum(r{[5,6,7,8]})<256 and
                (r{[7,8]}=[-1,-1] or Minimum(r{[7,8]})>=0 and r[7]<>r[8]) and
                ForAll(r{[9..11]},x->x in [0,1])) then Error("invalid prior write"); fi;
        Add(groups[slot],i);
    od;
    site:=r->r{[3,4]};
    available:=r->r{[5,6]}=r{[7,8]};
    conflict:=r->not available(r) and (r[10]=1 or r[7]>=0 or p[2]=1);
    locations:=NewDictionary([1,1],true);
    for slot in [1..Length(groups)] do
        g:=rows{groups[slot]};
        if Length(Set(List(g,r->r[2])))<>1 or (g[1][2]<>1 and Length(g)<>1)
            or Length(Set(List(g,site)))<>Length(g) then Error("mixed prior group"); fi;
        if g[1][2]=-1 then k:=1;
        elif g[1][2]=0 then k:=2;
        elif p[1]=1 then k:=3;
        elif ForAny(g,r->r[9]=1) then k:=4;
        elif ForAny(g,conflict) then k:=5;
        elif ForAny(g,r->r[11]=1) then k:=6;
        else
            k:=7;
            for r in g do
                answers:=LookupDictionary(locations,site(r));
                if answers=fail then
                    answers:=[];
                    AddDictionary(locations,site(r),answers);
                fi;
                AddSet(answers,r{[5,6]});
            od;
        fi;
        Add(status,k);
    od;
    emitted:=NewDictionary([1,1],true);
    extra:=[];
    for slot in [1..Length(groups)] do
        if status[slot]<>7 then continue; fi;
        g:=groups[slot];
        if ForAny(g,i->Length(LookupDictionary(locations,site(rows[i])))>1) then
            status[slot]:=8;
            continue;
        fi;
        for i in g do
            r:=rows[i];
            if available(r) or LookupDictionary(emitted,site(r))<>fail then continue; fi;
            AddDictionary(emitted,site(r),true);
            Add(extra,i);
        od;
    od;
    return Concatenation(status,extra);
end;

# Keep a separate observation for every directed colour change. The inverse
# pair, when present in the same transition, belongs to the reciprocal program.
ACTransferDirected := function(rows)
    local byPair, colours, r, pair, i;
    byPair:=NewDictionary([1,1],true);
    colours:=[];
    if not IsSet(List(rows,r->r{[1,2]})) then Error("unordered directed endpoint"); fi;
    for i in [1..Length(rows)] do
        r:=rows[i];
        if Minimum(r)<0 or Maximum(r{[1,2]})>=64 or Maximum(r{[3,4]})>=256 or r[3]=r[4] then
            Error("invalid directed endpoint");
        fi;
        pair:=r{[3,4]};
        if LookupDictionary(byPair,pair)=fail then
            AddDictionary(byPair,pair,[]);
            Add(colours,pair);
        fi;
        Add(LookupDictionary(byPair,pair),i);
    od;
    return rec(byPair:=byPair,keys:=Filtered(colours,p->LookupDictionary(byPair,Reversed(p))=fail));
end;

# Only observed outcomes may supply a step. No successor or a mismatching
# support is a negative observation. Such rows must survive factorization.
ACTransferSuccessions := function(rows,cut)
    local now,prior,before,after,pair,left,right,shift,k,n,answer;
    if cut<0 or cut>Length(rows) then Error("invalid succession cut"); fi;
    before:=rows{[1..cut]};
    after:=rows{[cut+1..Length(rows)]};
    prior:=ACTransferDirected(before);
    now:=ACTransferDirected(after);
    answer:=[Length(prior.keys)];
    for pair in prior.keys do
        left:=List(LookupDictionary(prior.byPair,pair),i->before[i]{[1,2]});
        right:=LookupDictionary(now.byPair,pair);
        shift:=[0,0];
        if right<>fail and Length(left)=Length(right) and
           LookupDictionary(now.byPair,Reversed(pair))=fail then
            right:=List(right,i->after[i]{[1,2]});
            n:=Length(left);
            k:=ACCanonical(Concatenation(List(left,p->p-left[1]),List(right,p->p-right[1])));
            if Length(ActionMatch(k{[1..n]},k{[n+1..2*n]}))=n then
                shift:=right[1]-left[1];
            fi;
        fi;
        Append(answer,shift);
    od;
    for pair in now.keys do
        right:=LookupDictionary(now.byPair,pair);
        Add(answer,Length(right));
        Append(answer,right);
    od;
    return answer;
end;

# A fresh target witness supplies the colour roles and current action. The
# earlier level may supply the relative movement, never a command or a grant.
ACContinuationBinding := function(query,source,u,v,actual,desired)
    if ACTransferAgreement(query,v,u,actual,desired)<>Length(query) then return 6; fi;
    if IsEmpty(source) then return 2; fi;
    return 1;
end;

ACTransferContinuation := function(rows,params)
    local n,u,v,history,query,source,observed,ones,proof,wrong,blank,
          delta,blocked,status,out,r,point,peer,good;
    n:=params[2]; u:=params[3]; v:=params[4];
    if n<1 or n>Length(rows) or u=v or Minimum(u,v)<0 or Maximum(u,v)>255 then
        Error("invalid continuation boundary");
    fi;
    history:=rows{[1..Length(rows)-n]};
    query:=rows{[Length(rows)-n+1..Length(rows)]};
    if not (List(history,First)=SortedList(List(history,First)) and
            ForAll(history,r->r[1] in [0,1] and Maximum(List(r{[2,3]},AbsInt))<64
                         and ForAll(r{[4..6]},IsZero)) and
            IsSet(List(query,r->r{[1,2]})) and IsSet(List(query,r->r{[3,4]})) and
            ForAll(query,r->Minimum(r{[1..4]})>=0 and Maximum(r{[1..4]})<64 and
                r[5] in [0..255] and r[6] in [-1..255])) then Error("invalid continuation evidence"); fi;
    source:=List(Filtered(history,r->r[1]=0),r->r{[2,3]});
    observed:=List(Filtered(history,r->r[1]=1),r->r{[2,3]});
    good:=ACContinuationBinding(query,source,u,v,v,u);
    wrong:=ACContinuationBinding(query,source,u,v,u,v);
    blank:=ACContinuationBinding(query,[],u,v,v,u);
    if wrong=1 or blank=1 then Error("unearned continuation"); fi;
    blocked:=[];
    peer:=0;
    if good<>1 then status:=good;
    else
        ones:=List(source,r->1);
        proof:=ACFiniteAction(ones,ACCanonical(source),ones,ones);
        delta:=source[1];
        if proof[7]=2 then
            status:=3;
            peer:=proof[8];
        elif delta=[0,0] then status:=4;
        elif ForAny(query,r->r[6]<>u or Minimum(r{[1,2]}+delta)<0 or Maximum(r{[1,2]}+delta)>=64)
            then status:=8;
        else
            blocked:=Filtered([1..Length(observed)],i->observed[i]<>delta);
            if not IsEmpty(blocked) then status:=9;
            elif not IsEmpty(observed) then status:=10;
            else status:=1; fi;
        fi;
    fi;
    out:=Concatenation([status,wrong,blank,peer,Length(blocked)],blocked);
    if status=1 then
        for r in query do
            point:=r{[1,2]}+delta;
            Append(out,[point[1],point[2],u,v]);
        od;
    fi;
    return out;
end;

ACTransferSequence := function(rows,p)
    if p[1]=1 and p[3]=0 and p[4]=0 then return ACTransferSuccessions(rows,p[2]); fi;
    if p[1]=2 then return ACTransferContinuation(rows,p); fi;
    Error("invalid sequence operation");
end;
