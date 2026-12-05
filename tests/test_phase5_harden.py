from dataclasses import replace
from datetime import date
import pytest
from pipeline.jev import Decided
from pipeline.phase import Phase
from pipeline.phase1_discover import FcaAuthorisation
from pipeline.phase5_harden import Dismissed,Finding,KeyCeremony,Phase5Evidence,Phase5Harden,Revision,RunbookApproval,Severity
from pipeline.result import Err,Ok
from tests.helpers import AUDIT_HASH,EARLIER,campaign,cleared_phase2,cleared_phase3,finding,phase5_passing_evidence,severity,sign_off,unmet_names,unwrap
PHASE5:Phase[Phase5Evidence]=Phase5Harden(legal=cleared_phase2(),prototype=cleared_phase3())
def test_gate_passes_with_full_evidence()->None:assert PHASE5.evaluate_gate(phase5_passing_evidence()).passed
@pytest.mark.parametrize('level',[Severity.CRITICAL,Severity.HIGH])
def test_open_critical_or_high_finding_blocks(level:Severity)->None:evidence=replace(phase5_passing_evidence(),findings=(finding(level),));assert PHASE5.evaluate_gate(evidence).unmet[0].detail==f"open: F-{level.value}"
def test_open_medium_finding_does_not_block()->None:assert PHASE5.evaluate_gate(replace(phase5_passing_evidence(),findings=(finding(Severity.MEDIUM),))).passed
def test_twenty_three_hours_is_not_enough()->None:report=PHASE5.evaluate_gate(replace(phase5_passing_evidence(),fuzz_campaigns=(campaign(23),)));assert unmet_names(report)==['Invariants hold after at least 24 hours of fuzzing']
def test_fuzzing_adds_up_across_campaigns_on_the_release()->None:assert PHASE5.evaluate_gate(replace(phase5_passing_evidence(),fuzz_campaigns=(campaign(10),campaign(14)))).passed
def test_fuzzing_an_earlier_revision_does_not_count()->None:assert not PHASE5.evaluate_gate(replace(phase5_passing_evidence(),fuzz_campaigns=(campaign(48,EARLIER),))).passed
def test_one_invariant_failure_fails_the_gate()->None:evidence=replace(phase5_passing_evidence(),fuzz_campaigns=(campaign(24),campaign(1,failures=1)));assert not PHASE5.evaluate_gate(evidence).passed
def test_gate_needs_a_ceremony_and_a_runbook_sign_off()->None:report=PHASE5.evaluate_gate(replace(phase5_passing_evidence(),key_ceremony=None,runbook_approval=None));assert unmet_names(report)==['The key ceremony is documented','The partner signs off the runbooks']
@pytest.mark.parametrize(('signers','threshold'),[(('Ana','Ben'),1),(('Ana','Ben'),3),(('Ana','ana'),2)])
def test_ceremony_refuses_single_key_control(signers:tuple[str,...],threshold:int)->None:result=KeyCeremony.create(held_on=date(2027,7,1),record_sha256=AUDIT_HASH,signers=signers,threshold=threshold,witnessed_by=sign_off('Partner'));assert isinstance(result,Err)
def test_severity_must_come_from_the_triage_task()->None:other=Decided(item='finding',task='something-else',label=Severity.LOW,by=sign_off('Auditor'));assert isinstance(Finding.create(reference='F-1',title='x',severity=other,resolution=None),Err)
def test_dismissal_needs_a_reason()->None:result=Finding.create(reference='F-1',title='x',severity=severity(Severity.HIGH),resolution=Dismissed(' ',sign_off('Lead')));assert isinstance(result,Err)
@pytest.mark.parametrize(('sha','valid'),[('a'*40,True),('a'*64,True),('a'*39,False),('A'*40,False)])
def test_release_must_be_a_full_commit_hash(sha:str,valid:bool)->None:assert isinstance(Revision.create(sha),Ok)is valid
def test_approval_needs_a_runbook()->None:partner=unwrap(FcaAuthorisation.create(frn='100001',checked_by=sign_off('Researcher')));result=RunbookApproval.create(partner=partner,runbooks=(),approved_by='Officer',approved_on=date(2027,7,2));assert isinstance(result,Err)