import re
from collections.abc import Collection,Container,Iterable,Mapping,Sequence
from dataclasses import dataclass
from enum import Enum,IntEnum
from typing import Final
from pipeline.jev import GOLD_SET_SIZE,Automation,Decided,JevTask,Kind,TaskValidation
from pipeline.phase import CriterionResult,GateCleared,GateReport,HumanSignOff,Owner,Task,clear_gate
from pipeline.phase0_frame import KillIf,KillMetric,Phase0Frame
from pipeline.result import Result,build
from pipeline.stakeholders import StakeholderGroup
from pipeline.validation import Check,failed_checks,is_blank,name_key,require
MIN_CODED_INTERVIEWS:Final=40
PAIN_TOP_RANK:Final=3
MIN_FIRMS_PAIN_IN_TOP:Final=3
MIN_FIRMS_AT_RUNG_4:Final=2
MIN_OPERATORS_FOR_KILL_TEST:Final=8
class Rung(IntEnum):COMPLIMENTS=1;STATED_INTEREST=2;COMPLIANCE_FOLLOW_UP=3;SHARED_INTERNAL_DATA=4;SIGNED_LOI=5;PILOT_AGREEMENT=6
HUMAN_CONFIRMS_FROM:Final=Rung.SHARED_INTERNAL_DATA
LADDER_TASK:Final=JevTask(name='evidence-ladder',kind=Kind.CHOICE,options=tuple(Rung),automation=Automation.WHEN_VALIDATED)
OPERATOR_KILL_METRIC:Final=KillMetric(measure='operators at rung 3 or above',kill_if=KillIf.BELOW,threshold=2,deadline_week=8)
PIVOT_OPTIONS:Final=('Change the output to public goods: the route map and the label standard','Move to a US partner under Reg CF, the US crowdfunding exemption')
class KillTestOutcome(Enum):CONTINUE='continue';PENDING='pending';UNDERSAMPLED='undersampled';PIVOT='pivot'
@dataclass(frozen=True,kw_only=True)
class Target:
	group:StakeholderGroup;fewest:int;most:int
	def __post_init__(self)->None:require(failed_checks(Check(0<=self.fewest<=self.most,f"bad target range {self.fewest}-{self.most}")))
@dataclass(frozen=True,kw_only=True)
class FcaAuthorisation:
	frn:str;checked_by:HumanSignOff
	def __post_init__(self)->None:require(frn_problems(self.frn))
	@classmethod
	def create(cls,*,frn:str,checked_by:HumanSignOff)->'Result[FcaAuthorisation]':return build(frn_problems(frn),lambda:cls(frn=frn,checked_by=checked_by))
def frn_problems(frn:str)->tuple[str,...]:return failed_checks(Check(re.fullmatch('[0-9]{6,7}',frn)is not None,f"an FRN is 6 or 7 digits, got {frn!r}"))
@dataclass(frozen=True,kw_only=True)
class Contact:
	name:str;group:StakeholderGroup;authorisation:FcaAuthorisation|None
	def __post_init__(self)->None:require(contact_problems(self.name))
	@classmethod
	def create(cls,*,name:str,group:StakeholderGroup,authorisation:FcaAuthorisation|None)->'Result[Contact]':return build(contact_problems(name),lambda:cls(name=name,group=group,authorisation=authorisation))
def contact_problems(name:str)->tuple[str,...]:return failed_checks(Check(not is_blank(name),'a contact needs a name'))
@dataclass(frozen=True)
class Codebook:
	questions:tuple[str,...]
	def __post_init__(self)->None:require(codebook_problems(self.questions))
	@classmethod
	def create(cls,questions:Sequence[str])->'Result[Codebook]':return build(codebook_problems(questions),lambda:cls(tuple(questions)))
