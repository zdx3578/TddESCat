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
    local nodes, edges, counters, split, empty, members, lookup;
    empty:=List([1..n],i->1);
    nodes:=[empty]; edges:=[[]]; members:=[];
    lookup:=NewDictionary(empty,true); AddDictionary(lookup,empty,1);
    counters:=rec(asks:=0,constructed:=0);
    split:=function(k,j)
        local child, id;
        counters.asks:=counters.asks+1;
        if IsBound(edges[k][j]) then return edges[k][j]; fi;
        if not IsBound(members[k]) then members[k]:=ACClassRows(nodes[k]); fi;
        child:=ACSplitColumn(members[k],columns[j]);
        counters.constructed:=counters.constructed+1;
        id:=LookupDictionary(lookup,child);
        if id=fail then
            Add(nodes,child); Add(edges,[]); id:=Length(nodes);
            AddDictionary(lookup,child,id);
        fi;
        edges[k][j]:=id;
        return id;
    end;
    return rec(nodes:=nodes,edges:=edges,split:=split,work:=counters);
end;

# Maintain the minimal hitting sets of the obstructions discovered so
# far. An appended observation starts from the actual previous antichain.
# Only keys missing the new obstruction can grow. A key already hitting
# it can dominate an extension only if it uses just the added coordinate.
ACMinima := function(columns,answers,seeds)
    local n, graph, frontier, queued, conflicts, skipped, key, id, witness,
          j, child, out, solution, omitted, remaining, k, proofs, tested,
          read, refine, missing, hit, blockers, overlap, required, surviving;
    n:=Length(answers);
    if n=0 or not ForAll(columns,c->Length(c)=n and Minimum(c)>0 and Maximum(c)<=n) then
        Error("invalid distinction domain");
    fi;
    graph:=ACGraph(n,columns);
    frontier:=List(seeds,key->[key,0]); queued:=Length(frontier);
    conflicts:=[]; skipped:=0; tested:=0;
    # A collision is a negative certificate for every key avoiding its
    # difference set. Probe the graph to minimize that set, without
    # enumerating the Cartesian product of observations or all subsets.
    read:=function(node)
        if not IsBound(conflicts[node]) then
            conflicts[node]:=ACCollision(graph.nodes[node],answers);
            tested:=tested+1;
        fi;
        return conflicts[node];
    end;
    refine:=function(node,pair)
        local same, different, j, candidate, next;
        if IsEmpty(pair) then return []; fi;
        same:=Filtered([1..Length(columns)],j->columns[j][pair[1]]=columns[j][pair[2]]);
        different:=Difference([1..Length(columns)],same);
        if not IsEmpty(different) then
            for j in same do node:=graph.split(node,j); od;
            for j in different do
                next:=graph.split(node,j);
                candidate:=read(next);
                if not IsEmpty(candidate) then node:=next; pair:=candidate; fi;
            od;
        fi;
        return pair;
    end;
    while true do
        witness:=[];
        for solution in frontier do
            if solution[2]<>0 then continue; fi;
            id:=1;
            for j in solution[1] do id:=graph.split(id,j); od;
            witness:=read(id);
            if not IsEmpty(witness) then
                witness:=refine(id,witness);
                break;
            fi;
            solution[2]:=id;
        od;
        if IsEmpty(witness) then break; fi;
        required:=Filtered([1..Length(columns)],j->columns[j][witness[1]]<>columns[j][witness[2]]);
        missing:=[]; surviving:=[]; blockers:=[];
        for j in required do blockers[j]:=[]; od;
        for solution in frontier do
            key:=solution[1];
            overlap:=Intersection(key,required);
            if IsEmpty(overlap) then
                Add(missing,key);
            else
                Add(surviving,solution);
                if Length(overlap)=1 then
                    hit:=overlap[1]; Add(blockers[hit],Difference(key,[hit]));
                fi;
            fi;
        od;
        # Distinct missing keys are incomparable. Their extensions with
        # the same j stay incomparable; extensions with different j
        # disagree on the new obstruction. No pairwise comparison needed.
        for key in missing do
            for j in required do
                queued:=queued+1;
                if ForAny(blockers[j],k->IsSubset(key,k)) then
                    skipped:=skipped+1;
                else
                    child:=Union(key,[j]);
                    Add(surviving,[child,0]);
                fi;
            od;
        od;
        frontier:=surviving;
    od;
    SortBy(frontier,s->[Length(s[1]),s[1]]);
    out:=[];
    for solution in frontier do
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
    return rec(wire:=Concatenation([Length(frontier),queued,skipped,Length(graph.nodes),
                          graph.work.asks,graph.work.constructed,tested],out),
               seeds:=List(frontier,First));
end;

