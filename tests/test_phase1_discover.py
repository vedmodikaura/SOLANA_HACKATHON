from dataclasses import replace
import pytest
from pipeline.phase import Phase
from pipeline.phase1_discover import MIN_CODED_INTERVIEWS,Codebook,FcaAuthorisation,KillTestOutcome,LadderScore,Phase1Discover,Phase1Evidence,Rung,kill_test
from pipeline.result import Err,Ok
from pipeline.stakeholders import StakeholderGroup
from tests.helpers import cleared_phase0,firm,ladder,phase1_passing_evidence,rankings,rung_by_human,rung_by_jev,sign_off,unmet_names
PHASE1:Phase[Phase1Evidence]=Phase1Discover(after=cleared_phase0())
def test_gate_passes_with_full_evidence()->None:assert PHASE1.evaluate_gate(phase1_passing_evidence()).passed
def test_interview_missing_one_code_is_not_coded()->None:evidence=phase1_passing_evidence();report=PHASE1.evaluate_gate(replace(evidence,segment_codes=evidence.segment_codes[1:]));assert report.unmet[0].detail==f"{MIN_CODED_INTERVIEWS-1} interviews fully coded"
def test_duplicate_interview_records_count_once()->None:evidence=phase1_passing_evidence();report=PHASE1.evaluate_gate(replace(evidence,interviews=evidence.interviews[:-1]+evidence.interviews[:1]));assert unmet_names(report)==[f"At least {MIN_CODED_INTERVIEWS} interviews coded"]
def test_two_people_at_one_firm_count_as_one_firm()->None:evidence=phase1_passing_evidence();contacts=evidence.contacts+(firm('Op A compliance','100001'),);report=PHASE1.evaluate_gate(replace(evidence,contacts=contacts,pain_rankings=rankings(('Op A',1),('Op A compliance',1),('Op B',2))));assert report.unmet[0].detail=='2 authorised firms'
def test_pain_ranked_fourth_does_not_count()->None:evidence=replace(phase1_passing_evidence(),pain_rankings=rankings(('Op A',1),('Op B',2),('Op C',4)));assert not PHASE1.evaluate_gate(evidence).passed
def test_unauthorised_contact_at_rung_4_is_not_a_firm()->None:evidence=phase1_passing_evidence();scores=ladder(rung_by_human('Op A',Rung.SIGNED_LOI),rung_by_human('Founder 0',Rung.PILOT_AGREEMENT));assert unmet_names(PHASE1.evaluate_gate(replace(evidence,ladder=scores)))==['At least 2 authorised firms reach rung 4']
def test_jev_alone_cannot_place_a_contact_at_rung_4()->None:assert isinstance(LadderScore.create(rung_by_jev('Op A',Rung.SHARED_INTERNAL_DATA)),Err)
def test_jev_can_place_a_contact_at_rung_3()->None:assert isinstance(LadderScore.create(rung_by_jev('Op A',Rung.COMPLIANCE_FOLLOW_UP)),Ok)
def test_fatal_legal_blocker_fails_the_gate()->None:evidence=replace(phase1_passing_evidence(),fatal_legal_blockers=('Vendor role needs FCA authorisation',));assert PHASE1.evaluate_gate(evidence).unmet[0].detail=='Vendor role needs FCA authorisation'
@pytest.mark.parametrize(('engaged','at_rung_3','week','outcome'),[(8,2,8,KillTestOutcome.CONTINUE),(3,2,2,KillTestOutcome.CONTINUE),(8,1,7,KillTestOutcome.PENDING),(7,1,8,KillTestOutcome.UNDERSAMPLED),(8,1,8,KillTestOutcome.PIVOT)])
def test_kill_test(engaged:int,at_rung_3:int,week:int,outcome:KillTestOutcome)->None:assert kill_test(operators_engaged=engaged,operators_at_rung_3=at_rung_3,week=week)is outcome
def test_kill_test_counts_only_operators()->None:contacts=firm('Boutique','200001',StakeholderGroup.CORPORATE_FINANCE),firm('Op A','100001');scores=ladder(rung_by_jev('Boutique',Rung.COMPLIANCE_FOLLOW_UP),rung_by_jev('Op A',Rung.STATED_INTEREST));phase=Phase1Discover(after=cleared_phase0());assert phase.evaluate_kill_test(contacts=contacts,ladder=scores,week=8)is KillTestOutcome.UNDERSAMPLED
@pytest.mark.parametrize(('frn','valid'),[('123456',True),('1234567',True),('12345',False),('12345a',False)])
def test_frn_is_six_or_seven_ascii_digits(frn:str,valid:bool)->None:result=FcaAuthorisation.create(frn=frn,checked_by=sign_off('Researcher'));assert isinstance(result,Ok)is valid
def test_empty_codebook_cannot_exist()->None:assert isinstance(Codebook.create([]),Err)