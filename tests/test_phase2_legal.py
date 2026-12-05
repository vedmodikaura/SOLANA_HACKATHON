from dataclasses import replace
from datetime import date
import pytest
from pipeline.phase import Phase
from pipeline.phase2_legal import SMALL_OFFER_LIMIT,CounselMemo,EarlierOffer,Pence,Phase2Evidence,Phase2Legal,VendorView,lookback_start,small_offer_exception_applies
from pipeline.result import Err
from tests.helpers import cleared_phase0,memo,phase2_passing_evidence,unmet_names,unwrap
PHASE2:Phase[Phase2Evidence]=Phase2Legal(after=cleared_phase0())
OFFER_DAY=date(2026,12,5)
MEMO_HASH='a'*64
def earlier(first_made:date,closed:date,pounds:int)->EarlierOffer:return unwrap(EarlierOffer.create(first_made=first_made,closed=closed,max_consideration=Pence(pounds*100)))
def test_gate_passes_with_memo_and_decision()->None:assert PHASE2.evaluate_gate(phase2_passing_evidence()).passed
def test_memo_saying_authorisation_is_needed_fails_the_gate()->None:report=PHASE2.evaluate_gate(replace(phase2_passing_evidence(),counsel_memo=memo(VendorView.AUTHORISATION_NEEDED)));assert report.unmet[0].detail.endswith('the team needs FCA authorisation')
def test_gate_needs_a_settlement_decision()->None:report=PHASE2.evaluate_gate(replace(phase2_passing_evidence(),settlement=None));assert unmet_names(report)==['Stablecoin decision made']
def test_memo_hash_must_be_sha256_hex()->None:result=CounselMemo.create(counsel='Counsel LLP',issued_on=OFFER_DAY,sha256='A'*64,vendor_view=VendorView.NOT_ANSWERED);assert isinstance(result,Err)
def test_offer_of_exactly_five_million_is_excepted()->None:assert small_offer_exception_applies(max_consideration=SMALL_OFFER_LIMIT,first_made=OFFER_DAY,earlier_small_offers=())
def test_one_penny_over_five_million_is_not()->None:over=Pence(SMALL_OFFER_LIMIT+1);assert not small_offer_exception_applies(max_consideration=over,first_made=OFFER_DAY,earlier_small_offers=())
@pytest.mark.parametrize(('closed','counts'),[(date(2025,12,6),True),(date(2025,12,5),False)])
def test_earlier_offer_counts_only_if_open_in_the_twelve_months(closed:date,counts:bool)->None:prior=earlier(date(2025,6,1),closed,1000000);applies=small_offer_exception_applies(max_consideration=Pence(4500000*100),first_made=OFFER_DAY,earlier_small_offers=(prior,));assert applies is not counts
def test_lookback_handles_a_leap_day()->None:assert lookback_start(date(2028,2,29))==date(2027,3,1)
def test_offer_cannot_close_before_it_opens()->None:result=EarlierOffer.create(first_made=OFFER_DAY,closed=date(2026,12,4),max_consideration=Pence(0));assert isinstance(result,Err)