# A coordinate has a family of programs [root, reading, ...]. Each entry
# names an observed partition, not a licence to substitute that reading.
# Minima use partition ids. Never multiply the program aliases to decide
# whether a joint reading is sufficient.
ACQuotientFrontier := function(columns,answers,families,minima,options...)
    local n,graph,checked,split,steps,proper,admitted,branching,
          origins,rank,r,root,row,k,ordered,visit,by_image,allowed,tries,
          sufficient,blocks,solve,seed,result,piece,choices,tests,links,linked,trace,audit,
          compact,vectors,index,intern,fixed,fixedIds;
    compact:=options=[3];
    audit:=options=[2] or compact;
    if not IsEmpty(options) and not audit then Error("unknown quotient protocol"); fi;
    n:=Length(answers);
    if n<1 or IsEmpty(columns) or not ForAll(columns,c->Length(c)=n and
        Minimum(c)>=1 and Maximum(c)<=n) or Length(Set(columns))<>Length(columns)
        or not ForAll(families,f->not IsEmpty(f) and ForAll(f,j->j in [1..Length(columns)])) then
        Error("invalid quotient families");
    fi;
    checked:=0; split:=0; steps:=List(columns,x->[]);
    proper:=function(p,q)
        local pair;
        if p=q then return false; fi;
        if not IsBound(steps[p][q]) then
            checked:=checked+1;
            # Every current block must have a unique image. Conversely
            # a split in the reverse direction witnesses an actual merge.
            pair:=ACCollision(columns[p],columns[q]);
            if not IsEmpty(pair) then split:=split+1; fi;
            steps[p][q]:=IsEmpty(pair) and not IsEmpty(ACCollision(columns[q],columns[p]));
        fi;
        return steps[p][q];
    end;
    admitted:=0; branching:=0;
    origins:=List(columns,x->[]); by_image:=[]; allowed:=[]; rank:=[];
    for r in [1..Length(families)] do
        row:=families[r]; root:=row[1]; Add(origins[root],r);
        by_image[r]:=[]; allowed[r]:=[];
        for k in [1..Length(row)] do
            if k>1 and not proper(root,row[k]) then continue; fi;
            if not IsBound(by_image[r][row[k]]) then
                by_image[r][row[k]]:=[];
                if k>1 then Add(allowed[r],row[k]); fi;
            fi;
            Add(by_image[r][row[k]],k);
            if k>1 then admitted:=admitted+1; fi;
        od;
        if Length(allowed[r])>1 then branching:=branching+1; fi;
        # Preserve the former depth-first presentation order. If an
        # answer is sufficient, every refinement on a path to it is too.
        rank[r]:=[]; ordered:=0;
        visit:=function(j)
            local i;
            if IsBound(rank[r][j]) then return; fi;
            for i in [2..Length(row)] do
                if IsBound(by_image[r][row[i]]) and proper(row[j],row[i]) then visit(i); fi;
            od;
            ordered:=ordered+1; rank[r][j]:=ordered;
        end;
        visit(1);
    od;

    graph:=ACGraph(n,columns); tries:=[]; tests:=0;
    sufficient:=function(key)
        local id,j;
        id:=1;
        for j in key do id:=graph.split(id,j); od;
        if not IsBound(tries[id]) then
            tests:=tests+1;
            tries[id]:=IsEmpty(ACCollision(graph.nodes[id],answers));
        fi;
        return tries[id];
    end;
    blocks:=[];
    if compact then
        # Within this request the image and ordered contributing families
        # determine the entire list of (family, alias, rank) triples. The
        # converse holds for nonempty axes: each triple identifies its
        # image via families[family][alias]. Expand only distinct vectors.
        vectors:=[];
        index:=NewDictionary([1,[1]],true);
        fixed:=List(origins,groups->ForAll(groups,g->IsEmpty(allowed[g])));
        fixedIds:=[];
        intern:=function(source,image,groups)
            local signature,id;
            if IsBound(fixedIds[source]) then return fixedIds[source]; fi;
            signature:=[image,groups];
            id:=LookupDictionary(index,signature);
            if id=fail then
                Add(vectors,signature);
                id:=Length(vectors);
                AddDictionary(index,signature,id);
            fi;
            if fixed[source] then fixedIds[source]:=id; fi;
            return id;
        end;
    fi;
    # At each state the possible program origins form a product. Whether
    # one CAN descend depends on its own family, not on its aliases.
    # A reachable image can also be reached directly from its root, by
    # transitivity. Emit a product only for coordinate-wise terminal choices.
    solve:=function(base)
        local seen,walk;
        seen:=[];
        walk:=function(key)
            local group,i,p,q,j,next,permitted,terminal,axis,expand;
            if key in seen then return; fi;
            AddSet(seen,key);
            terminal:=[];
            for i in [1..Length(key)] do
                # With no strict coarsening in any of its families, this
                # coordinate always has exactly the original ordered list.
                if compact and fixed[base[i]] then
                    Add(terminal,origins[base[i]]);
                    continue;
                fi;
                p:=key[i]; axis:=[]; permitted:=[];
                for group in origins[base[i]] do
                    if not IsBound(by_image[group][p]) then continue; fi;
                    expand:=false;
                    for q in allowed[group] do
                        if not proper(p,q) then continue; fi;
                        if not IsBound(permitted[q]) then
                            next:=ShallowCopy(key); next[i]:=q;
                            permitted[q]:=sufficient(next);
                            if permitted[q] then walk(next); fi;
                        fi;
                        if permitted[q] then expand:=true; fi;
                    od;
                    if not expand then
                        if compact then Add(axis,group);
                        else
                            for j in by_image[group][p] do Add(axis,[group,j,rank[group][j]]); od;
                        fi;
                    fi;
                od;
                Add(terminal,axis);
            od;
            if ForAll(terminal,a->not IsEmpty(a)) then
                # Only a complete, emitted block may allocate a vector id.
                if compact then
                    terminal:=List([1..Length(key)],j->intern(base[j],key[j],terminal[j]));
                fi;
                Add(blocks,terminal);
            fi;
        end;
        if Length(Set(base))<>Length(base) or
           not ForAll(base,j->IsBound(origins[j]) and not IsEmpty(origins[j])) or
           not sufficient(base) then Error("invalid minimum for recursion"); fi;
        walk(base);
    end;
    for seed in minima do solve(seed); od;
    result:=[checked,split,admitted,branching,tests,Length(blocks)];
    # Recover the Hasse predecessors for every terminal requested by a
    # particular program family. Equal columns still have separate program
    # aliases. Along a sufficient terminal product replacing one coordinate
    # by an ancestor preserves sufficiency, so no other family can donate
    # a missing link. Return the observed column IDs, never invented ranks.
    if audit then
        links:=[]; linked:=List(families,x->[]);
        trace:=function(group,q)
            local candidates,source,p;
            source:=families[group][1];
            if q=source or IsBound(linked[group][q]) then return; fi;
            linked[group][q]:=true;
            candidates:=Filtered(allowed[group],v->proper(v,q));
            if IsEmpty(candidates) then
                Add(links,[group,source,q]);
                return;
            fi;
            for p in candidates do
                if not ForAny(candidates,v->proper(p,v)) then
                    trace(group,p);
                    Add(links,[group,p,q]);
                fi;
            od;
        end;
        if compact then
            # trace visits each (family,image) once, in first-use order.
            for piece in vectors do
                for r in piece[2] do trace(r,piece[1]); od;
            od;
        else
            for piece in blocks do
                for choices in piece do
                    for row in choices do trace(row[1],families[row[1]][row[2]]); od;
                od;
            od;
        fi;
        Add(result,Length(links));
        for row in links do Append(result,row); od;
    fi;
    if compact then
        Add(result,Length(vectors));
        for piece in vectors do
            Add(result,Sum(piece[2],g->Length(by_image[g][piece[1]])));
            for r in piece[2] do
                for k in by_image[r][piece[1]] do
                    Add(result,r); Add(result,k); Add(result,rank[r][k]);
                od;
            od;
        od;
        for piece in blocks do Add(result,Length(piece)); Append(result,piece); od;
        return result;
    fi;
    for piece in blocks do
        Add(result,Length(piece));
        for choices in piece do
            Add(result,Length(choices));
            for row in choices do Append(result,row); od;
        od;
    od;
    return result;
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