def codebook_problems(questions:Sequence[str])->tuple[str,...]:return failed_checks(Check(bool(questions),'a codebook needs at least one question'),Check(len(set(questions))==len(questions),'codebook questions must be distinct'))
@dataclass(frozen=True)
class Interview:
	contact:str;segments:tuple[str,...]
	def __post_init__(self)->None:require(interview_problems(self.contact,self.segments))
	@classmethod
	def create(cls,*,contact:str,segments:Sequence[str])->'Result[Interview]':return build(interview_problems(contact,segments),lambda:cls(contact,tuple(segments)))
def interview_problems(contact:str,segments:Sequence[str])->tuple[str,...]:return failed_checks(Check(not is_blank(contact),'an interview needs a contact'),Check(bool(segments),'an interview needs at least one transcript segment'),Check(len(set(segments))==len(segments),'segment ids must be distinct'))
@dataclass(frozen=True)
class PainRanking:
	contact:str;rank:int
	def __post_init__(self)->None:require(ranking_problems(self.rank))
	@classmethod
	def create(cls,contact:str,rank:int)->'Result[PainRanking]':return build(ranking_problems(rank),lambda:cls(contact,rank))
def ranking_problems(rank:int)->tuple[str,...]:return failed_checks(Check(rank>=1,f"a rank starts at 1, got {rank}"))
@dataclass(frozen=True)
class LadderScore:
	decision:Decided[Rung]
	def __post_init__(self)->None:require(ladder_problems(self.decision.label,self.decision.by))
	@classmethod
	def create(cls,decision:Decided[Rung])->'Result[LadderScore]':return build(ladder_problems(decision.label,decision.by),lambda:cls(decision))
	@property
	def contact(self)->str:return self.decision.item
	@property
	def rung(self)->Rung:return self.decision.label
def ladder_problems(rung:Rung,by:TaskValidation[Rung]|HumanSignOff)->tuple[str,...]:return failed_checks(Check(rung<HUMAN_CONFIRMS_FROM or isinstance(by,HumanSignOff),f"rung {rung.value} counts only once a human confirms it"))
@dataclass(frozen=True,kw_only=True)
class Phase1Evidence:contacts:tuple[Contact,...];interviews:tuple[Interview,...];codebook:Codebook;segment_codes:tuple[Decided[bool],...];pain_rankings:tuple[PainRanking,...];ladder:tuple[LadderScore,...];fatal_legal_blockers:tuple[str,...]
class Phase1Discover:
	number:Final=1;name:Final='Discover & validate';goal:Final='Find out whether authorised firms, founders and investors really have this problem, and what a compliance officer needs to see before saying yes.';when:Final='Weeks 1–8';targets:Final[tuple[Target,...]]=(Target(group=StakeholderGroup.OPERATOR,fewest=8,most=12),Target(group=StakeholderGroup.CORPORATE_FINANCE,fewest=5,most=8),Target(group=StakeholderGroup.FOUNDER,fewest=15,most=20),Target(group=StakeholderGroup.RETAIL_INVESTOR,fewest=15,most=20),Target(group=StakeholderGroup.LAWYER,fewest=3,most=5));tasks:Final[tuple[Task,...]]=(Task(Owner.LLM,'Transcribe interviews, with consent'),Task(Owner.LLM,'Draft interview guides'),Task(Owner.LLM,'Draft outreach'),Task(Owner.LLM,'Build a lead list from the FCA register, checked by a person'),Task(Owner.LLM,'Summarise themes'),Task(Owner.JEV,'Code each transcript segment against the codebook, one question per code'),Task(Owner.JEV,'Score each contact on the evidence ladder'),Task(Owner.HUMANS,'Run every interview'),Task(Owner.HUMANS,f"Hand-label about {GOLD_SET_SIZE} segments as a gold set and check Jev's agreement before relying on it"),Task(Owner.HUMANS,f"Confirm every contact at rung {HUMAN_CONFIRMS_FROM.value} or above"),Task(Owner.HUMANS,'Make the gate call'))
	def __init__(self,after:GateCleared[Phase0Frame])->None:self.after=after
	def clear(self,evidence:Phase1Evidence,sign_off:HumanSignOff)->'Result[GateCleared[Phase1Discover]]':return clear_gate(self,evidence,sign_off)
	def evaluate_gate(self,evidence:Phase1Evidence)->GateReport:firms=frn_index(evidence.contacts);return GateReport(phase_number=self.number,criteria=(interviews_coded(evidence.interviews,evidence.codebook,evidence.segment_codes),firms_ranking_pain_high(evidence.pain_rankings,firms),firms_at_rung_4(evidence.ladder,firms),no_fatal_legal_blocker(evidence.fatal_legal_blockers)))
	def evaluate_kill_test(self,*,contacts:Iterable[Contact],ladder:Collection[LadderScore],week:int)->KillTestOutcome:operators=frn_index(c for c in contacts if c.group is StakeholderGroup.OPERATOR);return kill_test(operators_engaged=len(firms_named((s.contact for s in ladder),operators)),operators_at_rung_3=len(firms_named((s.contact for s in ladder if s.rung>=Rung.COMPLIANCE_FOLLOW_UP),operators)),week=week)
