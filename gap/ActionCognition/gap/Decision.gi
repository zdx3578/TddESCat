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
        Maximum(r{[3,4]})<256;
    table:=[];
    for r in writes do
        p:=address(r);
        if not valid(r) or r[3]=r[4] or IsBound(table[p]) then Error("nonfunctional endpoint"); fi;
        table[p]:=r{[3,4]};
    od;
    answer:=[];
    for g in goals do
        if not ForAny(g,t->t[3]<>t[4]) then Error("empty effect"); fi;
        seen:=[];
        for r in g do
            i:=address(r);
            if not valid(r) or IsBound(seen[i]) or not r[5] in [0,1] then Error("unbound goal"); fi;
            seen[i]:=true;
            if r[5]=0 then Add(answer,1);
            elif r[3]=r[4] then Add(answer,3*ACDecisionBit(IsBound(table[i])));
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

# Eligibility before merit. Only attributes that can affect a predicate
# enter the quotient. Do not merge tickets when reattaching the answer.
ACServiceFront := function(rows,policy)
    local fields,indices,priority,ready,active,subset,fresh,keep,
          admissible,extended,mask,candidates,best,k,
          mode,positions,retained,eligible,visual;
    if Length(policy)<>7 or not ForAll(policy,j->j in [0,1]) then Error("invalid service policy"); fi;
    if Length(Set(rows))<>Length(rows) or ForAny(rows,r->r[1]<0 or r[1]>=2^24)
    then Error("invalid service classes"); fi;
    fields:=List(rows,r->List([0..23],j->QuoInt(r[1],2^j) mod 2=1));
    if ForAny(fields,r->(r[4] and not r[3]) or (r[8] and not r[7]) or (r[12] and not r[11]))
    then Error("unjustified service attribute"); fi;
    indices:=[1..Length(rows)];
    subset:=function(domain,bit) return Filtered(domain,i->fields[i][bit]); end;
    priority:=subset(indices,1); ready:=subset(indices,2);
    if IsEmpty(priority) then Error("no available priority"); fi;
    if policy[1]=1 and not ForAny(priority,i->fields[i][6] or (fields[i][5] and not fields[i][7])) then
        for k in [8,9,10] do
            active:=subset(priority,k);
            if not IsEmpty(active) then return Concatenation([k+2,0,0],active); fi;
        od;
    fi;
    extended:=false; admissible:=indices; retained:=0;
    if policy[2]=1 and ForAny(indices,i->fields[i][3]) then
        fresh:=ForAny(ready,i->not fields[i][3]);
        keep:=function(i)
            local v;
            v:=fields[i];
            return not v[3] or v[5] or v[6] or v[13] or v[14] or v[15] or v[16] or v[17] or
                (v[11] and not (fresh and v[4] and v[12]));
        end;
        if not ForAll(priority,keep) then
            active:=Filtered(indices,keep);
            if ForAny(active,i->fields[i][1]) then admissible:=active;
            elif ForAny(active,i->fields[i][2]) then admissible:=active; extended:=true; fi;
            retained:=Length(indices)-Length(admissible);
        fi;
    fi;
    if extended then active:=subset(admissible,2); else active:=subset(admissible,1); fi;
    visual:=not IsEmpty(active) and ForAll(active,i->fields[i][18]);
    if visual then eligible:=subset(admissible,2); else eligible:=active; fi;
    if not ForAny(eligible,i->fields[i][5] or fields[i][6]) then
        # Reactivated question, learned role, common, repeated endpoint,
        # permutation, rebound slot, pulse, same-command guide, operator.
        positions:=[19,20,13,14,15,21,22,23,24];
        mask:=[1,policy[3],policy[4],1,policy[5],policy[6],policy[7],policy[7],1];
        for mode in [1..Length(positions)] do
            if mode>1 and policy[2]=0 then break; fi;
            if mask[mode]=0 then continue; fi;
            candidates:=subset(eligible,positions[mode]);
            if IsEmpty(candidates) then continue; fi;
            if mode=2 then
                best:=Maximum(List(candidates,i->rows[i]{[2..8]}));
                candidates:=Filtered(candidates,i->rows[i]{[2..8]}=best);
            fi;
            return Concatenation([mode,ACDecisionBit(extended or visual),retained],candidates);
        od;
    fi;
    return Concatenation([0,ACDecisionBit(extended),retained],active);
end;

# An exact preparation deadline competes with a coverage turn, first
# by complete command, then by the distinct tickets for that command.
ACDeadline := function(rows,coverage,remaining,turn)
    local due,actions,slot,cycle,questions,selected,ticket,mode,rotation;
    if not coverage in [0,1] or turn<0 or remaining<1 or
       ForAny(rows,r->r[4]<1 or not r[5] in [0,1] or r[6]<1 or r[6]>remaining)
    then Error("ineligible preparation"); fi;
    due:=Filtered(rows,r->r[5]=1 and r[6]=remaining);
    actions:=Set(List(due,r->r{[1..3]}));
    mode:=0; rotation:=-1; ticket:=0; slot:=0;
    if coverage=1 and not IsEmpty(actions) then
        rotation:=QuoInt(turn,2);
        mode:=1+turn mod 2;
        if mode=2 then
            slot:=1+rotation mod Length(actions);
            cycle:=QuoInt(rotation,Length(actions));
            selected:=Filtered(due,r->r{[1..3]}=actions[slot]);
            questions:=Set(List(selected,r->r[4]));
            ticket:=questions[1+cycle mod Length(questions)];
        fi;
    fi;
    return Concatenation([mode,rotation,slot,ticket],Flat(actions));
end;