# Sparse incidence with one default per question. Each override describes
# a CONCRETE member and receipt column. A column is never a command type.
# 0 untested, -1 unavailable, -2 unresolved, 1 held, >1 effect code.
# A negative endpoint on a directed edge denotes a receipt vertex.
ACWordDifference := function(a,b,base)
    local i,j,x,y,gap;
    i:=1; j:=1; gap:=0;
    while i<=Length(a) or j<=Length(b) do
        if j>Length(b) or (i<=Length(a) and a[i][1]<b[j][1]) then
            x:=a[i]; y:=[x[1],base]; i:=i+1;
        elif i>Length(a) or b[j][1]<a[i][1] then
            y:=b[j]; x:=[y[1],base]; j:=j+1;
        else
            x:=a[i]; y:=b[j]; i:=i+1; j:=j+1;
        fi;
        if x[2]=y[2] then continue; fi;
        if Minimum(x[2],y[2])>0 then return x[1]; fi;
        if gap=0 then gap:=-x[1]; fi;
    od;
    return gap;
end;

ACProfileProjection := function(roles,words,base,width,sign,evidence)
    local labels,keys,obs,projected,classes,first,i,k,p,r,s,active,cell;
    keys:=ACCanonical(roles);
    # A completely unobserved profile has no positive equality witness.
    active:=List(words,function(w)
        return (base>0 and Length(w)<width) or ForAny(w,t->t[2]>0);
    end);
    obs:=ACCanonical(List([1..Length(words)],function(j)
        if not active[j] then return [j]; fi;
        return [0,words[j]];
    end));
    projected:=ActionProjection(keys,obs,List(keys,j->1));
    labels:=[]; first:=[]; classes:=[];
    for i in [1..Length(keys)] do
        k:=keys[i]; p:=projected[4+i];
        if not IsBound(first[k]) then first[k]:=i; fi;
        if not IsBound(labels[p]) then
            Add(classes,i); labels[p]:=Length(classes);
            r:=first[k];
            if r<>i then
                cell:=ACWordDifference(words[r],words[i],base);
                if cell>0 then s:=1; elif cell<0 then s:=2; else s:=3; fi;
                Add(evidence,[sign,s,r,i,AbsInt(cell)]);
            fi;
        fi;
    od;
    if projected[2]<>Length(classes) then Error("incomplete profile image"); fi;
    return List([1..Length(keys)],j->labels[projected[4+j]]);
end;

# Direct row and column comparison finishes a complete relation in a
# single pass. Reopen only classes adjacent to a changed relation endpoint.
# Ordered, signed edge labels distinguish domain, direction and multiplicity.
ACNeighbourClosure := function(left,right,relations,evidence)
    local n,m,labels,total,adjacency,classes,frontier,rounds,visits,vertex,
          edge,a,b,role,i,k,group,words,observed,next,first,who,split,
          neighbour,side,raw,indices,prior,found,answer;
    if IsEmpty(relations) then return [left,right,0,0]; fi;
    n:=Length(left); m:=Length(right);
    vertex:=function(v)
        if v>0 and v<=n then return v; fi;
        if v<0 and -v<=m then return n-v; fi;
        Error("relation endpoint outside observation");
    end;
    raw:=function(v)
        if v>n then return v-n; fi;
        return v;
    end;
    labels:=Concatenation(left,right+Maximum(left));
    total:=Maximum(labels);
    adjacency:=List(labels,i->[]); classes:=ACClassRows(labels); frontier:=[];
    for edge in relations do
        a:=vertex(edge[1]); b:=vertex(edge[2]); role:=edge[3];
        if role<=0 then Error("untyped relation"); fi;
        Add(adjacency[a],[role,b]); Add(adjacency[b],[-role,a]);
        AddSet(frontier,labels[a]); AddSet(frontier,labels[b]);
    od;
    rounds:=0; visits:=0;
    while not IsEmpty(frontier) do
        rounds:=rounds+1; next:=[]; prior:=total;
        for k in frontier do
            group:=classes[k];
            if Length(group)<=1 then continue; fi;
            visits:=visits+Length(group);
            words:=List(group,i->SortedList(List(adjacency[i],e->[e[1],labels[e[2]]])));
            observed:=ActionProjection(List(group,i->1),ACCanonical(words),List(group,i->1));
            if observed[2]=1 then continue; fi;
            first:=[];
            for i in [1..Length(group)] do
                who:=observed[4+i];
                if not IsBound(first[who]) then
                    if i=1 then first[who]:=k;
                    else
                        total:=total+1; first[who]:=total;
                        side:=1; if group[i]>n then side:=-1; fi;
                        Add(evidence,[side,4,raw(group[1]),raw(group[i]),rounds]);
                    fi;
                    classes[first[who]]:=[];
                fi;
                split:=first[who];
                Add(classes[split],group[i]); labels[group[i]]:=split;
                if split<>k then
                    for neighbour in adjacency[group[i]] do AddSet(next,neighbour[2]); od;
                fi;
            od;
        od;
        if total>n+m then Error("nonterminating incidence refinement"); fi;
        if total=prior then break; fi;
        frontier:=Set(next,i->labels[i]);
    od;
    # Restore first-occurrence numbering separately for each sort.
    answer:=[];
    for indices in [[1..n],[n+1..n+m]] do
        found:=[]; first:=[]; a:=0;
        for i in indices do
            if not IsBound(first[labels[i]]) then a:=a+1; first[labels[i]]:=a; fi;
            Add(found,first[labels[i]]);
        od;
        Add(answer,found);
    od;
    return Concatenation(answer,[rounds,visits]);
