from collections.abc import Collection,Iterable,Sequence
from dataclasses import dataclass
from datetime import date
from enum import Enum
from typing import Final
from pipeline.escrow import EscrowInstruction
from pipeline.devnet import DevnetSignature,DevnetTransaction,demo_criterion
from pipeline.phase import CriterionResult,GateCleared,GateReport,HumanSignOff,Owner,Task,clear_gate
from pipeline.result import Result,build
from pipeline.stakeholders import StakeholderGroup
from pipeline.validation import Check,count_distinct_texts,failed_checks,is_blank,require
MIN_HYPOTHESES:Final=10
MIN_BOOKED_CONVERSATIONS:Final=5
class KillIf(Enum):BELOW='below';ABOVE='above'
@dataclass(frozen=True,kw_only=True)
class KillMetric:
	measure:str;kill_if:KillIf;threshold:float;deadline_week:int
	def __post_init__(self)->None:require(kill_metric_problems(self.measure,self.deadline_week))
	@classmethod
	def create(cls,*,measure:str,kill_if:KillIf,threshold:float,deadline_week:int)->'Result[KillMetric]':return build(kill_metric_problems(measure,deadline_week),lambda:cls(measure=measure,kill_if=kill_if,threshold=threshold,deadline_week=deadline_week))
	def is_triggered(self,observed:float)->bool:
		if self.kill_if is KillIf.BELOW:return observed<self.threshold
		return observed>self.threshold
def kill_metric_problems(measure:str,deadline_week:int)->tuple[str,...]:return failed_checks(Check(not is_blank(measure),'a kill metric needs a named measure'),Check(deadline_week>=0,f"deadline week cannot be negative, got {deadline_week}"))
@dataclass(frozen=True)
class Hypothesis:
	statement:str;kill_metric:KillMetric
	def __post_init__(self)->None:require(hypothesis_problems(self.statement))
	@classmethod
	def create(cls,statement:str,kill_metric:KillMetric)->'Result[Hypothesis]':return build(hypothesis_problems(statement),lambda:cls(statement,kill_metric))
def hypothesis_problems(statement:str)->tuple[str,...]:return failed_checks(Check(not is_blank(statement),'a hypothesis needs a statement'))
@dataclass(frozen=True)
class HypothesesLedger:
	hypotheses:tuple[Hypothesis,...]
	def __post_init__(self)->None:require(ledger_problems(self.hypotheses))
	@classmethod
	def create(cls,hypotheses:Sequence[Hypothesis])->'Result[HypothesesLedger]':return build(ledger_problems(hypotheses),lambda:cls(tuple(hypotheses)))
def ledger_problems(hypotheses:Collection[Hypothesis])->tuple[str,...]:return failed_checks(Check(len(hypotheses)>=MIN_HYPOTHESES,f"a ledger needs at least {MIN_HYPOTHESES} hypotheses, got {len(hypotheses)}"),Check(count_distinct_texts(h.statement for h in hypotheses)==len(hypotheses),'hypothesis statements must be distinct'))
@dataclass(frozen=True)
class AgreedLedger:ledger:HypothesesLedger;sign_off:HumanSignOff
@dataclass(frozen=True)
class BookedConversation:
	contact:str;group:StakeholderGroup;scheduled_for:date
	def __post_init__(self)->None:require(booking_problems(self.contact))
	@classmethod
	def create(cls,contact:str,group:StakeholderGroup,scheduled_for:date)->'Result[BookedConversation]':return build(booking_problems(contact),lambda:cls(contact,group,scheduled_for))
def booking_problems(contact:str)->tuple[str,...]:return failed_checks(Check(not is_blank(contact),'a booking needs a named contact'))
@dataclass(frozen=True,kw_only=True)
class Phase0Evidence:agreed_ledger:AgreedLedger|None;booked_conversations:tuple[BookedConversation,...];demo_transactions:tuple[DevnetTransaction[EscrowInstruction],...];confirmed_on_devnet:frozenset[DevnetSignature]
class Phase0Frame:
	number:Final=0;name:Final='Frame';goal:Final='Turn the problem into testable hypotheses, and build a devnet prototype to show in interviews.';when:Final='Today (hackathon), 1–2 days';tasks:Final[tuple[Task,...]]=(Task(Owner.LLM,'Draft the problem brief'),Task(Owner.LLM,f"Draft a hypotheses ledger: ≥{MIN_HYPOTHESES} hypotheses, each with a kill metric"),Task(Owner.LLM,'Draft an assumption map'),Task(Owner.LLM,'Draft a value-chain map'),Task(Owner.JEV,'Pin the version to jev-1.13.0'),Task(Owner.JEV,'Define the question sets for later phases'),Task(Owner.CODE,'Set up the repo, with logging of every model call'),Task(Owner.CODE,'Build the devnet prototype: '+' / '.join(i.value for i in EscrowInstruction)+', with a mock eligibility record'),Task(Owner.CODE,'Create a Token-2022 mint with the NonTransferable and PermanentDelegate extensions'),Task(Owner.CODE,'Write LiteSVM tests for the core invariants'),Task(Owner.HUMANS,'Choose the hypotheses and kill metrics'),Task(Owner.HUMANS,'Run a 30-minute pre-mortem'),Task(Owner.HUMANS,'Run 3–5 hallway interviews on a paper label: fictional company, no real money, consent given'),Task(Owner.HUMANS,f"Book ≥{MIN_BOOKED_CONVERSATIONS} discovery conversations"))
	def clear(self,evidence:Phase0Evidence,sign_off:HumanSignOff)->'Result[GateCleared[Phase0Frame]]':return clear_gate(self,evidence,sign_off)
	def evaluate_gate(self,evidence:Phase0Evidence)->GateReport:return GateReport(phase_number=self.number,criteria=(ledger_agreed(evidence.agreed_ledger),conversations_booked(b.contact for b in evidence.booked_conversations),demo_criterion(what='escrow instruction',every=tuple(EscrowInstruction),claimed=evidence.demo_transactions,confirmed=evidence.confirmed_on_devnet)))
def ledger_agreed(agreed:AgreedLedger|None)->CriterionResult:
	criterion='Hypotheses ledger agreed'
	if agreed is None:return CriterionResult(criterion=criterion,met=False,detail='no signed-off ledger yet')
	return CriterionResult(criterion=criterion,met=True,detail=f"{len(agreed.ledger.hypotheses)} hypotheses, signed off by {agreed.sign_off.signer}")
def conversations_booked(contacts:Iterable[str])->CriterionResult:distinct=count_distinct_texts(contacts);return CriterionResult(criterion=f"At least {MIN_BOOKED_CONVERSATIONS} discovery conversations booked",met=distinct>=MIN_BOOKED_CONVERSATIONS,detail=f"{distinct} distinct contacts booked")