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