end;

ACIncidence := function(roles,commands,premises,base,overrides,relations)
    local n,m,r,c,v,cells,rows,cols,evidence,left,right,ends,counts,side,
          lsize,rsize,blocks,origins,item,a,b,k,i,j,claims,classes,conflicts,
          entries,previous,answer,witness;
    n:=Length(roles); m:=Length(commands);
    if n<1 or m<1 or Length(premises)<>m or not base in [-1,0,1] or
       not ForAll([roles,commands,premises],l->ForAll(l,IsPosInt)) then
        Error("invalid observation roles");
    fi;
    rows:=List(roles,i->[]); cols:=List(commands,i->[]);
    counts:=[0,0,0,0]; counts[base+3]:=n*m-Length(overrides);
    for item in overrides do
        r:=item[1]; c:=item[2]; v:=item[3];
        if r<1 or r>n or c<1 or c>m or v=base or v< -2 then
            Error("noncanonical response");
        fi;
        Add(rows[r],[c,v]); Add(cols[c],[r,v]);
        k:=Minimum(v,1)+3; counts[k]:=counts[k]+1;
    od;
    for side in [rows,cols] do
        for cells in side do
            Sort(cells);
            if ForAny([2..Length(cells)],j->cells[j-1][1]=cells[j][1]) then Error("duplicate incidence cell"); fi;
        od;
    od;
    evidence:=[];
    left:=ACProfileProjection(roles,rows,base,m,1,evidence);
    right:=ACProfileProjection(commands,cols,base,n,-1,evidence);
    ends:=ACNeighbourClosure(left,right,relations,evidence);
    left:=ends[1]; right:=ends[2];
    # Certify each non-default rectangle by its exact area. All absent
    # rectangles carry the declared mask, never a guessed response.
    lsize:=List(ACClassRows(left),Length); rsize:=List(ACClassRows(right),Length);
    blocks:=List(lsize,i->[]); cells:=[];
    for item in overrides do
        a:=left[item[1]]; b:=right[item[2]];
        if not IsBound(blocks[a][b]) then
            blocks[a][b]:=[a,b,item[3],0];
            Add(cells,blocks[a][b]);
        fi;
        if item[3]<>blocks[a][b][3] then Error("heterogeneous action block"); fi;
        blocks[a][b][4]:=blocks[a][b][4]+1;
    od;
    for item in cells do
        if lsize[item[1]]*rsize[item[2]]<>item[4] then Error("partial action block"); fi;
    od;
    # Identical pre-action conditions with different answers stay in
    # distinct columns. Return a real pair for each disputed member.
    classes:=ACClassRows(ACCanonical(premises));
    conflicts:=[];
    for entries in classes do
        if Length(entries)<2 or Length(Set(right{entries}))=1 then continue; fi;
        claims:=[]; origins:=[];
        for j in entries do
            for item in cols[j] do
                i:=item[1];
                if not IsBound(claims[i]) then claims[i]:=[]; Add(origins,i); fi;
                Add(claims[i],[j,item[2]]);
            od;
        od;
        for i in origins do
            if base>0 and Length(claims[i])<Length(entries) then
                j:=First(Difference(entries,List(claims[i],First)));
                Add(claims[i],[j,base]);
            fi;
            previous:=First(claims[i],p->p[2]>0);
            if previous=fail then continue; fi;
            witness:=First(claims[i],p->p[2]>0 and p[2]<>previous[2]);
            if witness<>fail then Add(conflicts,[i,previous[1],witness[1]]); fi;
        od;
    od;
    answer:=[Length(lsize),Length(rsize),ends[3],ends[4],counts[4],counts[3],
             counts[2],counts[1],Length(evidence),Length(cells),Length(conflicts)];
    return Concatenation(answer,left,right,Flat(evidence),Flat(cells),Flat(conflicts));
end;

# Motion is a relation of a command to observed members. Distances
# forget orientation and multiplicity. Return the whole tied fibre.
ACOffsets := function(sites,point)
    local distance, nearest, p, delta, d;
    distance:=infinity; nearest:=[];
    for p in sites do
        delta:=point-p;
        d:=AbsInt(delta[1])+AbsInt(delta[2]);
        if d<distance then distance:=d; nearest:=[delta];
        elif d=distance then Add(nearest,delta); fi;
    od;
    Sort(nearest);
    return nearest;
end;

ACRoleWords := function(geometry,events)
    local event,sites,answer,kind,point;
    for sites in geometry do
        if IsEmpty(sites) or Length(Set(sites))<>Length(sites) then Error("nonbijective geometry"); fi;
    od;
    answer:=[];
    for event in events do
        if event[1]<1 or event[1]>Length(geometry) then Error("unknown binding"); fi;
        kind:=event[2]; point:=event{[3,4]};
        if kind=6 then
            Add(answer,ACOffsets(geometry[event[1]],point));
        elif kind in [1..5] and point=[-1,-1] then Add(answer,[]);
        else Error("unbound public command"); fi;
    od;
    return answer;
end;

ACRoleWordsWire := function(words)
    return Concatenation(List(words,w->Concatenation([Length(w)],Flat(w))));
end;

ACRoleReadings := function(geometry,events)
    return ACRoleWordsWire(ACRoleWords(geometry,events));
end;

