ACDecisionBit := function(b)
    if b then return 1; fi;
    return 0;
end;

# Project concrete support into a trial order. Every offer keeps its own
# supplier. Two equal ranks share neither eligibility nor causal credit.
ACOfferOrder := function(rows)
    local order,scores,items,r,i,tries,contexts,bindings,reversed,n,a,x,y,score,answer;
    items:=[];
    scores:=[];
    for i in [1..Length(rows)] do
        r:=rows[i];
        tries:=r[1]; contexts:=r[2]; bindings:=r[3]; reversed:=r[4]; n:=r[5];
        a:=r[6]; x:=r[7]; y:=r[8];
        if tries<0 or contexts<1 or bindings<1 or n<2 or reversed<0 or reversed>n
            or not a in [1..6] or Minimum(r{[9,10]})<0 or Maximum(r{[9,10]})>=64
            or (a<6 and (x<>-1 or y<>-1)) or (a=6 and (Minimum(x,y)<0 or Maximum(x,y)>=64))
        then Error("unbound operational offer"); fi;
        score:=[ACDecisionBit(tries=0),ACDecisionBit(contexts>1),ACDecisionBit(bindings>1),ACDecisionBit(reversed=n),contexts,n,-tries];
        Add(scores,score);
        # Remaining ties are stable in lexicographic pattern order.
        Add(items,[-score,r{[6..10]},i]);
    od;
    order:=SortingPerm(items);
    answer:=[];
    for i in Permuted([1..Length(rows)],order) do
        Add(answer,i);
        Append(answer,scores[i]);
    od;
    return answer;
end;

# Pull each independent obligation back along the final endpoint. The
# result is one mask per supplier in original member order. A colour of
# zero is a value. Missing evidence and protected holds are distinct.
ACObligations := function(writes,goals)
    local table,address,valid,r,g,answer,i,p,seen;
    address:=r->64*r[2]+r[1]+1;
    valid:=r->Minimum(r{[1,2,3,4]})>=0 and Maximum(r{[1,2]})<64 and
        Maximum(r{[3,4]})<256 and r[3]<>r[4];
    table:=[];
    for r in writes do
        p:=address(r);
        if not valid(r) or IsBound(table[p]) then Error("nonfunctional endpoint"); fi;
        table[p]:=r{[3,4]};
    od;
    answer:=[];
    for g in goals do
        if Length(g)=0 then Error("empty obligation"); fi;
        seen:=[];
        for r in g do
            i:=address(r);
            if not valid(r) or IsBound(seen[i]) or not r[5] in [0,1] then Error("unbound goal"); fi;
            seen[i]:=true;
            if r[5]=0 then Add(answer,1);
            elif not IsBound(table[i]) then Add(answer,2);
            elif table[i]<>r{[3,4]} then Add(answer,3);
            else Add(answer,0); fi;
        od;
    od;
    return answer;
end;
