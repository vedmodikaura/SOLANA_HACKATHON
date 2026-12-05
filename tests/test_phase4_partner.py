from dataclasses import replace
from datetime import date
import pytest
from pipeline.phase import Phase
from pipeline.phase4_partner import DueDiligence,DueDiligenceOutcome,Phase4Evidence,Phase4Partner,PilotIssuer,PilotPartner,SignedLoi
from pipeline.result import Err,Ok
from tests.helpers import authorised_firm,cleared_phase1,diligence,issuer,loi,phase4_passing_evidence,unmet_names,unwrap
PHASE4:Phase[Phase4Evidence]=Phase4Partner(after=cleared_phase1())
def test_gate_passes_with_two_lois_a_partner_and_an_issuer()->None:assert PHASE4.evaluate_gate(phase4_passing_evidence()).passed
def test_two_lois_from_one_firm_count_once()->None:report=PHASE4.evaluate_gate(replace(phase4_passing_evidence(),lois=(loi('100001'),loi('100001'))));assert unmet_names(report)==['At least 2 signed LOIs']
def test_partner_must_have_signed_an_loi()->None:evidence=phase4_passing_evidence();outsider=unwrap(PilotPartner.create(firm=authorised_firm('100009'),compliance_owner='Officer'));report=PHASE4.evaluate_gate(replace(evidence,partner=outsider,issuer=issuer(diligence('100009'))));assert report.unmet[0].detail.endswith('this firm has not signed an LOI')
def test_partner_needs_a_named_compliance_owner()->None:assert isinstance(PilotPartner.create(firm=authorised_firm('100001'),compliance_owner=' '),Err)
@pytest.mark.parametrize(('due_diligence','detail'),[(None,'due diligence not done'),(diligence('100001',DueDiligenceOutcome.FAILED),'due diligence did not pass'),(diligence('100002'),"due diligence must be the pilot partner's")])
def test_issuer_must_pass_the_partners_own_due_diligence(due_diligence:DueDiligence|None,detail:str)->None:report=PHASE4.evaluate_gate(replace(phase4_passing_evidence(),issuer=issuer(due_diligence)));assert report.unmet[0].detail==detail
def test_gate_needs_an_issuer()->None:report=PHASE4.evaluate_gate(replace(phase4_passing_evidence(),issuer=None));assert report.unmet[0].detail=='no pilot issuer yet'
def test_issuer_due_diligence_fails_without_a_partner()->None:report=PHASE4.evaluate_gate(replace(phase4_passing_evidence(),partner=None));assert len(report.unmet)==2
@pytest.mark.parametrize(('number','valid'),[('01234567',True),('SC123456',True),('NI123456',True),('R0123456',True),('OC123456',False),('1234567',False)])
def test_issuer_needs_a_company_number_that_can_issue_shares(number:str,valid:bool)->None:result=PilotIssuer.create(name='X Ltd',company_number=number,due_diligence=None);assert isinstance(result,Ok)is valid
def test_loi_needs_a_document_hash()->None:assert isinstance(SignedLoi.create(firm=authorised_firm('100001'),signatory='CEO',signed_on=date(2027,3,1),sha256='x'),Err)