# An inverse point must equal a member plus EACH required offset.
# Use a single translated support as the seed and reject missing ties
# before reading other positions. Radius zero needs no further work.
ACInverseOffsets := function(sites,words)
    local answer,set,offsets,distance,p,q,d,area,near,
          i,j,ok,selected,probes;
    set:=Set(sites);
    if Length(set)<>Length(sites) or IsEmpty(set) then Error("invalid inverse support"); fi;
    answer:=[];
    for offsets in words do
        if IsEmpty(offsets) or offsets<>Set(offsets) then Error("invalid tied offsets"); fi;
        distance:=Sum(offsets[1],AbsInt);
        if not ForAll(offsets,p->Sum(p,AbsInt)=distance) then Error("unequal offsets"); fi;
        selected:=[]; probes:=0;
        # Only enumerate an exclusion neighbourhood if it is smaller
        # than scanning the actual support. No bounding rectangle.
        area:=2*distance*(distance+1)+1;
        near:=[];
        if area<Length(sites) then
            for i in [-distance..distance] do
                d:=distance-AbsInt(i);
                for j in [-d..d] do
                    if not [i,j] in offsets then Add(near,[i,j]); fi;
                od;
            od;
        fi;
        for p in sites do
            q:=p+offsets[1];
            if not ForAll(offsets,d->q-d in set) then continue; fi;
            if distance=0 then ok:=true;
            elif area<Length(sites) then
                probes:=probes+1; ok:=not ForAny(near,d->q-d in set);
            else
                probes:=probes+1; ok:=ACOffsets(sites,q)=offsets;
            fi;
            if ok then Add(selected,q); fi;
        od;
        Sort(selected);
        Append(answer,[Length(selected),probes]); Append(answer,Flat(selected));
    od;
    return answer;
end;

# Pull the required image back through a chain of observed partial maps.
# Each vertex gets one intersection. Keep alternatives as a colour set
# instead of expanding the product of choices at different vertices.
ACBindingPreimages := function(columns,patterns)
    local i,prev,rows,cache,reduce;
    cache:=[];
    for i in [1..Length(columns)] do
        prev:=columns[i][1]; rows:=columns[i][2];
        if prev<0 or prev>=i or IsEmpty(rows) or
           not ForAll(rows,r->r[1]>=0 and (prev<>0 or r[1]<=255) and r[2]>0) or
           Length(Set(rows,r->r[1]))<>Length(rows) then Error("invalid binding map"); fi;
        Add(cache,NewDictionary(0,true));
    od;
    reduce:=function(pattern)
        local result,sites,r,k,target,col,key,allowed,found,idx;
        result:=[]; sites:=[];
        for r in pattern do
            k:=r[4]; target:=r[3];
            if k<0 or k>Length(columns) or target<0 or (k=0 and target>255) then
                Error("invalid image obligation");
            fi;
            key:=r{[1,2]}; allowed:=[target];
            if k<>0 then
                found:=LookupDictionary(cache[k],target);
                if found=fail then
                    col:=k;
                    while col<>0 and not IsEmpty(allowed) do
                        allowed:=Set(Filtered(columns[col][2],a->a[2] in allowed),a->a[1]);
                        col:=columns[col][1];
                    od;
                    AddDictionary(cache[k],target,allowed);
                else
                    allowed:=found;
                fi;
            fi;
            idx:=Position(sites,key);
            if idx=fail then
                Add(sites,key); Add(result,[key[1],key[2],allowed]);
            else
                result[idx][3]:=Intersection(result[idx][3],allowed);
            fi;
        od;
        return result;
    end;
    return List(patterns,reduce);
end;

# All directed differences relative to the SAME vertex are required.
# Translation preserves each edge in both directions. A rare visible
# member is the posting list for this join, not a privileged identity.
ACRebind := function(height,width,screen,patterns,fixed,domain...)
    local visible,x,y,i,pattern,order,root,answers,matches,
          checked,point,offset,possible,match,restricted,idx,phase,
          lo,hi,step,anchor,queries,weight,valid,pigment;
    if height<1 or width<1 or Length(screen)<>height*width or
       Minimum(screen)<0 or Maximum(screen)>255 then Error("bad rebinding image"); fi;
    visible:=List([1..256],i->[]);
    for x in [0..width-1] do
        for y in [0..height-1] do Add(visible[screen[1+x+y*width]+1],[x,y]); od;
    od;
    answers:=[];
    restricted:=fixed<>fail;
    if not IsEmpty(domain) and (restricted or Length(domain)<>1 or
        Length(domain[1])<>width*height) then Error("invalid origin domain"); fi;
    valid:=c->IsInt(c) and c>=0 and c<=255;
    weight:=function(c)
        if IsInt(c) then return Length(visible[c+1]); fi;
        return Sum(c,j->Length(visible[j+1]));
    end;
    for idx in [1..Length(patterns)] do
        pattern:=patterns[idx];
        if IsEmpty(pattern) or not ForAll(pattern,r->valid(r[3]) or
            (IsList(r[3]) and IsSet(r[3]) and ForAll(r[3],valid)))
            or Length(Set(pattern,r->r{[1,2]}))<>Length(pattern) or
            pattern[1]{[1,2]}<>[0,0] then Error("nonbijective role pattern"); fi;
        order:=[1..Length(pattern)]+0;
        SortBy(order,i->[weight(pattern[i][3]),i]);
        root:=pattern[order[1]]; anchor:=root{[1,2]};
        if IsInt(root[3]) then
            possible:=visible[root[3]+1];
        else
            possible:=[];
            for pigment in root[3] do Append(possible,visible[pigment+1]); od;
            if Length(root[3])>1 then Sort(possible); fi;
        fi;
        matches:=[]; checked:=0;
        lo:=[-Minimum(List(pattern,p->p[1])),-Minimum(List(pattern,p->p[2]))];
        hi:=[width-1-Maximum(List(pattern,p->p[1])),height-1-Maximum(List(pattern,p->p[2]))];
        match:=function(origin,first)
            local j,site,x,y;
            if origin[1]<lo[1] or origin[1]>hi[1] or origin[2]<lo[2] or origin[2]>hi[2] then
                return false;
            fi;
            if not IsEmpty(domain) and not domain[1][1+origin[1]+origin[2]*width] then return false; fi;
            for j in [first..Length(order)] do
                site:=pattern[order[j]]; x:=origin[1]+site[1]; y:=origin[2]+site[2];
                checked:=checked+1;
                if IsInt(site[3]) then
                    if screen[1+x+y*width]<>site[3] then return false; fi;
                elif not screen[1+x+y*width] in site[3] then return false; fi;
            od;
            return true;
        end;
        # If an exact witnessed site is available, no other translation
        # can be used by this question. Otherwise ambiguity is proved by
        # TWO distinct bindings; keep the original query for later wakeup.
        step:=0; phase:=0;
        if restricted then
            queries:=fixed[idx];
            if queries<>Set(queries) then Error("unidentified fixed origin"); fi;
            matches:=Filtered(queries,o->match(o,1));
            if not IsEmpty(matches) then phase:=1; fi;
        fi;
        if phase=0 then
            for point in possible do
                step:=step+1; offset:=point-anchor;
                if match(offset,2) then Add(matches,offset); fi;
                if restricted and Length(matches)=2 then break; fi;
            od;
        fi;
        if restricted then Append(answers,[phase,step]); fi;
        Append(answers,[order[1],Length(possible),checked,Length(matches)]);
        Append(answers,Flat(matches));
    od;
    return answers;
