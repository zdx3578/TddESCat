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

# Names are interned in lexicographic order on the adapter. Only their
# equality (and the ordering of disclosed service descriptors) matters.
ACLeadCommands := function(rows,rotation,turn)
    local groups,r,k,s,signatures,history,counts,order,rank,leaders,
          keys,best,scope,selected,key,values,n;
    n:=Length(rows);
    if not rotation in [0,1] or turn<0 then Error("invalid service round"); fi;
    groups:=[];
    for k in [1..n] do
        r:=rows[k]; s:=r[1];
        if s<1 or s>n or not r[2] in [0..7] or not r[9] in [0,1] or Minimum(r{[5..7]})<1
            or (r[2]=6 and (Minimum(r{[3,4]})<0 or Maximum(r{[3,4]})>63))
            or (r[2]<>6 and r{[3,4]}<>[-1,-1])
        then Error("invalid scoped command"); fi;
        if not IsBound(groups[s]) then groups[s]:=[]; fi;
        Add(groups[s],k);
    od;
    if not IsDenseList(groups) then Error("missing comparison scope"); fi;
    order:=[1..Length(groups)];
    if rotation=1 and Length(groups)>1 then
        signatures:=List(groups,g->Set(List(g,i->rows[i]{[2..7]})));
        history:=[]; rank:=[]; counts:=[];
        for s in order do
            key:=signatures[s];
            k:=Position(history,key);
            if k=fail then Add(history,key); k:=Length(history); fi;
            if not IsBound(counts[k]) then counts[k]:=0; fi;
            counts[k]:=counts[k]+1;
            rank[s]:=[counts[k],key,s];
        od;
        SortBy(order,s->rank[s]);
    fi;
    scope:=order[1+turn mod Length(order)];
    selected:=groups[scope];
    # Keep original occurrence indices. A later tie must not move a
    # ticket, even if all its public fields duplicate an earlier one.
    keys:=Set(List(selected,i->rows[i]{[2..4]}));
    leaders:=[]; best:=[];
    for k in selected do
        r:=rows[k]; s:=PositionSorted(keys,r{[2..4]});
        values:=r{[8,9]};
        if not IsBound(best[s]) or values>best[s] then
            best[s]:=values; leaders[s]:=k;
        fi;
    od;
    return Concatenation([Length(order),scope,Length(leaders)],order,leaders);
end;

# Each command has a separate scoped proof of who can be served.
# Row: question, vote, priority, ready, ticket family, numeric, repair,
# step, forecast length, linked, binding, receipt goal, merit.
ACServicePlan := function(rows,leader,compatible)
    local first,r,i,program,goal,served,votes,best,rank,other,receipt,committed;
    if not leader in [1..Length(rows)] or not compatible in [0,1] then Error("unbound leader"); fi;
    for r in rows do
        if Minimum(r{[1,2]})<1 or not r[5] in [0..3] or
           not ForAll(r{[3,4,6,7,10,11,12]},b->b in [0,1]) or Minimum(r{[8,9]})<0 or
           (r[5]<>1 and Maximum(r{[6..9]})>0) or (r[5]<>2 and Maximum(r{[10,11]})>0)
        then Error("malformed service obligation"); fi;
    od;
    first:=rows[leader];
    receipt:=first[12]=1; committed:=receipt or first[10]=1;
    program:=0; goal:=0; served:=[];
    if not committed then
        if first[5]=1 then program:=leader;
        else
            best:=fail; other:=0;
            for i in [1..Length(rows)] do
                r:=rows[i];
                if r[5]<>1 then continue; fi;
                if r[6]=1 and (other=0 or r[8]>rows[other][8]) then other:=i; fi;
                if r[4]=0 then continue; fi;
                rank:=[-r[6],r[7],r[13],ACDecisionBit(r[8]>1),-r[9]];
                if best=fail or rank>best then program:=i; best:=rank; fi;
            od;
            if program=0 then program:=other; fi;
        fi;
    fi;
    if not receipt then
        if first[5]=2 then goal:=leader;
        else
            for i in [1..Length(rows)] do
                r:=rows[i];
                if r[5]=2 and r[4]=1 and r[10]=0 and r[11]=0 and (goal=0 or r[13]>rows[goal][13]) then
                    goal:=i;
                fi;
            od;
        fi;
    fi;
    for r in rows do if r[11]=1 then AddSet(served,r[1]); fi; od;
    for i in [program,goal] do if i>0 then AddSet(served,rows[i][1]); fi; od;
    votes:=[];
    for r in rows do
        if r[3]=1 and (compatible=0 or r[5]=0 or r[1] in served) then Add(votes,r[2]); fi;
    od;
    return Concatenation([program,goal,Length(Set(votes)),Length(served)],served);
end;

# Use exact fractions for finite guarantees. A binary64 merit travels as
# its monotone, signed integer representation with denominator one.
ACServiceOrder := function(rows)
    local keys,values,order,top,ties;
    keys:=List(rows,r->r{[1..3]});
    if keys<>Set(keys) or ForAny(rows,r->r[5]<1 or r[6]<0) then Error("inconsistent command ranking"); fi;
    values:=List(rows,r->[r[4]/r[5],r[6]]);
    order:=[1..Length(rows)];
    SortBy(order,i->[-values[i][1],-values[i][2],keys[i]]);
    top:=values[order[1]];
    ties:=Filtered(order,i->values[i]=top);
    return Concatenation([Length(ties)],order,ties);
end;
