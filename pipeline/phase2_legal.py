from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date,timedelta
from enum import Enum
from typing import Final,NewType
from dateutil.relativedelta import relativedelta
from pipeline.phase import CriterionResult,GateCleared,GateReport,HumanSignOff,Owner,Task,clear_gate
from pipeline.phase0_frame import Phase0Frame
from pipeline.result import Result,build
from pipeline.validation import Check,failed_checks,is_blank,is_sha256_hex,require
Pence=NewType('Pence',int)
SMALL_OFFER_LIMIT:Final=Pence(5000000*100)
SMALL_OFFER_LOOKBACK:Final=relativedelta(months=12)
class RegulatoryArea(Enum):PUBLIC_OFFERS='the UK public-offer rules (POATRs)';HIGH_RISK_JOURNEY="the FCA's high-risk investor-journey rules (COBS 4.12A)";PUBLIC_OFFER_PLATFORMS='its public offer platform rules (COBS 23)';FINANCIAL_PROMOTIONS='financial promotion rules';MONEY_LAUNDERING='money-laundering rules';UK_GDPR='UK GDPR';SHARE_REGISTER='share-register law';CRYPTO='the crypto regime'
class VendorView(Enum):NO_AUTHORISATION_NEEDED='the team, as a technology vendor, needs no FCA authorisation';AUTHORISATION_NEEDED='the team needs FCA authorisation';NOT_ANSWERED='the memo does not answer the vendor question'
class SettlementRail(Enum):STABLECOIN='go: the raise settles in stablecoins';FIAT_CLIENT_MONEY="fall back to fiat through the partner's client-money account, with the chain recording commitments 1:1"
@dataclass(frozen=True,kw_only=True)
class CounselMemo:
	counsel:str;issued_on:date;sha256:str;vendor_view:VendorView
	def __post_init__(self)->None:require(memo_problems(self.counsel,self.sha256))
	@classmethod
	def create(cls,*,counsel:str,issued_on:date,sha256:str,vendor_view:VendorView)->'Result[CounselMemo]':return build(memo_problems(counsel,sha256),lambda:cls(counsel=counsel,issued_on=issued_on,sha256=sha256,vendor_view=vendor_view))
def memo_problems(counsel:str,sha256:str)->tuple[str,...]:return failed_checks(Check(not is_blank(counsel),'a memo needs the issuing counsel'),Check(is_sha256_hex(sha256),"the memo's SHA-256 must be 64 lowercase hex characters"))
@dataclass(frozen=True)
class SettlementDecision:rail:SettlementRail;sign_off:HumanSignOff
@dataclass(frozen=True,kw_only=True)
class EarlierOffer:
	first_made:date;closed:date;max_consideration:Pence
	def __post_init__(self)->None:require(earlier_offer_problems(self.first_made,self.closed,self.max_consideration))
	@classmethod
	def create(cls,*,first_made:date,closed:date,max_consideration:Pence)->'Result[EarlierOffer]':return build(earlier_offer_problems(first_made,closed,max_consideration),lambda:cls(first_made=first_made,closed=closed,max_consideration=max_consideration))
def earlier_offer_problems(first_made:date,closed:date,max_consideration:Pence)->tuple[str,...]:return failed_checks(Check(closed>=first_made,'an offer cannot close before it is first made'),Check(max_consideration>=0,'consideration cannot be negative'))
@dataclass(frozen=True,kw_only=True)
class Phase2Evidence:counsel_memo:CounselMemo|None;settlement:SettlementDecision|None
class Phase2Legal:
	number:Final=2;name:Final='Legal pathway';goal:Final="Confirm the minimum legal structure and get counsel's view in writing.";when:Final='Weeks 3–12';tasks:Final[tuple[Task,...]]=(Task(Owner.LLM,'Draft a regulatory map covering '+'; '.join(a.value for a in RegulatoryArea)),Task(Owner.LLM,'Draft counsel questions'),Task(Owner.LLM,'Draft route map v0.5'),Task(Owner.LLM,'Draft a data-protection assessment'),Task(Owner.JEV,"Prototype route-map triage, classifying founders' own descriptions of their raise"),Task(Owner.CODE,'Rules handle the numeric limits, starting with the £5m small-offer exception'),Task(Owner.HUMANS,'Instruct counsel'),Task(Owner.HUMANS,'Hold an FCA Innovation Pathways conversation'),Task(Owner.HUMANS,'Make the decisions'))
	def __init__(self,after:GateCleared[Phase0Frame])->None:self.after=after
	def clear(self,evidence:Phase2Evidence,sign_off:HumanSignOff)->'Result[GateCleared[Phase2Legal]]':return clear_gate(self,evidence,sign_off)
	def evaluate_gate(self,evidence:Phase2Evidence)->GateReport:return GateReport(phase_number=self.number,criteria=(counsel_confirms_vendor_role(evidence.counsel_memo),settlement_decided(evidence.settlement)))
def counsel_confirms_vendor_role(memo:CounselMemo|None)->CriterionResult:
	criterion='Counsel confirms in writing that the team, as a technology vendor, needs no FCA authorisation'
	if memo is None:return CriterionResult(criterion=criterion,met=False,detail='no counsel memo yet')
	return CriterionResult(criterion=criterion,met=memo.vendor_view is VendorView.NO_AUTHORISATION_NEEDED,detail=f"{memo.counsel}, {memo.issued_on.isoformat()}: {memo.vendor_view.value}")
def settlement_decided(decision:SettlementDecision|None)->CriterionResult:
	criterion='Stablecoin decision made'
	if decision is None:return CriterionResult(criterion=criterion,met=False,detail='no decision yet')
	return CriterionResult(criterion=criterion,met=True,detail=f"{decision.rail.value}; decided by {decision.sign_off.signer}")
def small_offer_exception_applies(*,max_consideration:Pence,first_made:date,earlier_small_offers:Iterable[EarlierOffer])->bool:window_start=lookback_start(first_made);counted=sum(o.max_consideration for o in earlier_small_offers if was_open_between(o,start=window_start,end=first_made));return max_consideration+counted<=SMALL_OFFER_LIMIT
def lookback_start(first_made:date)->date:return first_made-SMALL_OFFER_LOOKBACK+timedelta(days=1)
def was_open_between(offer:EarlierOffer,*,start:date,end:date)->bool:return offer.first_made<=end and offer.closed>=start