end;

# A registered member set fixes coordinates relative to its origin.
# Observe the ambient image in successive unit neighbourhoods. A cell
# outside the image is absent (-1), never an observed pixel of colour 0.
ACScopeValue := function(frame,o,delta)
    local x,y;
    x:=o[2]+delta[1]; y:=o[3]+delta[2];
    if x<0 or y<0 or x>=frame[1] or y>=frame[2] then return -1; fi;
    return frame[3][1+x+frame[1]*y];
end;

ACScopeInput := function(shape,frames,origins,questions)
    local sites,frame,o,r,q,relative;
    sites:=List(shape,r->r{[1,2]});
    if IsEmpty(shape) or Set(sites)<>sites or sites[1]<>[0,0] then Error("invalid scoped shape"); fi;
    for frame in frames do
        if Minimum(frame[3])<0 or Maximum(frame[3])>255 or Length(frame[3])<>frame[1]*frame[2]
        then Error("invalid public preimage"); fi;
    od;
    for o in origins do
        if not o[1] in [1..Length(frames)] then Error("unknown public preimage"); fi;
        frame:=frames[o[1]];
        for r in shape do
            if r[3]<0 or ACScopeValue(frame,o,r)<>r[3] then Error("missing role before commitment"); fi;
        od;
    od;
    relative:=[];
    for q in questions do
        if not q[1] in [1..Length(origins)] then Error("unknown binding"); fi;
        o:=origins[q[1]]; frame:=frames[o[1]];
        if q[2]<0 or q[3]<0 or q[2]>=frame[1] or q[3]>=frame[2] then Error("illegal point"); fi;
        Add(relative,[1,q[2]-o[2],q[3]-o[3]]);
    od;
    return rec(sites:=sites,frames:=frames,origins:=origins,queries:=relative,ids:=List(questions,First));
end;

ACScopeColumn := function(data,offset)
    local observations;
    observations:=List(data.origins,o->ACScopeValue(data.frames[o[1]],o,offset));
    return observations{data.ids};
end;

ACScopeBoundary := function(frontier,seen)
    local next,p,d,v;
    next:=[];
    for p in frontier do
        for d in [[-1,0],[0,-1],[0,1],[1,0]] do
            v:=p+d;
            if not v in seen then AddSet(next,v); fi;
        od;
    od;
    return next;
end;

# Sparse three-valued incidence. The positive closure and its possible
# extension must stay separate even for an unobserved object.
ACConcepts := function(n,m,cells,seeds)
    local known,excluded,row,i,j,seed,intent,closed,possible,visited,answer;
    known:=List([1..m],i->[]);
    excluded:=List([1..m],i->[]);
    for row in cells do
        i:=row[1]; j:=row[2];
        if not i in [1..n] or not j in [1..m] or not row[3] in [0,1]
            or i in known[j] or i in excluded[j] then Error("invalid incidence"); fi;
        if row[3]=1 then AddSet(known[j],i); else AddSet(excluded[j],i); fi;
    od;
    visited:=[]; answer:=[0];
    for seed in seeds do
        if not IsSubset([1..n],seed) then Error("unknown seed"); fi;
        if IsEmpty(seed) then continue; fi;
        intent:=Filtered([1..m],j->IsSubset(known[j],seed));
        if IsEmpty(intent) or intent in visited then continue; fi;
        AddSet(visited,intent);
        closed:=Intersection(known{intent});
        possible:=Difference([1..n],Union(excluded{intent}));
        answer[1]:=answer[1]+1;
        Append(answer,[Length(closed),Length(intent),Length(possible)]);
        Append(answer,closed); Append(answer,intent); Append(answer,possible);
    od;
    return answer;
end;

# Preserve first-pivot order and witnesses. The protocol transmits integer
# numerator/denominator pairs, including for pivots outside machine range.
ACRationalRank := function(rows,width)
    local a,order,cols,pivots,k,j,p,row,v,i,answer,x;
    if ForAny(rows,r->ForAny([1..width],j->r[2*j]<=0)) then
        Error("invalid rational denominator");
    fi;
    a:=List(rows,r->List([1..width],j->r[2*j-1]/r[2*j]));
    order:=[1..Length(a)]; cols:=[]; pivots:=[];
    for j in [1..width] do
        k:=Length(cols)+1;
        if k>Length(a) then break; fi;
        p:=First([k..Length(a)],i->a[i][j]<>0);
        if p=fail then continue; fi;
        if p<>k then
            a{[p,k]}:=a{[k,p]};
            order{[p,k]}:=order{[k,p]};
        fi;
        v:=a[k][j]; Add(pivots,v); Add(cols,j);
        a[k]:=a[k]/v;
        for i in [1..Length(a)] do
            if i<>k and a[i][j]<>0 then a[i]:=a[i]-a[i][j]*a[k]; fi;
        od;
    od;
    k:=Length(cols);
    answer:=Concatenation([k],order{[1..k]},cols);
    for x in pivots do Append(answer,[NumeratorRat(x),DenominatorRat(x)]); od;
    for row in a{[1..k]} do
        for x in row do Append(answer,[NumeratorRat(x),DenominatorRat(x)]); od;
    od;
    return answer;
