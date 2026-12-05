from collections.abc import Iterable,Mapping,Sequence
from dataclasses import dataclass
from datetime import date
from enum import IntEnum
from typing import Final
from pipeline.escrow import Call,Commitment,InitCall,Raise,Settlement,Status,per_investor,replay
from pipeline.jev import Automation,JevOutput,JevTask,Kind,yes_probability
from pipeline.phase import CriterionResult,GateCleared,GateReport,HumanSignOff,Owner,Task,clear_gate
from pipeline.phase4_partner import Phase4Partner
from pipeline.phase5_harden import Phase5Harden
from pipeline.result import Err,Result,build
from pipeline.validation import Check,failed_checks,is_blank,is_sha256_hex,require
class IncidentSeverity(IntEnum):SEV0=0;SEV1=1;SEV2=2;SEV3=3;SEV4=4
WORST_ALLOWED_INCIDENT:Final=IncidentSeverity.SEV2
def message_task(name:str,automation:Automation)->JevTask[bool]:return JevTask(name=name,kind=Kind.YES_NO,options=(True,False),automation=automation)
COMPLAINT_TASK:Final=message_task('message-complaint',Automation.NEVER)
VULNERABILITY_TASK:Final=message_task('message-vulnerability-signs',Automation.NEVER)
SECURITY_REPORT_TASK:Final=message_task('message-security-report',Automation.WHEN_VALIDATED)
@dataclass(frozen=True,kw_only=True)
class MessageTriage:message_id:str;complaint:JevOutput[bool];vulnerability:JevOutput[bool]
def reading_priority(triage:MessageTriage)->float:return max(yes_probability(triage.complaint),yes_probability(triage.vulnerability))
def reading_queue(messages:Iterable[MessageTriage])->list[MessageTriage]:return sorted(messages,key=reading_priority,reverse=True)
@dataclass(frozen=True,kw_only=True)
class ChainSnapshot:status:Status;vault:int;mint_supply:int;mint_authority:str|None;commitments:Mapping[int,Commitment];shares:Mapping[str,int]
def snapshot_of(state:Raise)->ChainSnapshot:return ChainSnapshot(status=state.status,vault=state.vault,mint_supply=state.mint.supply,mint_authority=state.mint.mint_authority,commitments=dict(state.commitments),shares=nonzero(state.shares))
@dataclass(frozen=True,kw_only=True)
class OnChainRecord:init:InitCall;calls:tuple[Call,...];snapshot:ChainSnapshot
@dataclass(frozen=True,kw_only=True)
class OffChainRecords:register:Mapping[str,int];committed:Mapping[str,int];refunded:Mapping[str,int];signed_off_by:HumanSignOff|None
@dataclass(frozen=True,kw_only=True)
class Incident:
	reference:str;severity:IncidentSeverity;summary:str
	def __post_init__(self)->None:require(incident_problems(self.reference,self.summary))
	@classmethod
	def create(cls,*,reference:str,severity:IncidentSeverity,summary:str)->'Result[Incident]':return build(incident_problems(reference,summary),lambda:cls(reference=reference,severity=severity,summary=summary))
@dataclass(frozen=True,kw_only=True)
class CompletedReport:
	completed_on:date;sha256:str
	def __post_init__(self)->None:require(report_problems(self.sha256))
	@classmethod
	def create(cls,*,completed_on:date,sha256:str)->'Result[CompletedReport]':return build(report_problems(sha256),lambda:cls(completed_on=completed_on,sha256=sha256))
def report_problems(sha256:str)->tuple[str,...]:return failed_checks(Check(is_sha256_hex(sha256),"the report's SHA-256 must be 64 lowercase hex characters"))
@dataclass(frozen=True,kw_only=True)
class Phase6Evidence:chain:OnChainRecord;books:OffChainRecords;incidents:tuple[Incident,...];comprehension_survey:CompletedReport|None;blameless_review:CompletedReport|None
class Phase6Pilot:
	number:Final=6;name:Final='Pilot';goal:Final='One real raise, roughly £50k–£250k and within the £5m exemption, run end to end by the partner, with the team acting as vendor.';when:Final='Weeks 30–48';tasks:Final[tuple[Task,...]]=(Task(Owner.LLM,'Draft investor communications, the pilot report and the survey analysis'),Task(Owner.JEV,'Sort incoming investor messages: complaint, signs of vulnerability, security report. People read every message; Jev only sets the order'),Task(Owner.JEV,'Classify free-text survey answers'),Task(Owner.CODE,'Replay the on-chain history through the escrow model and reconcile it with off-chain records'),Task(Owner.CODE,'Show the live amount raised'),Task(Owner.HUMANS,'The partner makes all regulated decisions: approving promotions, categorising investors, appropriateness tests and complaint handling'),Task(Owner.HUMANS,'The team handles incidents and signs off reconciliation'))
	def __init__(self,*,partner:GateCleared[Phase4Partner],hardened:GateCleared[Phase5Harden])->None:self.partner=partner;self.hardened=hardened
	def clear(self,evidence:Phase6Evidence,sign_off:HumanSignOff)->'Result[GateCleared[Phase6Pilot]]':return clear_gate(self,evidence,sign_off)
	def evaluate_gate(self,evidence:Phase6Evidence)->GateReport:return GateReport(phase_number=self.number,criteria=(ran_as_coded(evidence.chain),reconciled(evidence.chain.snapshot,evidence.books),no_incident_above_sev2(evidence.incidents),survey_and_review_done(evidence.comprehension_survey,evidence.blameless_review)))