# One flag word per distinct question profile. Multiplicity matters
# only for a pending reversible move, not for gaining an extra vote.
# 1 prior residual, 2 resumed, 3 history, 4 visual, 5 branch,
# 6 funded control, 7 any control/confirmation, 8 unmetered,
# 9 first metered recheck, 10 revision, 11 proved local opening,
# 12 operational, 13 history start. Last fields count ordered motion.
ACRound := function(rows)
    local fields,domain,has,fresh,marked,history,visual,branches,ready,free,
          stage,total,positions,committed,start,eligible;
    if Length(rows)<>Length(Set(rows)) then Error("repeated round class"); fi;
    if ForAny(rows,r->r[1]<0 or r[1]>=2^13 or Minimum(r{[2,3]})<0) then Error("bad round state"); fi;
    fields:=List(rows,r->List([0..12],j->QuoInt(r[1],2^j) mod 2=1));
    domain:=[1..Length(rows)];
    marked:=function(k) return Filtered(domain,i->fields[i][k]); end;
    has:=function(subset,k) return ForAny(subset,i->fields[i][k]); end;
    if ForAny(fields,r->(r[8] or r[9]) and not r[7]) then Error("unbound control priority"); fi;
    fresh:=not has(domain,1);
    history:=marked(3); visual:=marked(4); branches:=marked(5);
    ready:=Filtered(domain,i->fresh or ForAny([1,2,3,5,6],j->fields[i][j]));
    free:=function() return IsEmpty(history) and IsSubset(visual,branches); end;
    if free() and not has(ready,8) then
        UniteSet(branches,marked(9)); UniteSet(ready,marked(9));
    fi;
    if free() and not has(ready,7) then
        for stage in [2,3] do
            total:=Sum(rows,r->r[stage]);
            if total>0 then
                if total=1 then
                    positions:=Filtered(domain,i->rows[i][stage]=1);
                    UniteSet(branches,positions); UniteSet(ready,positions);
                fi;
                break;
            fi;
        od;
    fi;
    committed:=has(ready,7);
    if not committed then
        UniteSet(branches,marked(10)); UniteSet(ready,marked(10));
    fi;
    if not committed and IsEmpty(history) and IsEmpty(branches) then
        UniteSet(ready,marked(11));
    else
        SubtractSet(ready,marked(12));
        if IsEmpty(ready) then Error("lost protected supplier"); fi;
    fi;
    start:=[];
    if not committed and IsEmpty(history) then start:=marked(13); fi;
    eligible:=List(domain,i->ACDecisionBit(i in ready)+2*ACDecisionBit(i in branches)+4*ACDecisionBit(i in start));
    return Concatenation([ACDecisionBit(fresh),ACDecisionBit(committed)],eligible);
end;

# Choose a deterministic inclusion-minimal set of missed obligations.
# A source index refers to the first original leader in the class.
ACDutyWitness := function(rows)
    local ordered,chosen,row,key,restricted,index,payload;
    ordered:=ShallowCopy(rows);
    SortBy(ordered,r->[Length(r),r]);
    chosen:=[];
    for row in ordered do
        if IsEmpty(Intersection(chosen,row)) then AddSet(chosen,row[1]); fi;
    od;
    for key in Reversed(chosen) do
        restricted:=Difference(chosen,[key]);
        if ForAll(rows,r->not IsEmpty(Intersection(restricted,r))) then chosen:=restricted; fi;
    od;
    payload:=[Length(chosen)];
    for key in chosen do
        index:=PositionProperty(rows,r->Intersection(r,chosen)=[key]);
        if index=fail then Error("missing duty counterexample"); fi;
        Append(payload,[key,index]);
    od;
    return payload;
end;

# Only losses of already required duties are comparable. The non-joint
# protocol preserves each earlier tier whenever feasible. In joint mode
# no arbitrary content digest may break equal coverage.
ACDuties := function(tiers,missing,joint)
    local available,t,r,k,usable,ranked,eligible,best,loss,rest;
    if not joint in [0,1] or IsEmpty(tiers) or not ForAll(tiers,x->x in [1..6])
    then Error("missing duty tiers"); fi;
    available:=[1..Length(missing)];
    if ForAny(missing,v->Set(v)<>v or not IsSubset([1..Length(tiers)],v))
    then Error("unbound duty"); fi;
    usable:=Filtered(available,i->IsEmpty(missing[i]));
    if not IsEmpty(usable) then return Concatenation([0],usable); fi;
    if joint=0 then
        for k in [1..Length(tiers)] do
            rest:=Filtered(available,i->not k in missing[i]);
            if not IsEmpty(rest) then available:=rest; fi;
        od;
        return Concatenation([1],ACDutyWitness(missing),available);
    fi;
    ranked:=[];
    for r in missing do
        loss:=[0,0,0,0,0,0];
        for k in r do
            t:=tiers[k];
            loss[t]:=loss[t]+1;
            if t=5 then loss[4]:=loss[4]+1; fi;
        od;
        Add(ranked,loss);
    od;
    best:=Minimum(ranked);
    eligible:=Positions(ranked,best);
    return Concatenation([2],best,ACDutyWitness(missing),eligible);
end;

# A domain ID records equality only. Never use its ordinal as a value.
# goal, steps (-1 when unproved), science (-1 unresolved), guaranteed,
# conditional, read contract, census, worst survivors.
ACComparison := function(rows,policy)
    local goals,science,finite,trade,unit,keys,front,best,i,k,values;
    if not ForAll(policy,k->k in [0,1]) or ForAny(rows,r->
        r[1]<0 or r[2]< -1 or (r[1]=0 and r[2]<>-1) or r[3]< -1 or
        r[4]<0 or r[5]<r[4] or (r[3]>0 and r[6]<=0) or
        (r[3]<=0 and r{[4..8]}<>[0,0,0,0,0]))
        then Error("invalid comparison evidence"); fi;
    trade:=policy[1]=1; finite:=policy[2]=1;
    goals:=ForAll(rows,r->r[1]=rows[1][1] and r[2]>=0);
    science:=ForAll(rows,r->r[3]=rows[1][3] and r[3]>0);
    if finite and science and ForAny(rows,r->r[7]<1 or r[8]<1 or
        r[8]+r[4]<>r[7] or r[5]>=r[7] or r[7]<>rows[1][7])
    then Error("inconsistent finite bound"); fi;
    if goals and (finite or not (trade and science)) then
        unit:=2; values:=List(rows,r->-r[2]);
    elif finite and ForAny(rows,r->r[1]<>0) then
        return [1];
    elif goals and trade and science then
        # Strict improvement in one coordinate is required. Identical
        # Pareto points all keep their independently served tickets.
        keys:=List(rows,r->[r[2],-r[4]]);
        front:=[]; best:=fail;
        for k in Set(keys) do
            if best=fail or k[2]<best then Add(front,k); best:=k[2]; fi;
        od;
        values:=[];
        for k in keys do
            i:=PositionSorted(front,k);
            if i<=Length(front) and front[i]=k
            then Add(values,1); else Add(values,0); fi;
        od;
        unit:=4;
    elif science and ForAny(rows,r->r[4]>0) then
        if finite then unit:=3; values:=List(rows,r->-r[8]/r[7]);
        else unit:=5; values:=List(rows,r->r[4]); fi;
    elif science and ForAll(rows,r->r[6]=rows[1][6]) then
        unit:=6; values:=List(rows,r->r[5]);
    elif ForAny(rows,r->r[1]<>0 or r[3]<>0) then return [1];
    else return [0]; fi;
    return Concatenation([unit],List(values,NumeratorRat),List(values,DenominatorRat));