end;

# Incomplete readings are wildcards. Only branch on observed values and
# keep the first irreducible obstruction in the original row order.
ACJointCore := function(cols,choices,key,rows,depth)
    local common,i,core,rest,missing,groups,x,block,best,trial;
    if Length(rows)<=1 then return fail; fi;
    common:=choices[rows[1]];
    core:=[rows[1]];
    for i in rows do
        if IsSubset(choices[i],common) then continue; fi;
        Add(core,i);
        common:=Intersection(common,choices[i]);
        if IsEmpty(common) then break; fi;
    od;
    if not IsEmpty(common) then return fail; fi;
    if depth>Length(key) then
        for i in Reversed(core) do
            rest:=Difference(core,[i]);
            if not IsEmpty(rest) and IsEmpty(Intersection(choices{rest})) then core:=rest; fi;
        od;
        return core;
    fi;
    missing:=[]; groups:=[];
    for i in rows do
        x:=cols[key[depth]][i];
        if x=0 then Add(missing,i);
        else
            if not IsBound(groups[x]) then groups[x]:=[]; fi;
            Add(groups[x],i);
        fi;
    od;
    groups:=Filtered(groups,IsList);
    if Length(groups)<2 then return ACJointCore(cols,choices,key,rows,depth+1); fi;
    SortBy(groups,First);
    best:=fail;
    for block in groups do
        block:=Union(block,missing);
        if best<>fail and block[1]>best[1] then continue; fi;
        trial:=ACJointCore(cols,choices,key,block,depth+1);
        if trial<>fail and (best=fail or trial<best) then best:=trial; fi;
    od;
    return best;
end;

ACJointSearch := function(cols,choices,limit,queue,solutions,at,checked)
    local rows,d,key,spent,core,first,visited,i,values,split,child,status,
          result,parts,deletions,small,c;
    rows:=[1..Length(choices)]; d:=Length(cols);
    if IsEmpty(rows) or limit<1 or at<1 or at>Length(queue) or checked<0 or
        ForAny(choices,IsEmpty) or ForAny(cols,c->Length(c)<>Length(rows) or
            ForAny(c,v->v<0 or v>Length(rows))) or
        ForAny(Concatenation(queue,solutions),k->not IsSet(k) or not IsSubset([1..d],k)) then
        Error("invalid joint continuation");
    fi;
    visited:=NewDictionary([],true);
    for key in queue do AddDictionary(visited,key,true); od;
    spent:=0; first:=[]; status:=1;
    while at<=Length(queue) do
        key:=queue[at];
        if ForAny(solutions,s->IsSubset(key,s)) then at:=at+1; continue; fi;
        if spent>=limit then status:=2; break; fi;
        at:=at+1; spent:=spent+1; checked:=checked+1;
        core:=ACJointCore(cols,choices,key,rows,1);
        if core=fail then Add(solutions,key); continue; fi;
        if IsEmpty(first) then first:=core; fi;
        split:=false;
        for i in [1..d] do
            if i in key then continue; fi;
            values:=Filtered(cols[i]{core},x->x<>0);
            if IsEmpty(values) or ForAll(values,x->x=values[1]) then continue; fi;
            split:=true;
            child:=Union(key,[i]);
            if LookupDictionary(visited,child)<>fail or ForAny(solutions,s->IsSubset(child,s)) then
                continue;
            fi;
            AddDictionary(visited,child,true); Add(queue,child);
        od;
        if not split then status:=3; first:=core; break; fi;
    od;
    deletions:=[];
    if status=1 then
        Sort(solutions);
        for key in solutions do
            for i in key do
                small:=Difference(key,[i]);
                c:=ACJointCore(cols,choices,small,rows,1);
                if c=fail then Error("removable distinction"); fi;
                Add(deletions,c);
            od;
        od;
    fi;
    if status<>2 then queue:=[]; fi;
    if status=3 then solutions:=[]; fi;
    result:=[status,at,checked,Length(first)];
    Append(result,first);
    for parts in [queue,solutions,deletions] do
        Add(result,Length(parts));
        for key in parts do Add(result,Length(key)); Append(result,key); od;
    od;
    return result;
end;

# A proposed write, an unexplained endpoint and an ordered transition are
# distinct evidence. A read of one frame cannot answer a reversal question.
# Collect only the first representative of each exact readout definition.
ACUnclaimed := function(rows)
    local seen, reply, i, r, kind, phase, value, key;
    seen:=NewDictionary([0,0,0,0],true);
    reply:=[];
    for i in [1..Length(rows)] do
        r:=rows[i];
        if not r[1] in [1..3] or r[6]<-1 or not IsSubset([0,1],r{[7..9]}) then
            Error("invalid observation inputs");
        fi;
        kind:=0; phase:=-1; value:=r[3];
        if r[1]=1 then
            if r[7]=1 and r[4]<>r[5] and r[3]=r[4] then kind:=1; value:=r[5]; fi;
        elif r[1]=2 then
            if r[2]<>r[3] and r[8]=0 and r[9]=0 then kind:=2; fi;
        elif r[6]>=0 and r[5]<>r[2] and r[3]=r[2] then
            kind:=3; phase:=r[6]; value:=r[5];
        elif r[7]=1 and r[8]=0 and r[9]=0 and r[2]<>r[3] then
            kind:=4;
        fi;
        if kind>0 then
            key:=[kind,r[2],value,phase];
            if LookupDictionary(seen,key)=fail then
                AddDictionary(seen,key,i);
                Append(reply,[i,kind,phase,value]);
            fi;
        fi;
    od;
    return reply;
end;

# Every fact set is already bound to a physical before frame. Retain both
# an experiment and a prediction when they use the same paid action.
ACObservationAgenda := function(rows)
    local order, key, previous, selected, i;
    if ForAny(rows,r->r[1]<1 or not r[2] in [0,1] or r[3]<1 or r[4]<0 or r[5]<1) then
        Error("invalid observation proposal");
    fi;
    order:=[1..Length(rows)];
    SortBy(order,i->Concatenation(rows[i],[i]));
    selected:=[]; previous:=fail;
    for i in order do
        key:=rows[i]{[1,2]};
        if key<>previous then Add(selected,i); previous:=key; fi;
    od;
    return selected;
