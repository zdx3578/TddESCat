# SPDX-License-Identifier: GPL-2.0-or-later
InstallGlobalFunction( SKELETAL_FIN_SETS_ExplicitCoequalizer,
  function ( s, D )
    local parent, sizes, root, j, i, a, b, swap, classes;

    # The maps use zero-based labels. Use one-based indices internally.
    parent := [ 1 .. s ];
    sizes := ListWithIdenticalEntries( s, 1 );
    root := function ( r )
        while parent[r] <> r do
            parent[r] := parent[parent[r]];
            r := parent[r];
        od;
        return r;
    end;

    # In each column the first image generates all required identifications
    # with the other images. Process every column, including late bridges.
    for j in [ 2 .. Length( D ) ] do
        for i in [ 1 .. Length( D[1] ) ] do
            a := root( D[1][i] + 1 );
            b := root( D[j][i] + 1 );
            if a <> b then
                if sizes[a] < sizes[b] then
                    swap := a;
                    a := b;
                    b := swap;
                fi;
                parent[b] := a;
                sizes[a] := sizes[a] + sizes[b];
            fi;
        od;
    od;

    # Retain isolated labels and the original sorted list-of-sets convention.
    classes := List( [ 1 .. s ], i -> [ ] );
    for i in [ 1 .. s ] do
        Add( classes[root( i )], i - 1 );
    od;
    return Set( Filtered( classes, c -> not IsEmpty( c ) ) );

end );