def ran_as_coded(chain:OnChainRecord)->CriterionResult:problems=as_coded_problems(replay(chain.init,chain.calls),chain.snapshot);return CriterionResult(criterion='The raise closes or refunds exactly as coded',met=not problems,detail='; '.join(problems)if problems else f"{chain.snapshot.status.value}, fully settled")
def as_coded_problems(model:Result[Raise],observed:ChainSnapshot)->tuple[str,...]:
	if isinstance(model,Err):return'the on-chain history is impossible under the coded rules: '+'; '.join(model.reasons),
	return snapshot_differences(snapshot_of(model.value),observed)+settlement_problems(observed)
def snapshot_differences(expected:ChainSnapshot,observed:ChainSnapshot)->tuple[str,...]:return failed_checks(Check(expected.status==observed.status,f"status: coded {expected.status.value}, chain {observed.status.value}"),Check(expected.vault==observed.vault,f"vault: coded {expected.vault}, chain {observed.vault}"),Check(expected.mint_supply==observed.mint_supply,'share supply differs from the coded result'),Check(expected.mint_authority==observed.mint_authority,'mint authority differs from the coded result'),Check(expected.commitments==observed.commitments,'commitment accounts differ from the coded result'),Check(expected.shares==nonzero(observed.shares),'share balances differ from the coded result'))
def settlement_problems(observed:ChainSnapshot)->tuple[str,...]:return failed_checks(Check(observed.status is not Status.OPEN,'the raise has not been finalized or cancelled'),Check(all(c.settlement is not Settlement.PENDING for c in observed.commitments.values()),'some commitments are still unsettled'),Check(observed.vault==0,'the vault still holds stablecoins'),Check(observed.status is not Status.SUCCEEDED or observed.mint_authority is None,'mint authority has not been revoked'))
def reconciled(observed:ChainSnapshot,books:OffChainRecords)->CriterionResult:problems=reconciliation_problems(observed,books);signed=books.signed_off_by is not None;return CriterionResult(criterion='Reconciliation matches exactly',met=not problems and signed,detail=reconciliation_detail(problems,signed))
def reconciliation_detail(problems:Sequence[str],signed:bool)->str:
	if problems:return'; '.join(problems)
	return'matches, signed off'if signed else'matches, not yet signed off'
def reconciliation_problems(observed:ChainSnapshot,books:OffChainRecords)->tuple[str,...]:commitments=list(observed.commitments.values());refunds=[c for c in commitments if c.settlement is Settlement.REFUNDED];return mismatches('register',nonzero(observed.shares),books.register)+mismatches('committed',per_investor(commitments),books.committed)+mismatches('refunded',per_investor(refunds),books.refunded)
def mismatches(what:str,chain:Mapping[str,int],books:Mapping[str,int])->tuple[str,...]:holders=sorted(nonzero(chain).keys()|nonzero(books).keys());return tuple(f"{what} for {h}: chain {chain.get(h,0)}, records {books.get(h,0)}"for h in holders if chain.get(h,0)!=books.get(h,0))
def nonzero(amounts:Mapping[str,int])->dict[str,int]:return{holder:amount for(holder,amount)in amounts.items()if amount}
def no_incident_above_sev2(incidents:Iterable[Incident])->CriterionResult:worse=[i.reference for i in incidents if i.severity<WORST_ALLOWED_INCIDENT];return CriterionResult(criterion='No incident above Sev-2',met=not worse,detail='above Sev-2: '+', '.join(worse)if worse else'none above Sev-2')
def survey_and_review_done(survey:CompletedReport|None,review:CompletedReport|None)->CriterionResult:missing=[name for(name,report)in(('comprehension survey',survey),('blameless review',review))if report is None];return CriterionResult(criterion='Post-pilot comprehension survey and blameless review done',met=not missing,detail='missing: '+', '.join(missing)if missing else'both done')
def incident_problems(reference:str,summary:str)->tuple[str,...]:return failed_checks(Check(not is_blank(reference)and not is_blank(summary),'an incident needs a reference and a summary'))