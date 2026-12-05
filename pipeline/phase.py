from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from functools import cached_property
from typing import Any,Protocol
from pipeline.result import Result,build
from pipeline.validation import Check,failed_checks,is_blank,require
class Owner(Enum):LLM='writes';JEV='classifies';CODE='handles anything with one right answer';HUMANS='sign'
@dataclass(frozen=True)
class Task:owner:Owner;text:str
@dataclass(frozen=True)
class CriterionResult:criterion:str;met:bool;detail:str
@dataclass(frozen=True)
class GateReport:
	phase_number:int;criteria:tuple[CriterionResult,...]
	def __post_init__(self)->None:require(failed_checks(Check(bool(self.criteria),'a gate needs at least one criterion')))
	@property
	def passed(self)->bool:return all(criterion.met for criterion in self.criteria)
	@property
	def unmet(self)->tuple[CriterionResult,...]:return tuple(criterion for criterion in self.criteria if not criterion.met)
@dataclass(frozen=True)
class HumanSignOff:
	signer:str;signed_at:datetime
	def __post_init__(self)->None:require(sign_off_problems(self.signer,self.signed_at))
	@classmethod
	def create(cls,signer:str,signed_at:datetime)->'Result[HumanSignOff]':return build(sign_off_problems(signer,signed_at),lambda:cls(signer,signed_at))
def sign_off_problems(signer:str,signed_at:datetime)->tuple[str,...]:return failed_checks(Check(not is_blank(signer),'a sign-off needs a named signer'),Check(signed_at.utcoffset()is not None,'sign-off time must carry a time zone'))
class Phase[EvidenceT](Protocol):
	@property
	def number(self)->int:...
	@property
	def name(self)->str:...
	@property
	def goal(self)->str:...
	@property
	def when(self)->str:...
	@property
	def tasks(self)->tuple[Task,...]:...
	def evaluate_gate(self,evidence:EvidenceT)->GateReport:...
@dataclass(frozen=True)
class GateCleared[P:Phase[Any]]:
	phase:P;evidence:object;sign_off:HumanSignOff
	def __post_init__(self)->None:require(unmet_reasons(self.report))
	@cached_property
	def report(self)->GateReport:return self.phase.evaluate_gate(self.evidence)
def clear_gate[P:Phase[Any]](phase:P,evidence:object,sign_off:HumanSignOff)->Result[GateCleared[P]]:return build(unmet_reasons(phase.evaluate_gate(evidence)),lambda:GateCleared(phase,evidence,sign_off))
def unmet_reasons(report:GateReport)->tuple[str,...]:return tuple(f"unmet: {c.criterion} ({c.detail})"for c in report.unmet)