end;

# One indexed request against a page of different canonical values. Missing
# upper bounds remain open. Temporal readings retain order and multiplicity.
ACOrderWithin := function(a,b,kind)
    local p,x;
    if Length(a)>Length(b) then return false; fi;
    if kind=0 then return IsSubset(b,a); fi;
    if kind=1 then return a=b{[1..Length(a)]}; fi;
    p:=1;
    for x in b do
        if p>Length(a) then break; fi;
        if x=a[p] then p:=p+1; fi;
    od;
    return p>Length(a);
end;

ACOrderBounds := function(kind,reverse,rows)
    local answers,i,a,b,r,j,proof;
    if not kind in [0..2] or not reverse in [0,1] or Length(rows)<2 then Error("invalid comparison"); fi;
    for r in rows do
        if kind=0 then
            if r[2]<>fail then r[2]:=Set(r[2]); fi;
            r[1]:=Set(r[1]);
        fi;
        if r[3]=0 and r[2]<>fail and not ACOrderWithin(r[1],r[2],kind) then Error("inverted bounds"); fi;
    od;
    answers:=[];
    for i in [2..Length(rows)] do
        if reverse=0 then a:=rows[1]; b:=rows[i]; else a:=rows[i]; b:=rows[1]; fi;
        if Maximum(a[3],b[3])>0 then proof:=[-Maximum(a[3],b[3]),0];
        elif b[2]<>fail and not ACOrderWithin(a[1],b[2],kind) then
            j:=0;
            if kind=0 then
                # The first witness follows the canonical order of the source,
                # independently of the temporary integer labels.
                j:=Minimum(Difference(a[1],b[2]));
            fi;
            proof:=[1,j];
        elif kind=1 and not ACOrderWithin(a[1],b[1],1) and not ACOrderWithin(b[1],a[1],1) then
            proof:=[2,PositionProperty([1..Minimum(Length(a[1]),Length(b[1]))],x->a[1][x]<>b[1][x])];
        elif a[2]<>fail and ACOrderWithin(a[2],b[1],kind) then proof:=[3,0];
        else proof:=[0,0]; fi;
        Append(answers,proof);
    od;
    return answers;
end;

# Transitive reduction on distinct closed readings, only when a generating
# graph is requested. Restrict to the rarest common posting before comparing.
ACOrderCovers := function(kind,rows)
    local postings,sorted,i,a,x,ids,candidates,minimal,j,answer;
    if not kind in [0..2] then Error("invalid order kind"); fi;
    if kind=0 then rows:=List(rows,Set); fi;
    if Length(Set(rows))<>Length(rows) then Error("unquotiented readings"); fi;
    sorted:=SortedList([1..Length(rows)],function(a,b)
        return [Length(rows[a]),a]<[Length(rows[b]),b];
    end);
    postings:=[]; answer:=[];
    for i in sorted do
        for x in Set(rows[i]) do
            if x<1 then Error("invalid order atom"); fi;
            if not IsBound(postings[x]) then postings[x]:=[]; fi;
            Add(postings[x],i);
        od;
    od;
    for i in sorted do
        a:=rows[i]; candidates:=sorted;
        for x in a do
            ids:=postings[x];
            if Length(ids)<Length(candidates) then candidates:=ids; fi;
        od;
        minimal:=[];
        for j in candidates do
            if Length(rows[j])>Length(a) and ACOrderWithin(a,rows[j],kind)
               and not ForAny(minimal,k->ACOrderWithin(rows[k],rows[j],kind)) then
                Add(minimal,j); Append(answer,[i,j]);
            fi;
        od;
    od;
    return answer;
end;

# Inclusive intervals use the declared distance unit. Keep signed gaps even
# for overlapping boxes. A negative gap alone proves no occupied-cell contact.
ACMeasureIntervals := function(rows)
    local result,r,a,b,u,axis,side,k,gap;
    result:=[];
    for r in rows do
        axis:=r[1]; u:=r[2]; a:=r{[3..6]}; b:=r{[7..10]};
        if not axis in [1,2] or u<1 or ForAny([1,2],k->a[k]>a[k+2] or b[k]>b[k+2]) then
            Error("invalid spatial observation");
        fi;
        side:=0;
        if a[axis+2]<b[axis] then side:=-1;
        elif a[axis]>b[axis+2] then side:=1; fi;
        k:=3-axis;
        gap:=Maximum(b[k]-a[k+2],a[k]-b[k+2])-u;
        Append(result,[side,gap,a[1]-b[1],a[2]-b[2],a[3]-a[1]+u,a[4]-a[2]+u]);
    od;
    return result;
end;

# Only occupied coordinates sharing a line are relevant. Sweep both sorted
# supports once. Never form the Cartesian product of pixels.
ACOccupiedGap := function(rows)
    local gap,a,b,i,j,r;
    gap:=fail;
    for r in rows do
        a:=Set(r[1]); b:=Set(r[2]); i:=1; j:=1;
        while i<=Length(a) and j<=Length(b) do
            if a[i]=b[j] then return [-1]; fi;
            if gap=fail or AbsInt(a[i]-b[j])-1<gap then gap:=AbsInt(a[i]-b[j])-1; fi;
            if a[i]<b[j] then i:=i+1; else j:=j+1; fi;
        od;
    od;
    if gap=fail then Error("missing common line"); fi;
    return [gap];
end;

# A negative ordinal is already observed by the active frontier. Repeated
# positive ordinals share one readout but never share owners or evidence.
ACNumericRoles := function(labels)
    local result,seen,i,x;
    result:=[]; seen:=[];
    for i in [1..Length(labels)] do
        x:=labels[i];
        if x=0 or AbsInt(x)>Length(labels) then Error("unknown scalar template"); fi;
        if x>0 and not IsBound(seen[x]) then Add(result,i); fi;
        seen[AbsInt(x)]:=true;
    od;
    return result;
end;
