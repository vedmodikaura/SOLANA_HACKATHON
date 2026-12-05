from dataclasses import replace
from datetime import datetime
import pytest
from pipeline.devnet import DevnetSignature
from pipeline.escrow import EscrowInstruction
from pipeline.phase import GateCleared,GateReport,HumanSignOff,Phase
from pipeline.phase0_frame import MIN_HYPOTHESES,KillIf,KillMetric,Phase0Evidence,Phase0Frame
from pipeline.result import Err
from pipeline.validation import InvariantViolation
from tests.helpers import bookings,ledger_of,numbered_statements,phase0_passing_evidence,sign_off,unmet_names,unwrap
PHASE0:Phase[Phase0Evidence]=Phase0Frame()
def test_gate_passes_with_full_evidence()->None:assert PHASE0.evaluate_gate(phase0_passing_evidence()).passed
def test_gate_fails_without_agreed_ledger()->None:report=PHASE0.evaluate_gate(replace(phase0_passing_evidence(),agreed_ledger=None));assert unmet_names(report)==['Hypotheses ledger agreed']
def test_same_contact_in_different_case_counts_once()->None:evidence=replace(phase0_passing_evidence(),booked_conversations=bookings(['Ana',' ana','B','C','D']));assert PHASE0.evaluate_gate(evidence).unmet[0].detail=='4 distinct contacts booked'
def test_unconfirmed_signature_leaves_its_instruction_missing()->None:evidence=phase0_passing_evidence();refund=next(tx for tx in evidence.demo_transactions if tx.instruction is EscrowInstruction.REFUND);report=PHASE0.evaluate_gate(replace(evidence,confirmed_on_devnet=evidence.confirmed_on_devnet-{refund.signature}));assert report.unmet[0].detail=='missing: refund'
def test_ledger_rejects_too_few_hypotheses()->None:assert isinstance(ledger_of(numbered_statements(MIN_HYPOTHESES-1)),Err)
def test_ledger_rejects_statements_that_differ_only_in_case()->None:statements=numbered_statements(MIN_HYPOTHESES-1)+['HYPOTHESIS 0'];assert ledger_of(statements)==Err(('hypothesis statements must be distinct',))
@pytest.mark.parametrize(('kill_if','observed','triggered'),[(KillIf.BELOW,1,True),(KillIf.BELOW,2,False),(KillIf.ABOVE,3,True),(KillIf.ABOVE,2,False)])
def test_kill_metric_triggers_strictly_past_threshold(kill_if:KillIf,observed:float,triggered:bool)->None:metric=unwrap(KillMetric.create(measure='m',kill_if=kill_if,threshold=2,deadline_week=8));assert metric.is_triggered(observed)is triggered
def test_kill_metric_reports_every_problem()->None:result=KillMetric.create(measure=' ',kill_if=KillIf.BELOW,threshold=2,deadline_week=-1);assert isinstance(result,Err)and len(result.reasons)==2
def test_signature_rejects_malformed_text()->None:assert isinstance(DevnetSignature.create('not-a-signature'),Err)
def test_building_directly_with_bad_data_is_a_bug()->None:
	with pytest.raises(InvariantViolation):DevnetSignature('not-a-signature')
def test_sign_off_needs_a_time_zone()->None:assert isinstance(HumanSignOff.create('Founder',datetime(2026,12,5,13,0)),Err)
def test_clearing_refuses_failing_evidence()->None:result=Phase0Frame().clear(replace(phase0_passing_evidence(),agreed_ledger=None),sign_off('Founder'));assert isinstance(result,Err)and result.reasons[0].startswith('unmet: Hypotheses ledger agreed')
def test_clearing_issues_a_token_whose_report_comes_from_the_evidence()->None:token=unwrap(Phase0Frame().clear(phase0_passing_evidence(),sign_off('Founder')));assert token.phase.number==0 and token.report.passed
def test_a_token_cannot_be_built_around_failing_evidence()->None:
	with pytest.raises(InvariantViolation):GateCleared(Phase0Frame(),replace(phase0_passing_evidence(),agreed_ledger=None),sign_off('Founder'))
def test_empty_gate_cannot_exist()->None:
	with pytest.raises(InvariantViolation):GateReport(phase_number=0,criteria=())