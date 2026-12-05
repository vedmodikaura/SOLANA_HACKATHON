import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from enum import Enum
from typing import Final
from pipeline.phase import CriterionResult,GateCleared,GateReport,HumanSignOff,Owner,Task,clear_gate
from pipeline.phase1_discover import FcaAuthorisation,Phase1Discover
from pipeline.result import Result,build
from pipeline.validation import Check,failed_checks,is_blank,is_sha256_hex,require
MIN_SIGNED_LOIS:Final=2
class PilotDesignTopic(Enum):RAISE_SIZE_AND_EXEMPTION='raise size and which exemption it uses';JOURNEY_OWNER='who owns the investor journey';MONEY_FLOW='how the money flows';TOKEN_TO_REGISTER='how the token links to the share register or nominee';KILL_SWITCH_AND_REFUNDS='the kill switch and refund policy'
class DueDiligenceOutcome(Enum):PASSED='passed';FAILED='failed'
@dataclass(frozen=True,kw_only=True)
class SignedLoi:
	firm:FcaAuthorisation;signatory:str;signed_on:date;sha256:str
	def __post_init__(self)->None:require(document_problems(self.signatory,self.sha256))
	@classmethod
	def create(cls,*,firm:FcaAuthorisation,signatory:str,signed_on:date,sha256:str)->'Result[SignedLoi]':return build(document_problems(signatory,sha256),lambda:cls(firm=firm,signatory=signatory,signed_on=signed_on,sha256=sha256))
def document_problems(person:str,sha256:str)->tuple[str,...]:return failed_checks(Check(not is_blank(person),'a signed document needs the person who signed it'),Check(is_sha256_hex(sha256),"the document's SHA-256 must be 64 lowercase hex characters"))
@dataclass(frozen=True,kw_only=True)
class PilotPartner:
	firm:FcaAuthorisation;compliance_owner:str
	def __post_init__(self)->None:require(partner_problems(self.compliance_owner))
	@classmethod
	def create(cls,*,firm:FcaAuthorisation,compliance_owner:str)->'Result[PilotPartner]':return build(partner_problems(compliance_owner),lambda:cls(firm=firm,compliance_owner=compliance_owner))
def partner_problems(compliance_owner:str)->tuple[str,...]:return failed_checks(Check(not is_blank(compliance_owner),'the pilot partner needs a named compliance owner'))
@dataclass(frozen=True,kw_only=True)
class DueDiligence:
	firm:FcaAuthorisation;outcome:DueDiligenceOutcome;completed_on:date;signed_by:str;report_sha256:str
	def __post_init__(self)->None:require(document_problems(self.signed_by,self.report_sha256))
	@classmethod
	def create(cls,*,firm:FcaAuthorisation,outcome:DueDiligenceOutcome,completed_on:date,signed_by:str,report_sha256:str)->'Result[DueDiligence]':return build(document_problems(signed_by,report_sha256),lambda:cls(firm=firm,outcome=outcome,completed_on=completed_on,signed_by=signed_by,report_sha256=report_sha256))
@dataclass(frozen=True,kw_only=True)
class PilotIssuer:
	name:str;company_number:str;due_diligence:DueDiligence|None
	def __post_init__(self)->None:require(issuer_problems(self.name,self.company_number))
	@classmethod
	def create(cls,*,name:str,company_number:str,due_diligence:DueDiligence|None)->'Result[PilotIssuer]':return build(issuer_problems(name,company_number),lambda:cls(name=name,company_number=company_number,due_diligence=due_diligence))
def issuer_problems(name:str,company_number:str)->tuple[str,...]:return failed_checks(Check(not is_blank(name),'the pilot issuer needs a name'),Check(re.fullmatch('[0-9]{8}|(SC|NI|R0)[0-9]{6}',company_number)is not None,f"{company_number!r} is not a UK company number"))
@dataclass(frozen=True,kw_only=True)
class Phase4Evidence:lois:tuple[SignedLoi,...];partner:PilotPartner|None;issuer:PilotIssuer|None
class Phase4Partner:
	number:Final=4;name:Final='Partner commitment & pilot design';goal:Final='Turn interest into a pilot agreement and a candidate issuer.';when:Final='Weeks 10–16';tasks:Final[tuple[Task,...]]=(Task(Owner.LLM,'Draft the LOIs'),Task(Owner.LLM,'Draft a responsibility matrix'),Task(Owner.LLM,'Draft a first-pass threat model'),Task(Owner.LLM,'Draft the pilot design document covering '+'; '.join(t.value for t in PilotDesignTopic)),Task(Owner.HUMANS,'Negotiate and sign'),Task(Owner.HUMANS,"Run a second pre-mortem with the partner's compliance officer"))
	def __init__(self,after:GateCleared[Phase1Discover])->None:self.after=after
	def clear(self,evidence:Phase4Evidence,sign_off:HumanSignOff)->'Result[GateCleared[Phase4Partner]]':return clear_gate(self,evidence,sign_off)
	def evaluate_gate(self,evidence:Phase4Evidence)->GateReport:signed=signed_firms(evidence.lois);return GateReport(phase_number=self.number,criteria=(lois_signed(signed),partner_named(evidence.partner,signed),issuer_passes_due_diligence(evidence.issuer,frn_of(evidence.partner))))
def signed_firms(lois:Iterable[SignedLoi])->frozenset[str]:return frozenset(loi.firm.frn for loi in lois)
def frn_of(partner:PilotPartner|None)->str|None:return None if partner is None else partner.firm.frn
def lois_signed(signed:frozenset[str])->CriterionResult:return CriterionResult(criterion=f"At least {MIN_SIGNED_LOIS} signed LOIs",met=len(signed)>=MIN_SIGNED_LOIS,detail=f"{len(signed)} distinct authorised firms have signed")
def partner_named(partner:PilotPartner|None,signed:frozenset[str])->CriterionResult:
	criterion='One pilot partner with a named compliance owner'
	if partner is None:return CriterionResult(criterion=criterion,met=False,detail='no pilot partner yet')
	has_signed=partner.firm.frn in signed;return CriterionResult(criterion=criterion,met=has_signed,detail=f"FRN {partner.firm.frn}, compliance owner {partner.compliance_owner}"+(''if has_signed else'; this firm has not signed an LOI'))
def issuer_passes_due_diligence(issuer:PilotIssuer|None,partner_frn:str|None)->CriterionResult:
	criterion="One pilot issuer that passes the partner's due diligence"
	if issuer is None:return CriterionResult(criterion=criterion,met=False,detail='no pilot issuer yet')
	problems=due_diligence_problems(issuer.due_diligence,partner_frn);return CriterionResult(criterion=criterion,met=not problems,detail='; '.join(problems)if problems else f"{issuer.name} ({issuer.company_number}) passed")
def due_diligence_problems(due_diligence:DueDiligence|None,partner_frn:str|None)->tuple[str,...]:
	if due_diligence is None:return'due diligence not done',
	return failed_checks(Check(partner_frn is not None and due_diligence.firm.frn==partner_frn,"due diligence must be the pilot partner's"),Check(due_diligence.outcome is DueDiligenceOutcome.PASSED,'due diligence did not pass'))