# A node is a partition of the original ordered evidence. Extension edges
# and recipes are separate: cancelling a purpose cannot erase an alias.
# No product allocation. Visit each parent class once, reusing one
# timestamp vector for all subfibres, then number by original row order.
ACClassRows := function(column)
    local members, i;
    members:=List([1..Maximum(column)],j->[]);
    for i in [1..Length(column)] do Add(members[column[i]],i); od;
    return members;
end;

ACSplitColumn := function(members,column)
    local labels, group, owner, current, n, k, j, i, id, next;
    n:=Length(column);
    owner:=List([1..n],i->0); current:=ShallowCopy(owner);
    labels:=ShallowCopy(owner);
    for k in [1..Length(members)] do
        group:=members[k];
        if Length(group)=1 then labels[group[1]]:=group[1]; continue; fi;
        for i in group do
            j:=column[i];
            if owner[j]<>k then owner[j]:=k; current[j]:=i; fi;
            labels[i]:=current[j];
        od;
    od;
    next:=0;
    for i in [1..n] do
        id:=labels[i];
        if id=i then next:=next+1; labels[i]:=next;
        else labels[i]:=labels[id]; fi;
    od;
    return labels;
end;

ACCollision := function(partition,answers)
    local first, i, k;
    first:=[];
    for i in [1..Length(partition)] do
        k:=partition[i];
        if not IsBound(first[k]) then first[k]:=i;
        elif answers[first[k]]<>answers[i] then return [first[k],i]; fi;
    od;
    return [];
end;

ACGraph := function(n,columns)
    local nodes, edges, counters, split, empty, members;
    empty:=List([1..n],i->1);
    nodes:=[empty]; edges:=[[]]; members:=[];
    counters:=rec(asks:=0,constructed:=0);
    split:=function(k,j)
        local child, id;
        counters.asks:=counters.asks+1;
        if IsBound(edges[k][j]) then return edges[k][j]; fi;
        if not IsBound(members[k]) then members[k]:=ACClassRows(nodes[k]); fi;
        child:=ACSplitColumn(members[k],columns[j]);
        counters.constructed:=counters.constructed+1;
        id:=Position(nodes,child);
        if id=fail then
            Add(nodes,child); Add(edges,[]); id:=Length(nodes);
        fi;
        edges[k][j]:=id;
        return id;
    end;
    return rec(nodes:=nodes,edges:=edges,split:=split,work:=counters);
end;

# Traverse only distinctions that split a current obstruction. BFS by
# cardinality proves no accepted explanation contains another solution.
# Future lookup of equivalent recipes uses the same graph node and keeps
# each original definition, its own binding and its deletion witnesses.
ACMinima := function(columns,answers,seeds)
    local n, graph, seen, queue, position, solutions, conflicts, skipped,
          job, key, id, witness, j, child, next, left, right, out, solution,
          omitted, remaining, k, proofs, tested, read, refine, known, minpairs;
    n:=Length(answers);
    if n=0 or not ForAll(columns,c->Length(c)=n and Minimum(c)>0 and Maximum(c)<=n) then
        Error("invalid distinction domain");
    fi;
    graph:=ACGraph(n,columns);
    queue:=[]; position:=1; seen:=[];
    for key in seeds do
        id:=1;
        for j in key do id:=graph.split(id,j); od;
        Add(queue,[key,id]); AddSet(seen,key);
    od;
    SortBy(queue,job->Length(job[1]));
    conflicts:=[]; solutions:=[]; skipped:=0; tested:=0;
    # A collision is a negative certificate for every key avoiding its
    # difference set. Grow a maximal failing set of *equalities* by
    # probing the graph. Its complement is inclusion-minimal. This
    # preserves incomparable alternatives without forming a pair product.
    minpairs:=[];
    read:=function(node)
        if not IsBound(conflicts[node]) then
            conflicts[node]:=ACCollision(graph.nodes[node],answers);
            tested:=tested+1;
        fi;
        return conflicts[node];
    end;
    refine:=function(node,pair)
        local same, different, j, candidate, next, kept;
        if IsEmpty(pair) then return []; fi;
        same:=Filtered([1..Length(columns)],j->columns[j][pair[1]]=columns[j][pair[2]]);
        different:=Difference([1..Length(columns)],same);
        kept:=[];
        if not IsEmpty(different) then
            for j in same do node:=graph.split(node,j); od;
            for j in different do
                next:=graph.split(node,j);
                candidate:=read(next);
                if IsEmpty(candidate) then Add(kept,j);
                else node:=next; pair:=candidate; fi;
            od;
        else kept:=different; fi;
        Add(minpairs,[kept,pair]);
        return pair;
    end;
    while position<=Length(queue) do
        job:=queue[position]; position:=position+1;
        key:=job[1]; id:=job[2];
        if ForAny(solutions,s->IsSubset(key,s[1])) then
            skipped:=skipped+1; continue;
        fi;
        known:=First(minpairs,b->IsEmpty(Intersection(key,b[1])));
        if known=fail then witness:=refine(id,read(id));
        else witness:=known[2]; fi;
        if IsEmpty(witness) then
            Add(solutions,job);
            continue;
        fi;
        left:=witness[1]; right:=witness[2];
        for j in [1..Length(columns)] do
            if columns[j][left]=columns[j][right] then continue; fi;
            child:=Union(key,[j]);
            if child in seen then continue; fi;
            AddSet(seen,child);
            next:=graph.split(id,j);
            if next=id then Error("counterexample did not split"); fi;
            if Length(Last(queue)[1])<=Length(child) then Add(queue,[child,next]);
            else
                k:=position;
                while k<=Length(queue) and Length(queue[k][1])<=Length(child) do k:=k+1; od;
                Add(queue,[child,next],k);
            fi;
        od;
    od;
    out:=[];
    for solution in solutions do
        key:=solution[1]; proofs:=[];
        for omitted in key do
            remaining:=Difference(key,[omitted]); k:=1;
            for j in remaining do k:=graph.split(k,j); od;
            witness:=read(k);
            if IsEmpty(witness) then Error("redundant read"); fi;
            Append(proofs,witness);
        od;
        Append(out,Concatenation([Length(key)],key,proofs));
    od;
    return rec(wire:=Concatenation([Length(solutions),Length(queue),skipped,Length(graph.nodes),
                          graph.work.asks,graph.work.constructed,tested],out),
               seeds:=List(solutions,First));
