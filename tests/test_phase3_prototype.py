from dataclasses import replace
from pipeline.escrow import EscrowInstruction
from pipeline.phase import Phase
from pipeline.phase3_prototype import ComprehensionAnswer,Phase3Evidence,Phase3Prototype,comprehension_task,comprehension_task_name
from pipeline.result import Err
from tests.helpers import FROZEN_LABEL,cleared_phase0,comprehension_answer,comprehension_answers,phase3_passing_evidence,scored,unmet_names
PHASE3:Phase[Phase3Evidence]=Phase3Prototype(after=cleared_phase0())
def comprehension_detail(evidence:Phase3Evidence)->str:return PHASE3.evaluate_gate(evidence).criteria[2].detail
def test_gate_passes_at_exactly_seventy_percent()->None:assert PHASE3.evaluate_gate(phase3_passing_evidence()).passed
def test_sixty_percent_fails()->None:evidence=replace(phase3_passing_evidence(),comprehension=comprehension_answers(correct=6,wrong=4));assert comprehension_detail(evidence)=='60% correct from 10 participants; 0 answers unscored'
def test_unscored_answer_blocks_the_gate()->None:evidence=phase3_passing_evidence();report=PHASE3.evaluate_gate(replace(evidence,comprehension=evidence.comprehension+(comprehension_answer('P10',None),)));assert not report.passed
def test_seven_participants_are_too_few()->None:assert not PHASE3.evaluate_gate(replace(phase3_passing_evidence(),comprehension=comprehension_answers(correct=7,wrong=0))).passed
def test_answers_on_unfrozen_wording_do_not_count()->None:stale=tuple(comprehension_answer(f"P{n}",True,template_hash='0'*64)for n in range(10));assert comprehension_detail(replace(phase3_passing_evidence(),comprehension=stale)).startswith('0% correct from 0')
def test_round_two_answers_do_not_count()->None:early=tuple(comprehension_answer(f"P{n}",True,interview_round=2)for n in range(10));assert not PHASE3.evaluate_gate(replace(phase3_passing_evidence(),comprehension=early)).passed
def test_supporting_items_do_not_count()->None:evidence=phase3_passing_evidence();extra=tuple(comprehension_answer(f"P{n}",True,item_key='about')for n in range(10));assert comprehension_detail(replace(evidence,comprehension=evidence.comprehension+extra)).startswith('70%')
def test_gate_needs_a_frozen_label()->None:report=PHASE3.evaluate_gate(replace(phase3_passing_evidence(),frozen_label=None));assert report.unmet[0].detail=='label wording not frozen yet'
def test_score_must_come_from_that_items_rubric_task()->None:result=ComprehensionAnswer.create(interview_round=3,participant='P1',item_key='refund',template_hash=FROZEN_LABEL.hash,score=scored('about',True));assert isinstance(result,Err)
def test_demo_must_confirm_cancel()->None:evidence=phase3_passing_evidence();cancel=next(tx for tx in evidence.demo_transactions if tx.instruction is EscrowInstruction.CANCEL);report=PHASE3.evaluate_gate(replace(evidence,confirmed_on_devnet=evidence.confirmed_on_devnet-{cancel.signature}));assert report.unmet[0].detail=='missing: cancel'
def test_gate_needs_a_walkthrough()->None:report=PHASE3.evaluate_gate(replace(phase3_passing_evidence(),walkthrough=None));assert unmet_names(report)==["A partner's compliance officer has walked through the devnet demo"]
def test_rubric_task_name_matches_what_answers_expect()->None:assert comprehension_task('refund').name==comprehension_task_name('refund')