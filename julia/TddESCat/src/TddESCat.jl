module TddESCat

using TOML
using SHA
using OpenSSL_jll: libcrypto
using Dates
import CodecZlib
import HTTP
import JSON
import Preferences

include("Config.jl")
include("PublicAPI.jl")
include("RunStore.jl")
include("DeclarationColumns.jl")
include("Compression.jl")
include("ReuseAnalysis.jl")
include("ExecutionTrace.jl")
include("ComputeBridge.jl")
include("FactorRankAdapter.jl")
include("ConstraintAdapter.jl")
include("Evidence.jl")
include("ActionConfirmation.jl")
include("ComputeCapabilities.jl")
include("Contexts.jl")
include("Grounding.jl")
include("PhaseCheck.jl")
include("CategoryBackend.jl")
include("ConceptTerms.jl")
include("OpenRelationPrograms.jl")
include("ConceptIdentity.jl")
include("Schemas.jl")
include("StitchCodec.jl")
include("KnowledgeDependencies.jl")
include("KnowledgeAdmission.jl")
include("Library.jl")
include("StitchBridge.jl")
include("Mechanisms.jl")
include("DiscoveryMethods.jl")
include("DiscoveryRoleMethods.jl")
include("BindingMethods.jl")
include("MethodOrder.jl")
include("MeterRoleProjection.jl")
include("Measurement.jl")
include("NumericRelevance.jl")
include("LocalEffects.jl")
include("ClickBindingEvidence.jl")
include("JointMechanisms.jl")
include("GuardRepair.jl")
include("Revision.jl")
include("ExperimentDesign.jl")
include("AssociationScheduler.jl")
include("InformationMeasures.jl")
include("PublicFrontier.jl")
include("VisualFields.jl")
include("RelationSemantics.jl")
include("SpatialLearning.jl")
include("SceneMemory.jl")
include("ContactLearning.jl")
include("GoalLearning.jl")
include("InterventionLearning.jl")
include("MeterDynamics.jl")
include("VisualControl.jl")
include("ProjectionRevision.jl")
include("EndpointTransforms.jl")
include("TransitionConditions.jl")
include("TransitionExperiments.jl")
include("EffectConfirmation.jl")
include("RelationTasks.jl")
include("ReceiptDimensions.jl")
include("ReadRouting.jl")
include("JointRefinements.jl")
include("ResponseOperators.jl")
include("SlotProbes.jl")
include("PermutationPlans.jl")
include("JointRoleBinding.jl")
include("RoleBindingExperiments.jl")
include("ControlQualifications.jl")
include("SpatialReplication.jl")
include("ScopeRotation.jl")
include("PermutationRoutes.jl")
include("MotionPriority.jl")
include("ActionAgenda.jl")
include("QuestionContracts.jl")
include("EffectConditions.jl")
include("ActionDependencies.jl")
include("EffectAlternatives.jl")
include("InterventionClosure.jl")
include("GalleyAdapter.jl")
include("RelationQueries.jl")
include("RelationExecution.jl")
include("ReceiptRelations.jl")
include("ActionObjectEvidence.jl")
include("AssociationIndex.jl")
include("OrderRebinding.jl")
include("RoleVectors.jl")
include("RoleFunctions.jl")
include("OrderTransfer.jl")
include("OrderKnowledge.jl")
include("RoleTransitions.jl")
include("ContrastDimensions.jl")
include("ConceptAlgebra.jl")
include("TypedRelationConstruction.jl")
include("ConceptConstruction.jl")
include("ScopedClaims.jl")
include("RoleRebinding.jl")
include("UnclaimedObservations.jl")
include("MemberConcepts.jl")
include("MemberRevisions.jl")
include("MemberMethods.jl")
include("MemberMotion.jl")
include("MechanismLearning.jl")
include("DeclarationProjection.jl")
include("CalculationMethods.jl")
include("MechanismPrediction.jl")
include("RevisionTerms.jl")
include("OnlineStartup.jl")
include("OnlineSession.jl")
include("SequenceCorpus.jl")
include("ProgramSemantics.jl")
include("PolicySemantics.jl")
include("PolicyConditions.jl")
include("RelationPolicies.jl")
include("CircuitLearning.jl")
include("RelationLearning.jl")
include("Plan.jl")
include("PolicyConflictDimensions.jl")
include("PlanningAdapter.jl")
include("LiftConflicts.jl")
include("QueryAbstraction.jl")
include("RecursiveDiscovery.jl")
include("GeneratorExtension.jl")
include("BranchSynthesis.jl")
include("PublicFamilyPlanning.jl")
include("ProjectedPlanning.jl")
include("DelayedDistinctions.jl")
include("ContextExperiments.jl")
include("ActionCategory.jl")
include("ConditionalHistory.jl")
include("GoalWriteSupport.jl")
include("GoalProducerAudit.jl")
include("GoalRegression.jl")
include("WindowDiagnosis.jl")
include("JointRoleMethods.jl")
include("CognitiveStore.jl")
include("OnlineDriver.jl")
include("SpatialSession.jl")
using .OnlineDriver: run_online_recorded!

const PRECOMPILE_ONLINE = Preferences.@load_preference("precompile_online",false)

function precompile_online_methods()
    entry = NamedTuple{(:event,:observation),Tuple{Dict{String,Any},PublicObservation}}
    options = NamedTuple{(:knowledge,:frozen,:backends),Tuple{OnlineKnowledge,Bool,Dict{String,ComputeWorker}}}
    return precompile(Tuple{typeof(Core.kwcall),options,typeof(run_online!),Recorder,entry,RunConfig,String})
end

if PRECOMPILE_ONLINE && ccall(:jl_generating_output,Cint,()) == 1
    precompile_online_methods()
end

export load_run_config, open_client, list_games, screen_click, with_run, Recorder
export open_scorecard!, reset!, submit_action!, close_scorecard!, recover_run, replay_run!

export Window, PixelSource, crop_frame, embed_point, color_components, support_candidates
export correspondence_candidates, ground_event, scene_transform_candidates, check_available
export support_graph, match_pattern, glue_patterns, glue_matches, check_schema_map
export ConceptTerm, Literal, Slot, Parameter, Call, Primitive, infer_term, evidence_signature
export historical_program, render_term, schema_context

export LibrarySnapshot, freeze_stitch_job, read_stitch_rounds, publish_library

end