end;

# Proof conservation over *all* comparable leaders, in the original
# command order after the vote. Unbound, experimental or shorter-horizon
# roots cannot gain a new authorization from a preservation request.
ACPreservationScope := function(rows,remaining,compare)
    local base,tied;
    if not compare in [0,1] or ForAny(rows,r->r[1]<0 or r[2]< -1 or r[4]<0 or
        not ForAll(r{[3,5,6,7]},x->x in [0,1])) then Error("invalid proof scope"); fi;
    base:=rows[1];
    if base[1]=0 or base[2]>=remaining or ForAny(rows,
        r->r[1]<>base[1] or r[2]<0 or r[3]=1) then return [0]; fi;
    tied:=Filtered([1..Length(rows)],i->rows[i][2]=base[2] and rows[i][4]=base[4]
        and rows[i]{[5..7]}=[1,1,1]);
    if not 1 in tied or Length(tied)<1+compare then return [0]; fi;
    return Concatenation([Length(tied)],tied);
end;

# Each column retains its requirement identity. Equal legal menus in
# distinct reachable states can share their intersection, not the states.
ACPreservation := function(menus,asks,compare)
    local universal,i,needs,missing,keep,r,unavailable;
    if not compare in [0,1] or ForAny(menus,m->IsEmpty(m) or
        ForAny(m,mask->mask<0 or mask>255)) then Error("invalid legal menu"); fi;
    universal:=List(menus,m->Filtered([0..7],a->ForAll(m,mask->QuoInt(mask,2^a) mod 2=1)));
    for i in [1..Length(asks)] do
        needs:=asks[i];
        if ForAny(needs,a->a<0 or a>7) then Error("invalid public command"); fi;
        missing:=List(universal,m->Filtered([1..Length(needs)],j->not needs[j] in m));
        keep:=Position(missing,[]);
        if keep<>fail or compare=0 then
            if keep=fail then keep:=0; fi;
            unavailable:=[i,keep];
            for r in missing do Add(unavailable,Length(r)); Append(unavailable,r); od;
            return unavailable;
        fi;
    od;
    return [0];
end;

# Preserve the exact tie, then discharge one of the three independently
# evidenced postconditions. Command coordinates are represented by slots in
# that tie. A matched peer outside it is never a substitute.
ACTiedProbes := function(rows,visits,allow)
    local n,base,known,i,r,improved,test,winner,best;
    n:=Length(rows); base:=rows[1];
    if not allow in [0,1] or ForAny(rows,r->not r[1] in [0..2] or not r[2] in [0..2]
        or r[3]<0 or r[4]<0 or r[4]>n or r[5]<0)
        or ForAny(visits,g->ForAny(g,v->v[1]<1 or not v[2] in [0,1]))
    then Error("invalid probe tie"); fi;
    if n<2 then return [0]; fi;
    if ForAll(rows,r->r[1]=1) and ForAny(visits[1],v->v[2]=1) then
        known:=[];
        for r in visits[1] do known[r[1]]:=r[2]; od;
        for i in [2..n] do
            test:=visits[i];
            if Length(test)=Number(known) and ForAll(test,v->IsBound(known[v[1]]) and v[2]<=known[v[1]]) then
                improved:=List(Filtered(test,v->v[2]<known[v[1]]),First);
                if not IsEmpty(improved) then return Concatenation([1,i],improved); fi;
            fi;
        od;
    fi;
    if allow=0 or base[1]<>2 then return [0]; fi;
    if base[2]=1 then
        for i in [2..n] do
            r:=rows[i];
            if r[1]=2 and r[2]=2 and r[3]=base[3] and r[4]>0 and rows[r[4]][1]=2
            then return [2,i,r[4]]; fi;
        od;
    fi;
    if base[5]>0 then
        best:=Maximum(0,base[6]); winner:=1;
        for i in [2..n] do
            r:=rows[i];
            if r[1]=2 and r[5]=base[5] and r[6]>best then winner:=i; best:=r[6]; fi;
        od;
        if winner>1 then return [3,winner]; fi;
    fi;
    return [0];
end;

ReadPackage("ActionCognition","gap/Transactions.gi");

# A common prefix (click, intervention, visit count) is paid once. Remove
# known-history rows only in the history arms. Equal keys retain the first
# occurrence, even when two sources have the same complete command.
ACInformationOrders := function(rows)
    local restricted,field,best,history,winners;
    if IsEmpty(rows) or ForAny(rows,r->Length(r)<>6 or
        ForAny(r{[1,2,4]},b->not b in [0,1]) or r[3]<0 or r[5]<1 or r[6]<1)
    then Error("unbound indirect priority"); fi;
    restricted:=[1..Length(rows)];
    for field in [1..3] do
        best:=Minimum(List(restricted,i->rows[i][field]));
        restricted:=Filtered(restricted,i->rows[i][field]=best);
    od;
    history:=Filtered(restricted,i->rows[i][4]=0);
    winners:=function(eligible)
        return [Minimum(List(eligible,i->[rows[i][6],i]))[2],
                Minimum(List(eligible,i->[rows[i][5],rows[i][6],i]))[3]];
    end;
    best:=winners(restricted);
    if IsEmpty(history) or Length(history)=Length(restricted) then return Concatenation(best,best); fi;
    return Concatenation(best,winners(history));
end;

