import re
from collections.abc import Collection,Iterable
from dataclasses import dataclass
from datetime import date,datetime,timedelta
from enum import Enum
from typing import Final
from pipeline.jev import Automation,Decided,JevTask,Kind
from pipeline.phase import CriterionResult,GateCleared,GateReport,HumanSignOff,Owner,Task,clear_gate
from pipeline.phase1_discover import FcaAuthorisation
from pipeline.phase2_legal import Phase2Legal
from pipeline.phase3_prototype import Phase3Prototype
from pipeline.result import Result,build
from pipeline.validation import Check,count_distinct_texts,failed_checks,is_blank,is_sha256_hex,require
MIN_FUZZING:Final=timedelta(hours=24)
MIN_MULTISIG_THRESHOLD:Final=2
class HardeningStep(Enum):FREEZE='Freeze the code';INTERNAL_REVIEW='Internal review';FUZZING='Fuzzing';EXTERNAL_AUDIT='External audit';FIXES='Fixes';RE_REVIEW='Re-review';VERIFIABLE_BUILD='Verifiable build';MAINNET_DEPLOYMENT='Mainnet deployment by multisig';INCIDENT_DRILLS='Incident drills';DRY_RUN='Dry run at nominal value'
class Severity(Enum):CRITICAL='critical';HIGH='high';MEDIUM='medium';LOW='low';INFORMATIONAL='informational'
BLOCKING:Final=frozenset({Severity.CRITICAL,Severity.HIGH})
SEVERITY_TASK:Final=JevTask(name='finding-severity',kind=Kind.CHOICE,options=tuple(Severity),automation=Automation.WHEN_VALIDATED)
FALSE_POSITIVE_TASK:Final=JevTask(name='finding-likely-false-positive',kind=Kind.YES_NO,options=(True,False),automation=Automation.WHEN_VALIDATED)
@dataclass(frozen=True)
class Revision:
	sha:str
	def __post_init__(self)->None:require(revision_problems(self.sha))
	@classmethod
	def create(cls,sha:str)->'Result[Revision]':return build(revision_problems(sha),lambda:cls(sha))
def revision_problems(sha:str)->tuple[str,...]:return failed_checks(Check(re.fullmatch('[0-9a-f]{40}|[0-9a-f]{64}',sha)is not None,f"{sha!r} is not a full git commit hash"))
@dataclass(frozen=True,kw_only=True)
class FuzzCampaign:
	revision:Revision;started_at:datetime;ended_at:datetime;invariant_failures:int
	def __post_init__(self)->None:require(campaign_problems(self.started_at,self.ended_at,self.invariant_failures))
	@classmethod
	def create(cls,*,revision:Revision,started_at:datetime,ended_at:datetime,invariant_failures:int)->'Result[FuzzCampaign]':return build(campaign_problems(started_at,ended_at,invariant_failures),lambda:cls(revision=revision,started_at=started_at,ended_at=ended_at,invariant_failures=invariant_failures))
def campaign_problems(started_at:datetime,ended_at:datetime,invariant_failures:int)->tuple[str,...]:aware=started_at.utcoffset()is not None and ended_at.utcoffset()is not None;return failed_checks(Check(aware,'campaign times must carry a time zone'),Check(aware and ended_at>=started_at,'a campaign cannot end before it starts'),Check(invariant_failures>=0,'failure counts cannot be negative'))
@dataclass(frozen=True)
class Fixed:revision:Revision;signed_off:HumanSignOff
@dataclass(frozen=True)
class Dismissed:reason:str;signed_off:HumanSignOff
@dataclass(frozen=True,kw_only=True)
class Finding:
	reference:str;title:str;severity:Decided[Severity];resolution:Fixed|Dismissed|None
	def __post_init__(self)->None:require(finding_problems(self.reference,self.title,self.severity,self.resolution))
	@classmethod
	def create(cls,*,reference:str,title:str,severity:Decided[Severity],resolution:Fixed|Dismissed|None)->'Result[Finding]':return build(finding_problems(reference,title,severity,resolution),lambda:cls(reference=reference,title=title,severity=severity,resolution=resolution))
def finding_problems(reference:str,title:str,severity:Decided[Severity],resolution:Fixed|Dismissed|None)->tuple[str,...]:return failed_checks(Check(not is_blank(reference)and not is_blank(title),'a finding needs a reference and a title'),Check(severity.task==SEVERITY_TASK.name,f"severity must come from {SEVERITY_TASK.name!r}"),Check(not isinstance(resolution,Dismissed)or not is_blank(resolution.reason),'a dismissal needs a reason'))
@dataclass(frozen=True,kw_only=True)
class KeyCeremony:
	held_on:date;record_sha256:str;signers:tuple[str,...];threshold:int;witnessed_by:HumanSignOff
	def __post_init__(self)->None:require(ceremony_problems(self.record_sha256,self.signers,self.threshold))
	@classmethod
	def create(cls,*,held_on:date,record_sha256:str,signers:Collection[str],threshold:int,witnessed_by:HumanSignOff)->'Result[KeyCeremony]':return build(ceremony_problems(record_sha256,signers,threshold),lambda:cls(held_on=held_on,record_sha256=record_sha256,signers=tuple(signers),threshold=threshold,witnessed_by=witnessed_by))