def frn_index(contacts:Iterable[Contact])->dict[str,str]:return{name_key(c.name):c.authorisation.frn for c in contacts if c.authorisation is not None}
def firms_named(names:Iterable[str],frn_by_name:Mapping[str,str])->set[str]:return{frn_by_name[key]for key in map(name_key,names)if key in frn_by_name}
def interviews_coded(interviews:Iterable[Interview],codebook:Codebook,codes:Iterable[Decided[bool]])->CriterionResult:decided={(code.item,code.task)for code in codes};coded={i.segments for i in interviews if is_fully_coded(i.segments,codebook,decided)};return CriterionResult(criterion=f"At least {MIN_CODED_INTERVIEWS} interviews coded",met=len(coded)>=MIN_CODED_INTERVIEWS,detail=f"{len(coded)} interviews fully coded")
def is_fully_coded(segments:Iterable[str],codebook:Codebook,decided:Container[tuple[str,str]])->bool:return all((s,q)in decided for s in segments for q in codebook.questions)
def firms_ranking_pain_high(rankings:Iterable[PainRanking],frn_by_name:Mapping[str,str])->CriterionResult:firms=firms_named((r.contact for r in rankings if r.rank<=PAIN_TOP_RANK),frn_by_name);return CriterionResult(criterion=f"At least {MIN_FIRMS_PAIN_IN_TOP} authorised firms rank the pain in their top {PAIN_TOP_RANK}",met=len(firms)>=MIN_FIRMS_PAIN_IN_TOP,detail=f"{len(firms)} authorised firms")
def firms_at_rung_4(ladder:Iterable[LadderScore],frn_by_name:Mapping[str,str])->CriterionResult:firms=firms_named((s.contact for s in ladder if s.rung>=Rung.SHARED_INTERNAL_DATA),frn_by_name);return CriterionResult(criterion=f"At least {MIN_FIRMS_AT_RUNG_4} authorised firms reach rung 4",met=len(firms)>=MIN_FIRMS_AT_RUNG_4,detail=f"{len(firms)} authorised firms, each confirmed by a human")
def no_fatal_legal_blocker(blockers:Collection[str])->CriterionResult:return CriterionResult(criterion='No fatal legal blocker',met=not blockers,detail='; '.join(blockers)if blockers else'none recorded')
def kill_test(*,operators_engaged:int,operators_at_rung_3:int,week:int)->KillTestOutcome:
	if not OPERATOR_KILL_METRIC.is_triggered(operators_at_rung_3):return KillTestOutcome.CONTINUE
	if week<OPERATOR_KILL_METRIC.deadline_week:return KillTestOutcome.PENDING
	if operators_engaged<MIN_OPERATORS_FOR_KILL_TEST:return KillTestOutcome.UNDERSAMPLED
	return KillTestOutcome.PIVOT