# Earlier ambiguous observations constrain the common image but cannot
# confirm a refined readout. Only the first two independent origins can pay.
ACRoleReview := function(rows,labels)
    local i,r,p,answers,common,seen,start,parents,allowed,groups,witnesses,status;
    p:=0; answers:=[];
    for r in rows do
        if not r[1] in [0,1] or not r[2] in [0,1] or Minimum(r[3],r[4])<0
            or p+r[4]>Length(labels) then Error("invalid role evidence"); fi;
        Add(answers,labels{[p+1..p+r[4]]});
        p:=p+r[4];
        if Length(Set(Last(answers)))<>r[4] then Error("repeated role origin"); fi;
    od;
    if p<>Length(labels) or ForAny(labels,x->x<1) then Error("detached role origin"); fi;
    common:=Intersection(answers);
    if IsEmpty(common) then
        if IsEmpty(labels) then return [1,0,0,0]; fi;
        return Concatenation([2,0,0,0],Set(labels));
    fi;
    seen:=Filtered(answers[1],x->x in common);
    start:=PositionProperty(rows,r->r[1]=1);
    if start=fail then start:=1; fi;
    parents:=Set([1..start-1],i->rows[i][3]);
    allowed:=Filtered([start..Length(rows)],i->not rows[i][3] in parents);
    groups:=[]; witnesses:=[0,0]; status:=3;
    if Length(common)=1 and not IsEmpty(allowed) and ForAll(allowed,i->rows[i][2]=1) then
        status:=4;
        for i in allowed do
            if rows[i][3]<>0 and not rows[i][3] in groups then
                Add(groups,rows[i][3]); witnesses[Length(groups)]:=i;
                if Length(groups)=2 then break; fi;
            fi;
        od;
    fi;
    return Concatenation([status,ACDecisionBit(Length(groups)=2)],witnesses,seen);
end;

# Pay for one new pixel that minimizes the largest remaining fibre. If
# every test predicts motion for all origins, retain a stationary case.
ACRoleReadout := function(sites,n)
    local stationary,total,winner;
    if n<1 or IsEmpty(sites) or ForAny(sites,r->r[3]<1 or r[3]>n or Minimum(r[1],r[2])<0)
        then Error("invalid role readout"); fi;
    stationary:=ACDecisionBit(ForAll(sites,r->r[3]=n));
    total:=n+stationary;
    winner:=Minimum(List([1..Length(sites)],i->[Maximum(sites[i][3],total-sites[i][3]),sites[i]{[1,2]},i]));
    return [winner[3],stationary,winner[1]];
end;

# Selected protocols, passive tests, predictive confidence and pending
# actions have independent obligations even on the same receipt.
ACHistoryFeedback := function(kind,rows)
    local reply,row,applied,matched,code;
    reply:=[];
    for row in rows do
        if ForAny(row{[1..4]},b->not b in [0,1]) or
            not row[5] in [0..1+ACDecisionBit(kind=1)] then Error("invalid history facts"); fi;
        if kind=1 then
            applied:=row[1]=1 and row[2]=1 and row[3]=1;
            if row[5]=2 then code:=1;
            elif not applied then code:=2+ACDecisionBit(row[2]=1);
            elif row[4]=1 then code:=4;
            elif row[5]=1 then code:=1;
            else code:=5; fi;
            Append(reply,[code,ACDecisionBit(applied)]);
        elif kind=2 then
            matched:=row[3]=1 and row[4]=1;
            if row[1]=0 or row[2]=0 then code:=1;
            elif row[5]=0 then code:=2;
            elif matched then code:=3;
            else code:=4; fi;
            Append(reply,[code,ACDecisionBit(matched and code<>1)]);
        elif kind=3 then
            if row[1]=0 then code:=1;
            elif row[2]=1 then code:=2;
            else code:=3; fi;
            Add(reply,code);
            if row[3]=0 then code:=1;
            elif row[4]=0 then code:=2;
            elif row[5]=1 then code:=3;
            else code:=4; fi;
            Add(reply,code);
        elif kind=4 then
            if row[3]=1 then Add(reply,2);
            elif row[2]=1 or row[1]=0 then Add(reply,0);
            else Add(reply,1); fi;
        else Error("unknown history review"); fi;
    od;
    return reply;
end;

# The widest current test predicts the next repeated computation. Ties
# retain observation order. Multiple incompatible values on a common
# (command, cell) invalidate *all* writers of that cell, even early ones.
ACProjectionReview := function(widths,n,rows)
    local group,values,r;
    if Minimum(widths)<1 then Error("empty projection"); fi;
    group:=0; values:=[];
    for r in rows do
        if r[1]<1 or r[1]>Length(rows) or not r[2] in [1..n] or not r[3] in [0..255] then
            Error("unbound projection output");
        fi;
        if r[1]<>group then
            if r[1]<>group+1 then Error("out of order projection"); fi;
            group:=r[1]; Add(values,r[3]);
        elif values[group]<>r[3] then values[group]:=fail;
        fi;
    od;
    # Return the offending member groups, not a prefiltered proposal set.
    return Concatenation([Position(widths,Maximum(widths))],Positions(values,fail));
end;

# Complete support for the signed offer. The last two columns encode
# the rebound class (-1 denotes change) and equality to the chosen action.
ACRoleWitnesses := function(group,action,rows)
    local positive,negative,last,r;
    if group<1 or not action in [1..6] then Error("unbound response"); fi;
    positive:=[]; negative:=[]; last:=0;
    for r in rows do
        if r[1]<=last or r[2]<1 or not r[3] in [1..6] or r[4]<-1 or not r[5] in [0,1] then
            Error("invalid witness row");
        fi;
        last:=r[1];
        if r[4]=-1 then
            if r[2]=group and r[3]=action then Add(positive,last); fi;
        elif r[4]=r[2] and r[5]=0 then
            Add(negative,last);
        fi;
    od;
    return Concatenation([Length(positive)],positive,negative);
end;

