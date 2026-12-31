# SPDX-License-Identifier: GPL-2.0-or-later
# Repeated, disconnected and transitively linked parallel arrows.
gap> START_TEST( "explicit coequalizer" );
gap> LoadPackage( "FinSetsForCAP", false );
true
gap> cqSource := FinSet1( 3 );;
gap> cqTarget := FinSet1( 4 );;
gap> cqLegs := List( [ [ 1, 2, 3 ], [ 4, 3, 4 ] ], x -> MapOfFinSets( cqSource, x, cqTarget ) );;
gap> cqProjection := ProjectionOntoCoequalizer( cqLegs );;
gap> AsList( cqProjection ) = [ 1, 1, 1, 1 ];
true
gap> PreCompose( cqLegs[1], cqProjection ) = PreCompose( cqLegs[2], cqProjection );
true
gap> cqTwo := FinSet( 2 );;
gap> cqSix := FinSet( 6 );;
gap> cqLegs := List( [ [ 0, 1 ], [ 3, 2 ], [ 3, 3 ] ], x -> MapOfFinSets( cqTwo, x, cqSix ) );;
gap> cqProjection := ProjectionOntoCoequalizer( cqLegs );;
gap> AsList( cqProjection ) = [ 0, 0, 0, 0, 1, 2 ];
true
gap> ForAll( cqLegs, f -> PreCompose( f, cqProjection ) = PreCompose( cqLegs[1], cqProjection ) );
true
gap> cqTest := MapOfFinSets( cqSix, [ 0, 0, 0, 0, 1, 0 ], cqTwo );;
gap> cqFactor := UniversalMorphismFromCoequalizer( cqLegs, cqTest );;
gap> AsList( cqFactor ) = [ 0, 1, 0 ] and PreCompose( cqProjection, cqFactor ) = cqTest;
true
gap> SKELETAL_FIN_SETS_ExplicitCoequalizer( 3, [ [ ], [ ] ] ) = [ [ 0 ], [ 1 ], [ 2 ] ];
true
gap> SKELETAL_FIN_SETS_ExplicitCoequalizer( 0, [ [ ], [ ] ] ) = [ ];
true
gap> STOP_TEST( "explicit coequalizer" );
