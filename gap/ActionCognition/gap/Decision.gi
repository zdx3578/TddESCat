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
