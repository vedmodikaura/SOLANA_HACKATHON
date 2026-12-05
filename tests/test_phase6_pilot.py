from dataclasses import replace
from datetime import date
import pytest
from pipeline.escrow import Call,ClaimProceedsCall,ClaimSharesCall,CommitCall,FinalizeCall,InitCall,RefundCall,WithdrawCall,amount_raised,replay
from pipeline.jev import JEV_VERSION,yes_no_output
from pipeline.phase import Phase
from pipeline.phase6_pilot import COMPLAINT_TASK,VULNERABILITY_TASK,CompletedReport,Incident,IncidentSeverity,MessageTriage,OffChainRecords,OnChainRecord,Phase6Evidence,Phase6Pilot,reading_queue,snapshot_of
from pipeline.result import Err
from tests.helpers import CONFIG,DEADLINE,FINALIZE_AT,MINT,OPERATOR,attest,cleared_phase4,cleared_phase5,sign_off,unmet_names,unwrap
PHASE6:Phase[Phase6Evidence]=Phase6Pilot(partner=cleared_phase4(),hardened=cleared_phase5())
INIT=InitCall(signer=OPERATOR,config=CONFIG,mint=MINT,now=0)
SUCCESS:tuple[Call,...]=(CommitCall(investor='A',amount=300,attestation=attest('A'),now=1),CommitCall(investor='B',amount=200,attestation=attest('B'),now=2),CommitCall(investor='C',amount=100,attestation=attest('C'),now=3),WithdrawCall(signer='C',seq=3,now=4),FinalizeCall(now=FINALIZE_AT),ClaimSharesCall(seq=1),ClaimSharesCall(seq=2),ClaimProceedsCall())
FAILURE:tuple[Call,...]=(CommitCall(investor='A',amount=100,attestation=attest('A'),now=1),FinalizeCall(now=FINALIZE_AT),RefundCall(seq=1))
REPORT=unwrap(CompletedReport.create(completed_on=date(2027,11,1),sha256='e'*64))
def chain(calls:tuple[Call,...])->OnChainRecord:return OnChainRecord(init=INIT,calls=calls,snapshot=snapshot_of(unwrap(replay(INIT,calls))))
def books(register:dict[str,int],committed:dict[str,int],refunded:dict[str,int])->OffChainRecords:return OffChainRecords(register=register,committed=committed,refunded=refunded,signed_off_by=sign_off('Finance lead'))
def success_evidence()->Phase6Evidence:return Phase6Evidence(chain=chain(SUCCESS),books=books({'A':30,'B':20},{'A':300,'B':200},{}),incidents=(unwrap(Incident.create(reference='INC-1',severity=IncidentSeverity.SEV3,summary='Slow page')),),comprehension_survey=REPORT,blameless_review=REPORT)
def detail_of(evidence:Phase6Evidence,criterion:int)->str:return PHASE6.evaluate_gate(evidence).criteria[criterion].detail
def test_successful_raise_passes()->None:assert PHASE6.evaluate_gate(success_evidence()).passed
def test_failed_raise_that_refunds_cleanly_passes()->None:evidence=replace(success_evidence(),chain=chain(FAILURE),books=books({},{'A':100},{'A':100}));assert PHASE6.evaluate_gate(evidence).passed
def test_chain_state_that_differs_from_the_code_fails()->None:record=chain(SUCCESS);tampered=replace(record,snapshot=replace(record.snapshot,vault=1));assert detail_of(replace(success_evidence(),chain=tampered),0).startswith('vault: coded 0, chain 1')
def test_unsettled_raise_fails()->None:evidence=replace(success_evidence(),chain=chain(SUCCESS[:-2]));assert'some commitments are still unsettled'in detail_of(evidence,0)
def test_history_the_rules_forbid_fails()->None:early=SUCCESS[:3]+(FinalizeCall(now=DEADLINE),);record=OnChainRecord(init=INIT,calls=early,snapshot=chain(SUCCESS).snapshot);assert detail_of(replace(success_evidence(),chain=record),0).startswith('the on-chain history is impossible')
def test_register_mismatch_fails_reconciliation()->None:evidence=replace(success_evidence(),books=books({'A':30,'B':19},{'A':300,'B':200},{}));assert detail_of(evidence,1)=='register for B: chain 20, records 19'
def test_withdrawn_money_must_not_appear_as_committed()->None:evidence=replace(success_evidence(),books=books({'A':30,'B':20},{'A':300,'B':200,'C':100},{}));assert detail_of(evidence,1)=='committed for C: chain 0, records 100'
def test_reconciliation_needs_a_sign_off()->None:evidence=success_evidence();unsigned=replace(evidence,books=replace(evidence.books,signed_off_by=None));assert detail_of(unsigned,1)=='matches, not yet signed off'
@pytest.mark.parametrize(('severity','passes'),[(IncidentSeverity.SEV1,False),(IncidentSeverity.SEV2,True)])
def test_incidents_above_sev2_fail(severity:IncidentSeverity,passes:bool)->None:incident=unwrap(Incident.create(reference='INC-9',severity=severity,summary='Crank stalled'));assert PHASE6.evaluate_gate(replace(success_evidence(),incidents=(incident,))).passed is passes
def test_gate_needs_the_survey_and_the_review()->None:report=PHASE6.evaluate_gate(replace(success_evidence(),comprehension_survey=None));assert unmet_names(report)==['Post-pilot comprehension survey and blameless review done'];assert report.unmet[0].detail=='missing: comprehension survey'
def test_incident_needs_a_summary()->None:assert isinstance(Incident.create(reference='INC-1',severity=IncidentSeverity.SEV4,summary=' '),Err)
def test_live_amount_excludes_withdrawn_and_refunded_money()->None:assert amount_raised(chain(SUCCESS).snapshot.commitments.values())==500;assert amount_raised(chain(FAILURE).snapshot.commitments.values())==0
def test_reading_queue_puts_the_likeliest_complaint_or_vulnerability_first()->None:
	def triage(message_id:str,complaint:float,vulnerability:float)->MessageTriage:return MessageTriage(message_id=message_id,complaint=unwrap(yes_no_output(item=message_id,task=COMPLAINT_TASK,p_yes=complaint,model=JEV_VERSION)),vulnerability=unwrap(yes_no_output(item=message_id,task=VULNERABILITY_TASK,p_yes=vulnerability,model=JEV_VERSION)))
	queue=reading_queue([triage('m1',.2,.1),triage('m2',.1,.8),triage('m3',.6,.0)]);assert[m.message_id for m in queue]==['m2','m3','m1']