from collections.abc import Collection,Iterable
from dataclasses import dataclass
from datetime import date
from fractions import Fraction
from typing import Final
from pipeline.escrow import EscrowInstruction
from pipeline.devnet import DevnetSignature,DevnetTransaction,demo_criterion
from pipeline.jev import Automation,Decided,JevTask,Kind
from pipeline.label import FrozenTemplate,core_keys
from pipeline.phase import CriterionResult,GateCleared,GateReport,HumanSignOff,Owner,Task,clear_gate
from pipeline.phase0_frame import Phase0Frame
from pipeline.phase1_discover import FcaAuthorisation
from pipeline.result import Result,build
from pipeline.validation import Check,count_distinct_texts,failed_checks,is_blank,is_sha256_hex,require
GATE_ROUND:Final=3
MIN_GATE_ROUND_PARTICIPANTS:Final=8
CORE_CORRECT_BAR:Final=Fraction(70,100)
RISK_STATEMENT_TASK:Final=JevTask(name='risk-statement-specific',kind=Kind.YES_NO,options=(True,False),automation=Automation.WHEN_VALIDATED)
def comprehension_task_name(item_key:str)->str:return f"comprehension:{item_key}"
def comprehension_task(item_key:str)->JevTask[bool]:return JevTask(name=comprehension_task_name(item_key),kind=Kind.YES_NO,options=(True,False),automation=Automation.WHEN_VALIDATED)
@dataclass(frozen=True,kw_only=True)
class Walkthrough:
	officer:str;firm:FcaAuthorisation;held_on:date;recorded_by:HumanSignOff
	def __post_init__(self)->None:require(walkthrough_problems(self.officer))
	@classmethod
	def create(cls,*,officer:str,firm:FcaAuthorisation,held_on:date,recorded_by:HumanSignOff)->'Result[Walkthrough]':return build(walkthrough_problems(officer),lambda:cls(officer=officer,firm=firm,held_on=held_on,recorded_by=recorded_by))
def walkthrough_problems(officer:str)->tuple[str,...]:return failed_checks(Check(not is_blank(officer),"a walkthrough needs the compliance officer's name"))
@dataclass(frozen=True,kw_only=True)
class ComprehensionAnswer:
	interview_round:int;participant:str;item_key:str;template_hash:str;score:Decided[bool]|None
	def __post_init__(self)->None:require(answer_problems(self.interview_round,self.participant,self.item_key,self.template_hash,self.score))
	@classmethod
	def create(cls,*,interview_round:int,participant:str,item_key:str,template_hash:str,score:Decided[bool]|None)->'Result[ComprehensionAnswer]':return build(answer_problems(interview_round,participant,item_key,template_hash,score),lambda:cls(interview_round=interview_round,participant=participant,item_key=item_key,template_hash=template_hash,score=score))
def answer_problems(interview_round:int,participant:str,item_key:str,template_hash:str,score:Decided[bool]|None)->tuple[str,...]:return failed_checks(Check(1<=interview_round<=GATE_ROUND,f"rounds run from 1 to {GATE_ROUND}, got {interview_round}"),Check(not is_blank(participant),'an answer needs a participant'),Check(is_sha256_hex(template_hash),'the template hash must be 64 lowercase hex characters'),Check(score is None or score.task==comprehension_task_name(item_key),f"the score must come from {comprehension_task_name(item_key)!r}"))
@dataclass(frozen=True,kw_only=True)
class Phase3Evidence:walkthrough:Walkthrough|None;demo_transactions:tuple[DevnetTransaction[EscrowInstruction],...];confirmed_on_devnet:frozenset[DevnetSignature];frozen_label:FrozenTemplate|None;comprehension:tuple[ComprehensionAnswer,...]
class Phase3Prototype:
	number:Final=3;name:Final='Prototype & label';goal:Final='A devnet flow that works end to end, and a label ordinary people understand.';when:Final='Weeks 4–12';tasks:Final[tuple[Task,...]]=(Task(Owner.CODE,'Build the SAS eligibility schema, with the credential held by the partner'),Task(Owner.CODE,'Build the escrow instructions: '+' / '.join(i.value for i in EscrowInstruction)+'. Finalize only records the outcome; cancel can only lead to refunds'),Task(Owner.CODE,"Build the share-mirror token: Token-2022 with NonTransferable, PermanentDelegate and metadata, including the label's hash"),Task(Owner.CODE,'Build the investor UI, operator console, and a public page showing the live amount raised'),Task(Owner.LLM,'Draft the program code, tests, fuzz harnesses, front end, label templates and plain-language rewrites'),Task(Owner.JEV,'Score free-text comprehension answers against the rubric'),Task(Owner.JEV,"Rate issuers' risk statements as specific or boilerplate"),Task(Owner.CODE,'Put the on-chain facts on the label and run the invariant tests'),Task(Owner.HUMANS,'Two-person review of all program code'),Task(Owner.HUMANS,f"Run 2–{GATE_ROUND} rounds of label comprehension interviews, 8–12 participants each"),Task(Owner.HUMANS,'Freeze the label wording'))
	def __init__(self,after:GateCleared[Phase0Frame])->None:self.after=after
	def clear(self,evidence:Phase3Evidence,sign_off:HumanSignOff)->'Result[GateCleared[Phase3Prototype]]':return clear_gate(self,evidence,sign_off)
	def evaluate_gate(self,evidence:Phase3Evidence)->GateReport:return GateReport(phase_number=self.number,criteria=(walkthrough_done(evidence.walkthrough),demo_criterion(what='escrow instruction',every=tuple(EscrowInstruction),claimed=evidence.demo_transactions,confirmed=evidence.confirmed_on_devnet),comprehension_passes(evidence.comprehension,evidence.frozen_label)))
def walkthrough_done(walkthrough:Walkthrough|None)->CriterionResult:
	criterion="A partner's compliance officer has walked through the devnet demo"
	if walkthrough is None:return CriterionResult(criterion=criterion,met=False,detail='no walkthrough recorded')
	return CriterionResult(criterion=criterion,met=True,detail=f"{walkthrough.officer} (FRN {walkthrough.firm.frn}), {walkthrough.held_on.isoformat()}")
COMPREHENSION_CRITERION:Final=f"At least {CORE_CORRECT_BAR:.0%} of round-{GATE_ROUND} answers on core label items are correct"
def comprehension_passes(answers:Iterable[ComprehensionAnswer],frozen:FrozenTemplate|None)->CriterionResult:
	if frozen is None:return CriterionResult(criterion=COMPREHENSION_CRITERION,met=False,detail='label wording not frozen yet')
	return comprehension_result(gate_answers(answers,frozen))
def gate_answers(answers:Iterable[ComprehensionAnswer],frozen:FrozenTemplate)->list[ComprehensionAnswer]:core=core_keys(frozen.template);return[a for a in answers if a.interview_round==GATE_ROUND and a.template_hash==frozen.hash and a.item_key in core]
def comprehension_result(answers:Collection[ComprehensionAnswer])->CriterionResult:participants=count_distinct_texts(a.participant for a in answers);unscored=sum(a.score is None for a in answers);share=correct_share(answers);return CriterionResult(criterion=COMPREHENSION_CRITERION,met=participants>=MIN_GATE_ROUND_PARTICIPANTS and unscored==0 and share>=CORE_CORRECT_BAR,detail=f"{float(share):.0%} correct from {participants} participants; {unscored} answers unscored")
def correct_share(answers:Collection[ComprehensionAnswer])->Fraction:correct=sum(a.score is not None and a.score.label for a in answers);return Fraction(correct,len(answers))if answers else Fraction(0)