# Compare only residuals from the current construction window. Tied,
# missing and incomparable neighbours are barriers. Repeated references
# give no additional evidence for promotion.
ACWindowOrder := function(rows)
    local info, moves, order, row, p, i, j, a, b, left, right;
    info:=[]; moves:=[];
    for row in rows do
        p:=row[1];
        if p[1]<1 or p[2]<1 or p[3]>1 or p[4]>1 or
                Length(row[2])<>p[5] or Length(row[3])<>p[6] or
                ForAny(row[2],x->x<1) or ForAny(row[3],x->x<1) then
            Error("invalid window evidence");
        fi;
        Add(info,rec(domain:=p{[1,2]}, ready:=p[3]=1 and p[4]=0 and p[5]>0 and p[6]>0,
                     witnesses:=Length(Set(row[2])), residuals:=Set(row[3])));
    od;
    order:=[1..Length(info)];
    for i in [2..Length(info)] do
        j:=i;
        while j>1 do
            a:=order[j-1]; b:=order[j];
            left:=info[a]; right:=info[b];
            if not left.ready or not right.ready or left.domain<>right.domain
               or right.witnesses<=left.witnesses or not IsSubset(right.residuals,left.residuals)
               then break; fi;
            order[j-1]:=b; order[j]:=a;
            Add(moves,a); Add(moves,b);
            j:=j-1;
        od;
    od;
    return Concatenation(order,moves);
end;

# Each signed requirement names the input fact to add or retire. Keep the
# first obstruction in declared dependency order, including a negative
# requirement when a conflicting cursor is still live.
ACUnsatisfied := function(facts,guard)
    local key;
    for key in guard do
        if facts[AbsInt(key)]<>ACDecisionBit(key>0) then return key; fi;
    od;
    return 0;
end;

# Every row carries the command, the conflict count and four lists of edit
# identifiers (forecast, confirmed, controllable, tested). Equal edit ids
# share storage only. Unobserved alternatives supply no negative evidence.
ACAdjacentDecision := function(rows,images,observed,previous,anchor,empty,enabled,held)
    local owners,claim,n,domain,r,i,k,c,targets,scores,chosen,reversed,base,known,sites,
          opposed,prior,goal,winner,best,score,mode,restores,d,retained,reason;
    # Multiple readings can witness the same target. Keep their original
    # incidence for the test, but a target itself may be counted only once.
    n:=Length(rows);
    if n=0 or not empty in [0,1] or not enabled in [0,1] or not anchor[1] in [0..7]
       or Length(Set(images))<>Length(images) then Error("invalid adjacent decision"); fi;
    domain:=[1..Length(images)];
    owners:=[];
    claim:=function(id,command)
        if not IsBound(owners[id]) then owners[id]:=command;
        elif owners[id]<>command then owners[id]:=fail; fi;
    end;
    for r in rows do
        if not r[1][1] in [1..7] or r[2]<0 or not IsSubset(domain,r[3])
           or not IsSubset(r[3],r[4]) or not IsSubset(r[3],r[5]) or not IsSubset(r[5],r[6])
           or ForAny(r{[4,5]},x->Length(Set(x))<>Length(x)) then Error("unbound effect"); fi;
        for k in r[3] do claim(k,r[1]); od;
    od;
    for r in observed do
        if not r[1] in domain or not r[2] in [1..7] then Error("unbound observation"); fi;
        claim(r[1],r{[2..4]});
    od;
    targets:=List(rows,r->Filtered(r[4],k->owners[k]=r[1]));
    scores:=List([1..n],i->[Length(targets[i]),Length(rows[i][4]),-rows[i][2]]);
    chosen:=1;
    if Maximum(scores)[1]>0 then chosen:=Position(scores,Maximum(scores)); fi;
    base:=Concatenation([chosen,0,0],Concatenation(scores));
    if not IsEmpty(targets[chosen]) or n=1 or anchor[1]=0 then
        return Concatenation(base,targets[chosen]);
    fi;
    # The reverse target is a whole concrete transition, not a colour.
    reversed:=Set(List(previous,x->x{[1,2,4,3]}));
    known:=Set(List(rows[1][3],k->images[k]{[1,2,4]}));
    sites:=Set(List(known,x->x{[1,2]}));
    held:=Set(held);
    opposed:=function(k)
        local edit,site;
        edit:=images[k]; site:=edit{[1,2]};
        if empty=1 or enabled=1 or site in held then return true; fi;
        if not site in sites then return false; fi;
        if Length(known)=Length(sites) then return not edit{[1,2,4]} in known; fi;
        return ForAny(known,x->x{[1,2]}=site and x[3]<>edit[4]);
    end;
    best:=fail; prior:=fail; winner:=0; retained:=[];
    for i in [1..n] do
        r:=rows[i]; c:=r[1];
        goal:=Filtered(r[5],k->owners[k]=c);
        if IsEmpty(goal) then continue; fi;
        restores:=Filtered(goal,k->images[k] in reversed);
        if not IsEmpty(restores) then goal:=restores; fi;
        d:=0;
        if anchor[1]=6 and ForAny(r[6],k->k in goal) then
            d:=AbsInt(c[2]-anchor[2])+AbsInt(c[3]-anchor[3]);
        fi;
        score:=[ACDecisionBit(not IsEmpty(restores)),ACDecisionBit(i<>1 and ForAll(goal,opposed)),
                ACDecisionBit(d>0),-d,ACDecisionBit(i=1)];
        if best=fail or best<score then
            best:=score; winner:=i; retained:=goal;
        fi;
        # Re-evaluate without the distinction using the same observations.
        mode:=score{[1,2,5]};
        if prior=fail or prior<mode then prior:=mode; reason:=i; fi;
    od;
    if winner<=1 then return base; fi;
    base[1]:=winner; base[2]:=1+best[2]; base[3]:=reason;
    return Concatenation(base,retained);
end;

# The caller sends the entire menu, raw cursor presence and installed
# capabilities. GAP decides when to open each task. A confirmation can
# protect a click without suppressing discovery of competing objects.
ACPublicTasks := function(menu,facts)
    local input,open,click,pulse,requirements;
    if IsEmpty(menu) or Length(Set(menu))<>Length(menu) or not IsSubset([1..7],menu)
       or Length(facts)<>16 or not IsSubset([0,1],facts) then Error("invalid public task prefix"); fi;
    input:=Concatenation(facts,[ACDecisionBit(6 in menu),ACDecisionBit(ForAny(menu,a->a<=5))]);
    open:=[-1,-3,-4,-5];
    click:=[2,-1,17];
    pulse:=Concatenation(click,[9]);
    requirements:=[open,click,[2,-1,-17,18,8,9,10],[7],Concatenation(click,[11]),
        pulse,Concatenation(pulse,[10]),Concatenation(open,[-6,7,17]),
        [12],[13],[14],[15],[15,16]];
    return List(requirements,r->ACUnsatisfied(input,r));