end;

# Full audit of *all* projections. Factorized include/exclude edges let
# the verifier recover redundant programs too, without expanding them here.
ACPartitions := function(n,columns)
    local graph, recipes, layer, i, j, size, target, key, child, ledger, out, k;
    if n<1 or not ForAll(columns,c->Length(c)=n and Minimum(c)>0 and Maximum(c)<=n) then
        Error("invalid projection columns");
    fi;
    graph:=ACGraph(n,columns); recipes:=[[[]]]; ledger:=[];
    for j in [1..Length(columns)] do
        size:=Length(graph.nodes);
        layer:=List(recipes,ShallowCopy);
        Add(ledger,size);
        for i in [1..size] do
            target:=graph.split(i,j);
            Add(ledger,target);
            if target=i then continue; fi;
            if not IsBound(layer[target]) then layer[target]:=[]; fi;
            for key in recipes[i] do
                child:=Concatenation(key,[j]);
                if ForAny(layer[target],s->IsSubset(child,s)) then continue; fi;
                layer[target]:=Filtered(layer[target],s->not IsSubset(s,child));
                Add(layer[target],child);
            od;
        od;
        recipes:=layer;
    od;
    out:=[Length(graph.nodes),Sum(recipes,Length),graph.work.constructed,Length(ledger)];
    Append(out,ledger);
    for k in [1..Length(graph.nodes)] do
        Append(out,graph.nodes[k]);
        Add(out,Length(recipes[k]));
        for key in recipes[k] do Add(out,Length(key)); Append(out,key); od;
    od;
    return out;
end;

# Cache pure finite diagrams in a bounded set of slots. Every extension
# names its exact parent revision. On an appended row, a sufficient new
# key must contain some previous minimum. Reopen from these minima, even
# when the new row destroys a former answer. Replacing, withdrawing or
# reordering columns invalidates this argument and supplies a fresh base.
ACSearchDelta := function(state,slot,revision,mode,columns,answers)
    local seeds, previous, answer, j;
    if slot<0 or slot>512 or revision<1 or not mode in [0,1] then Error("bad search revision"); fi;
    seeds:=[[]];
    if mode=1 then
        if slot=0 or not IsBound(state[slot]) then Error("missing search predecessor"); fi;
        previous:=state[slot];
        if previous.revision+1<>revision or Length(columns)<>Length(previous.columns)
            or Length(answers)<>1 or not ForAll(columns,c->Length(c)=1) then
            Error("crossed search revision");
        fi;
        for j in [1..Length(columns)] do
            Add(previous.columns[j],columns[j][1]);
        od;
        Add(previous.answers,answers[1]);
        columns:=previous.columns; answers:=previous.answers;
        seeds:=previous.seeds;
    fi;
    answer:=ACMinima(columns,answers,seeds);
    if slot<>0 then
        state[slot]:=rec(revision:=revision,columns:=columns,answers:=answers,seeds:=answer.seeds);
    fi;
    return answer.wire;
end;
