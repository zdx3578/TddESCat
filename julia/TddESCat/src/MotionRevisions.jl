"""Reconstruct movement commitments from the authorized prefix.

A support, its internal assignment and the command responsible for a
displacement are different queries. A fitted answer never grants control.
"""
module MotionRevisions
import ..TddESCat as T
const D=T.GeneratedReads
const N=T.NativeActionCategory
const G=T.GeneratedRoutes
const Point=NTuple{2,Int}
const Command=NTuple{3,Int}
const ZERO=(0,0)
const VERSION=2

include("RevisionConstraints.jl")
include("GuardChoices.jl")
include("MotionEquations.jl")
include("MotionDomains.jl")
include("MotionEvidence.jl")
include("MotionParts.jl")
include("MotionComposition.jl")
include("MemberResponses.jl")
include("MotionDiagnosis.jl")
include("MotionPrograms.jl")
include("MotionRelations.jl")
include("ReconstructedImages.jl")
end