end;

# Only an outstanding request with a currently matching binding can
# select a computation. The first blocked port is its future wake condition.
# No authority, success or elapsed benefit is granted by this decision.
ACWindowDemand := function(rows)
    local selected, blocked, p, i, missing;
    selected:=0; blocked:=[];
    for i in [1..Length(rows)] do
        p:=rows[i];
        if not Length(p) in [2,4,6] or ForAny(p,x->not x in [0,1]) then Error("invalid demand"); fi;
        missing:=ACUnsatisfied(p,[1..Length(p)]);
        if missing<>0 then
            Add(blocked,missing);
        elif selected=0 then
            selected:=i; Add(blocked,0);
        else
            Add(blocked,7);
        fi;
    od;
    return Concatenation([selected],blocked);
end;

# History may displace the current group only for a different intervention
# with no confirmed prior occurrence. Keep the complete public command.
ACWindowReview := function(row)
    if not row[1] in [0,1] or not row[8] in [0,1] then Error("invalid review guard"); fi;
    if row[1]=0 then return [1]; fi;
    if row{[2..4]}=row{[5..7]} then return [2]; fi;
    if row[8]=1 then return [3]; fi;
    return [0];
end;

# Return both the selected position and its disposition. A stale catalog
# can never consume the scheduling right of a newer construction.
ACConstructionSlice := function(n,request)
    if request[1]<0 or request[1]>n or not request[2] in [0,1] then Error("invalid construction queue"); fi;
    if request[1]=0 or request[2]=0 then return [1,1]; fi;
    if request[1]=1 then return [1,2]; fi;
    return [request[1],3];
end;

# An ordered image with a section at the first occurrence. The original
# source lists remain intact, including overlap between mandatory and
# optional readers. Integer sites are row-major public offsets starting at 0.
ACFirstSites := function(size, sites)
    local seen, result, p;
    seen:=BlistList([1..size],[]);
    result:=[];
    for p in sites do
        if not seen[p+1] then
            seen[p+1]:=true;
            Add(result,p);
        fi;
    od;
    return result;
end;

# Reconstruct each connected colour class from the original public image.
# Neither a component priority nor a probe supplied by the host is needed.
ACFrameSections := function(h,w,frame,probe)
    local size, owner, sections, start, id, colour, frontier, at, p, x, y, q,
          left, top, right, bottom, shape, point, middle, band, r, sizeX, sizeY,
          outlines, enclosed, hinted, i, j, targets, ordered, site, offsets;
    size:=h*w;
    if Length(frame)<>size or Minimum(frame)<0 or Maximum(frame)>255 then
        Error("invalid public image");
    fi;
    owner:=ListWithIdenticalEntries(size,0);
    sections:=[];
    for start in [0..size-1] do
        if owner[start+1]<>0 then continue; fi;
        id:=Length(sections)+1;
        colour:=frame[start+1];
        frontier:=[start]; at:=1; owner[start+1]:=id;
        left:=w; top:=h; right:=0; bottom:=0; shape:=[];
        while at<=Length(frontier) do
            p:=frontier[at]; at:=at+1;
            x:=p mod w; y:=QuoInt(p,w);
            left:=Minimum(left,x); top:=Minimum(top,y);
            right:=Maximum(right,x); bottom:=Maximum(bottom,y);
            Add(shape,[x,y]);
            for q in [p-1,p+1,p-w,p+w] do
                if q>=0 and q<size and owner[q+1]=0 and frame[q+1]=colour and
                    (q mod w=x or QuoInt(q,w)=y) then
                    owner[q+1]:=id; Add(frontier,q);
                fi;
            od;
        od;
        Sort(shape);
        if probe=1 then
            point:=Minimum(List(shape,a->[(2*a[1]-left-right)^2+(2*a[2]-top-bottom)^2,a[1],a[2]]));
            site:=point[2]+point[3]*w;
        else
            site:=shape[1][1]+shape[1][2]*w;
        fi;
        middle:=QuoInt(left+right,2);
        sizeX:=right-left+1; sizeY:=bottom-top+1;
        band:=0;
        if Minimum(sizeX,sizeY)>2 then
            while top+band<=bottom and owner[1+(top+band)*w+middle]=id do band:=band+1; od;
            if 2*band>=Minimum(sizeX,sizeY) or Length(shape)<>sizeX*sizeY-(sizeX-2*band)*(sizeY-2*band)
               or ForAny(shape,a->Minimum(a[1]-left,right-a[1],a[2]-top,bottom-a[2])>=band) then
                band:=0;
            fi;
        fi;
        offsets:=List(shape,a->(a[1]-left)*h+a[2]-top);
        Add(sections,rec(key:=[Length(shape),left,top,id], offsets:=offsets, site:=site,
            left:=left,top:=top,right:=right,bottom:=bottom,band:=band));
    od;
    SortBy(sections,a->a.key);
    outlines:=[];
    enclosed:=BlistList([1..Length(sections)],[]);
    targets:=[];
    for i in [1..Length(sections)] do
        r:=sections[i]; band:=r.band;
        if band=0 then continue; fi;
        for j in [1..Length(sections)] do
            q:=sections[j];
            if r.left+band<=q.left and q.right<=r.right-band and
               r.top+band<=q.top and q.bottom<=r.bottom-band then
                Append(outlines,[i,j]);
                enclosed[j]:=true;
                Add(targets,q.offsets);
            fi;
        od;
    od;
    hinted:=Set(targets);
    ordered:=[1..Length(sections)];
    SortBy(ordered,i->[ACDecisionBit(enclosed[i]),ACDecisionBit(not sections[i].offsets in hinted),i]);
    return rec(count:=Length(sections),outlines:=outlines,visible:=List(ordered,i->sections[i].site));
end;