def ceremony_problems(record_sha256:str,signers:Collection[str],threshold:int)->tuple[str,...]:distinct=count_distinct_texts(signers);return failed_checks(Check(is_sha256_hex(record_sha256),"the ceremony record's SHA-256 must be 64 lowercase hex characters"),Check(distinct==len(signers),'each multisig signer must be a different person'),Check(MIN_MULTISIG_THRESHOLD<=threshold<=distinct,f"the threshold must be at least {MIN_MULTISIG_THRESHOLD} and at most the number of signers"))
@dataclass(frozen=True,kw_only=True)
class Runbook:name:str;sha256:str
@dataclass(frozen=True,kw_only=True)
class RunbookApproval:
	partner:FcaAuthorisation;runbooks:tuple[Runbook,...];approved_by:str;approved_on:date
	def __post_init__(self)->None:require(approval_problems(self.runbooks,self.approved_by))
	@classmethod
	def create(cls,*,partner:FcaAuthorisation,runbooks:Collection[Runbook],approved_by:str,approved_on:date)->'Result[RunbookApproval]':return build(approval_problems(runbooks,approved_by),lambda:cls(partner=partner,runbooks=tuple(runbooks),approved_by=approved_by,approved_on=approved_on))
def approval_problems(runbooks:Collection[Runbook],approved_by:str)->tuple[str,...]:return failed_checks(Check(bool(runbooks),'an approval needs at least one runbook'),Check(count_distinct_texts(r.name for r in runbooks)==len(runbooks),'runbook names must be distinct'),Check(all(is_sha256_hex(r.sha256)for r in runbooks),'each runbook needs its SHA-256'),Check(not is_blank(approved_by),"the approval needs the partner's signatory"))
@dataclass(frozen=True,kw_only=True)
class Phase5Evidence:release:Revision;findings:tuple[Finding,...];fuzz_campaigns:tuple[FuzzCampaign,...];key_ceremony:KeyCeremony|None;runbook_approval:RunbookApproval|None
class Phase5Harden:
	number:Final=5;name:Final='Harden & audit';goal:Final='Audited, verifiable programs and an operation ready for real money.';when:Final='Weeks 14–32';sequence:Final=tuple(HardeningStep);tasks:Final[tuple[Task,...]]=(Task(Owner.LLM,'Suggest invariants and fuzz targets, and walk through the vulnerability checklist'),Task(Owner.JEV,"Triage each finding with a severity score and a yes/no on whether it's likely a false positive"),Task(Owner.CODE,'Trident fuzzing, LiteSVM and Mollusk tests, the verifiable build, and monitoring alerts'),Task(Owner.HUMANS,'Commission an external Solana-specialist audit'),Task(Owner.HUMANS,'Sign off fixes'),Task(Owner.HUMANS,'Hold a key ceremony on hardware wallets'),Task(Owner.HUMANS,'Provide the multisig deployment signatures'))
	def __init__(self,*,legal:GateCleared[Phase2Legal],prototype:GateCleared[Phase3Prototype])->None:self.legal=legal;self.prototype=prototype
	def clear(self,evidence:Phase5Evidence,sign_off:HumanSignOff)->'Result[GateCleared[Phase5Harden]]':return clear_gate(self,evidence,sign_off)
	def evaluate_gate(self,evidence:Phase5Evidence)->GateReport:return GateReport(phase_number=self.number,criteria=(no_blocking_findings(evidence.findings),fuzzing_held(evidence.fuzz_campaigns,evidence.release),key_ceremony_documented(evidence.key_ceremony),runbooks_signed_off(evidence.runbook_approval)))
def no_blocking_findings(findings:Iterable[Finding])->CriterionResult:blocking=[f.reference for f in findings if f.resolution is None and f.severity.label in BLOCKING];return CriterionResult(criterion='No open critical or high findings',met=not blocking,detail='open: '+', '.join(blocking)if blocking else'none open')
def fuzzing_held(campaigns:Iterable[FuzzCampaign],release:Revision)->CriterionResult:on_release=[c for c in campaigns if c.revision==release];fuzzed=sum((c.ended_at-c.started_at for c in on_release),timedelta());failures=sum(c.invariant_failures for c in on_release);return CriterionResult(criterion=f"Invariants hold after at least {MIN_FUZZING.total_seconds()/3600:.0f} hours of fuzzing",met=fuzzed>=MIN_FUZZING and failures==0,detail=f"{fuzzed.total_seconds()/3600:.1f} hours on {release.sha[:12]}, {failures} invariant failures")
def key_ceremony_documented(ceremony:KeyCeremony|None)->CriterionResult:
	criterion='The key ceremony is documented'
	if ceremony is None:return CriterionResult(criterion=criterion,met=False,detail='no ceremony recorded')
	return CriterionResult(criterion=criterion,met=True,detail=f"{ceremony.threshold}-of-{len(ceremony.signers)} on {ceremony.held_on.isoformat()}")
def runbooks_signed_off(approval:RunbookApproval|None)->CriterionResult:
	criterion='The partner signs off the runbooks'
	if approval is None:return CriterionResult(criterion=criterion,met=False,detail='no partner sign-off yet')
	return CriterionResult(criterion=criterion,met=True,detail=f"{len(approval.runbooks)} runbooks, FRN {approval.partner.frn}, signed by {approval.approved_by}")