# The outer request retains all active and observation-only occurrences.
# An observed copy is superseded by its published key. Its executable
# condition is checked separately, even on reloaded or changed bindings.
# A subsequent request on a concrete command asks which proof computations
# are still needed. Blockers are collected before any source is emitted.
ACPublicSources := function(command,rows,compose)
    local current,answer,r,parents,resources,flags,truth,rejected,blocked,code;
    if IsEmpty(rows) or not compose in [0,1] then Error("empty source request"); fi;
    if command=0 then
        current:=[];
        for r in rows do
            if Length(r)<>3 or r[1]<1 or r[2]<0 or r[3]<1 then Error("bad public condition"); fi;
            if r[2]=0 then Add(current,r[3]); fi;
        od;
        current:=Set(current); answer:=[];
        for r in rows do
            if r[2] in current then Add(answer,-1);
            elif r[3] in current then Add(answer,1);
            else Add(answer,0); fi;
        od;
        return answer;
    fi;
    if not command in [1..7] then Error("invalid source command"); fi;
    parents:=[]; resources:=[]; rejected:=0; blocked:=0;
    for r in rows do
        if Length(r)<>8 or r[1]<1 or r[2]<0 or not r[3] in [-1,0,1] or
           not r[4] in [0,1] or not r[5] in [0..3] or not r[6] in [0,1] or
           r[7]<0 or r[8]<0 then Error("bad public source"); fi;
        if r[3]=-1 then rejected:=1; fi;
        if r[5]=1 then Add(parents,r[1]); fi;
        if compose=1 and r[6]=1 and r[5]<>0 and r[7]<>0 then
            Add(resources,r[7]); blocked:=1;
        fi;
    od;
    parents:=Set(parents); resources:=Set(resources);
    flags:=[rejected,blocked];
    for r in rows do
        truth:=r[3];
        if truth=-1 then code:=-1;
        elif truth=0 then code:=0;
        elif r[4]=0 then code:=-2;
        elif r[2] in parents then code:=-3;
        elif r[8] in resources then code:=-4;
        else code:=1; fi;
        Add(flags,code);
    od;
    return flags;
end;

# Compare each required domain against the retained proof ports of
# that occurrence. Two occurrences can never complete one another.
ACProofPorts := function(n,rows)
    local required,proved,r,s,i;
    if n<1 then Error("missing source occurrence"); fi;
    required:=List([1..n],i->[]); proved:=List([1..n],i->[]);
    for r in rows do
        if Length(r)<>3 or not r[1] in [1..n] or r[2]<1 or not r[3] in [0,1] then
            Error("unbound proof port");
        fi;
        if r[3]=0 then s:=required[r[1]]; else s:=proved[r[1]]; fi;
        if r[2] in s then Error("duplicate proof port"); fi;
        Add(s,r[2]);
    od;
    return List([1..n],i->ACDecisionBit(ACOrderWithin(Set(required[i]),Set(proved[i]),0)));
end;

# Projection of the public action's competing effects. A position is one
# required observation. Its source remains the original offer/forecast,
# irrespective of other sources reporting the same value. An abstaining
# sufficient claim imposes no condition. A missing total claim leaves a
# gap, which can coexist with a contradiction in the same section.
ACPublicSupport := function(versions,width,groups,positive,claims,compose)
    local n,domains,observed,facts,sizes,r,i,j,x,allowed,sections,order,winner;
    n:=Length(versions);
    if n<1 or width<0 or groups<0 or not compose in [0,1] or
       not ForAll(versions,v->not IsEmpty(v) and Minimum(v)>=0 and Maximum(v)<256) then
        Error("invalid public support domain");
    fi;
    domains:=List(versions,v->[]);
    observed:=List([1..width],c->[]);
    facts:=List([1..width],c->[]); sizes:=List([1..width],c->0);
    for r in positive do
        i:=r[1]; j:=r[2]; x:=r[3];
        if not i in [1..n] or not j in [1..width] or x<1 or j in domains[i] then
            Error("invalid public effect support");
        fi;
        Add(domains[i],j); AddSet(observed[j],x);
        sizes[j]:=sizes[j]+1;
        Add(facts[j],[sizes[j],[x],[i]]);
    od;
    if ForAny(observed,IsEmpty) then Error("channel without public support"); fi;
    for r in claims do
        i:=r[1]; j:=r[2]; x:=r[3];
        if not i in [1..groups] or not j in [1..width] or x<0 or
           not r[4] in [-1,0,1] or not r[5] in [0,1] then Error("invalid public claim"); fi;
        if r[4]=-1 and r[5]=0 then continue; fi;
        sizes[j]:=sizes[j]+1;
        if r[4]=-1 then continue; fi;
        # Code zero is outside every observed value fibre. It witnesses
        # an empty admissible set even when there is only one prior value.
        if x=0 or r[4]=1 then allowed:=[x];
        else
            allowed:=Difference(observed[j],[x]);
            if IsEmpty(allowed) then allowed:=[0]; fi;
        fi;
        Add(facts[j],[sizes[j],allowed,[n+i]]);
    od;
    sections:=List([1..width],j->ACLocalSections(sizes[j],facts[j]).code);
    order:=[1..n];
    SortBy(order,i->[-Length(domains[i]),versions[i],i]);
    winner:=0;
    if compose=0 or ForAll(sections,x->x>0) then
        for i in order do
            if ForAll(domains[i],j->sections[j]>0) then winner:=i; break; fi;
        od;
    fi;
    return Concatenation([winner],order,sections,
        [ACDecisionBit(winner<>0 and ACOrderWithin([1..width],Set(domains[winner]),0))]);
end;

# Restrict a labelled family to the observed cell before testing repeated
# support. Segment membership proves independence, never separation.
# Column counts are present only for a request for an untried alternative.
ACObservedRestriction := function(header,rows,current,counts)
    local mask,now,fields,selected,labels,segments,separate,mode,choice;
    mask:=header[3]; now:=header[4];
    if not mask in [0..127] or now<1 or IsEmpty(rows) or
       ForAny(rows,r->r[1]<1 or r[2]<1 or r[2]>now) or
       ForAny(counts,c->c<0) or (not IsEmpty(counts) and counts[1]<>Length(rows)) then
        Error("invalid observed restriction");
    fi;
    fields:=Filtered([1..7],i->QuoInt(mask,2^(i-1)) mod 2=1);
    selected:=[1..Length(rows)];
    if not IsEmpty(fields) then
        selected:=Filtered(selected,i->ForAll(fields,j->rows[i][j+2]=current[j]));
    fi;
    labels:=Set(selected,i->rows[i][1]);
    segments:=Set(selected,i->rows[i][2]);
    separate:=not IsEmpty(selected) and not now in segments;
    if IsEmpty(labels) then mode:=1;
    elif Length(labels)>1 then mode:=2;
    elif Length(segments)>1 then mode:=4;
    else mode:=3; fi;
    choice:=0;
    if mode=4 and separate and mask=0 and 0 in counts then
        choice:=Position(counts,0);
    fi;
    return Concatenation([mode,ACDecisionBit(separate),choice],selected);
end;

# Restrict the already ordered population before any adjacent program is
# expanded. A nonzero reason is the first missing signed guard. Index 1
# remains the incumbent even when no alternative may take this route.
ACRankedAlternatives := function(menu,header,rows)
    local width,codes,i,r,span,guard,retained;
    width:=header[7];
    if header[1]<>-2 or header[2]<>Length(rows) or IsEmpty(rows) or width<1 or
       not IsSubset([0,1],header{[3,4]}) or header{[5,6]}<>[0,1] or
       Length(Set(menu))<>Length(menu) or not IsSubset([1..7],menu) or
       Set(menu)<>Set(List(rows,r->r[1])) then Error("unbound public alternatives"); fi;
    codes:=[];
    for i in [1..Length(rows)] do
        r:=rows[i];
        if Length(r)<>width+5 or not IsSubset([0,1],r{[2..4]}) or
           not r[5] in [1..width] or ForAny(r{[6+r[5]..5+width]},v->v<>0) then
            Error("invalid ranked alternative");
        fi;
        span:=[5..5+width];
        guard:=[header[3],header[4],ACDecisionBit(i=1 or codes[1]=0),
                ACDecisionBit(r{span}=rows[1]{span}),ACDecisionBit(r[1]<>7),r[2],r[3],r[4]];
        Add(codes,ACUnsatisfied(guard,[-1,-2,3,4,5,-6,-7,-8]));
    od;
    retained:=Filtered([1..Length(rows)],i->i=1 or codes[i]=0);
    return Concatenation([Length(retained)],retained,codes);
end;

# Each row retains its own public source index, including commands with
# identical evidence. Resolve exploration, contention and follow-up in the
# same transaction as the stable order. Insertions retain earlier verdicts.
ACPublicRanking := function(menu,header,rows)
    local compose,clicked,lastClick,order,i,r,priority,reason,chosen,result;
    if Length(header)<>7 or not header[1] in [-1,-2] or header[2]<>Length(rows)
       or not ForAll(header{[3..5]},b->b in [0,1]) or header[5]>header[4]
       or header{[6,7]}<>[0,0] or IsEmpty(rows) or IsEmpty(menu)
       or Length(Set(menu))<>Length(menu) or not ForAll(menu,id->id in [1..7])
       or Set(menu)<>Set(List(rows,r->r[1])) then Error("invalid public ranking"); fi;
    compose:=header[3]=1; clicked:=header[4]=1; lastClick:=header[5]=1;
    order:=[];
    for i in [1..Length(rows)] do
        r:=rows[i]; reason:=0;
        if r[2]<0 then Error("negative trial count"); fi;
        if header[1]=-2 then
            if Length(r)<>3 or not r[3] in [0..5] or header{[3..5]}<>[0,0,0] then
                Error("invalid public rank insertion");
            fi;
            priority:=r[3];
        else
            if Length(r)<>7 or not ForAll(r{[3..7]},b->b in [0,1]) or
               (r[3]=1 and r[5]=1) or ((r[3]=0 or compose) and r[6]=1) or
               (r[3]=0 and r[7]=1) then Error("invalid public decision evidence"); fi;
            chosen:=r[3]=1;
            if chosen then
                priority:=1;
                if not compose and r[6]=1 then priority:=0; reason:=2;
                elif not compose and r[7]=1 and not clicked then priority:=0; reason:=3; fi;
            else
                if r[4]=1 then priority:=4; else priority:=3; fi;
                if r[5]=1 then
                    reason:=1;
                    if r[2]=0 then priority:=2; fi;
                fi;
                if r[1]=6 and lastClick then priority:=priority+1; fi;
            fi;
        fi;
        Add(order,[priority,r[2],i,reason]);
    od;
    Sort(order); result:=[];
    for r in order do Append(result,[r[3],r[1],r[4]]); od;
    return result;
end;

ACPublicDomain := function(menu,parameters,frame,required,programs,objects)
    local h,w,limit,probe,size,sections,visible,protected,introduced,prior,
          priority,eligible,spare,p,selected,dropped,commands,a,answer,row;
    h:=parameters[1]; w:=parameters[2]; limit:=parameters[3]; probe:=parameters[4];
    size:=h*w;
    if Minimum(h,w)<1 or limit<0 or not probe in [0,1] or Length(Set(menu))<>Length(menu)
       or ForAny(menu,x->not x in [1..7]) or ForAny([required,programs,objects],r->ForAny(r,x->x<0 or x>=size)) then
        Error("invalid public domain");
    fi;
    if not 6 in menu then
        if not IsEmpty(frame) or not IsEmpty(required) or not IsEmpty(programs) or not IsEmpty(objects) then
            Error("unlicensed point sources");
        fi;
        return List(menu,x->-x);
    fi;
    sections:=ACFrameSections(h,w,frame,probe);
    visible:=sections.visible;
    protected:=ACFirstSites(size,Concatenation(required,programs));
    introduced:=ACFirstSites(size,objects);
    prior:=ACFirstSites(size,Concatenation(visible{[1..Minimum(limit,Length(visible))]},protected));
    priority:=ACFirstSites(size,Concatenation(introduced,visible));
    eligible:=BlistList([1..size],List(protected,x->x+1));
    spare:=Maximum(0,limit-Length(protected));
    for p in priority do
        if spare=0 then break; fi;
        if not eligible[p+1] then eligible[p+1]:=true; spare:=spare-1; fi;
    od;
    selected:=Filtered(ACFirstSites(size,Concatenation(visible,protected,introduced)),p->eligible[p+1]);
    dropped:=Filtered(priority,p->not eligible[p+1]);
    commands:=[];
    for a in menu do
        if a=6 then Append(commands,selected); else Add(commands,-a); fi;
    od;
    answer:=[sections.count,Maximum(0,Length(protected)-limit)];
    for row in [sections.outlines,commands,visible,protected,introduced,prior,dropped] do
        Add(answer,Length(row)); Append(answer,row);
    od;
    return answer;
end;
