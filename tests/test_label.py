from datetime import UTC,datetime,timedelta,timezone
import jcs
from pipeline.devnet import SolanaAddress
from pipeline.label import GBP,USDC,FrozenTemplate,LabelItem,LabelTemplate,RaiseTerms,Tier,format_amount,format_deadline,render_label,template_document,terms_facts
from pipeline.result import Err,Ok
from tests.helpers import sign_off,unwrap
REFUND_WORDING='If $target is not raised by $deadline, you get every penny back.'
PINNED_CANONICAL=b'{"items":[{"key":"refund","tier":"core","wording":"If $target is not raised by $deadline, you get every penny back."}],"version":"0.1"}'
PINNED_TEMPLATE_HASH='e9f56022c076b28631d430b11b64c247d3ff0c785cd5a60119b469eb08712a22'
ADDRESS=unwrap(SolanaAddress.create('11111111111111111111111111111111'))
def template()->LabelTemplate:return LabelTemplate(version='0.1',items=(LabelItem(key='refund',wording=REFUND_WORDING,tier=Tier.CORE),))
def frozen()->FrozenTemplate:return FrozenTemplate(template(),sign_off('Founder'))
def terms()->RaiseTerms:return unwrap(RaiseTerms.create(issuer='Fictional Ltd',currency=USDC,target=250000*10**6,per_investor_cap=10000*10**6,deadline=datetime(2027,3,31,17,0,tzinfo=UTC),escrow=ADDRESS,share_mint=ADDRESS))
def test_canonical_template_bytes_are_pinned()->None:assert jcs.canonicalize(template_document(template()))==PINNED_CANONICAL
def test_template_hash_is_pinned()->None:assert frozen().hash==PINNED_TEMPLATE_HASH
def test_one_character_of_wording_changes_the_template_hash()->None:edited=LabelTemplate(version='0.1',items=(LabelItem(key='refund',wording=REFUND_WORDING+' ',tier=Tier.CORE),));assert FrozenTemplate(edited,sign_off('Founder')).hash!=PINNED_TEMPLATE_HASH
def test_re_signing_does_not_change_the_template_hash()->None:assert FrozenTemplate(template(),sign_off('Someone else')).hash==PINNED_TEMPLATE_HASH
def test_facts_fill_the_wording()->None:label=unwrap(render_label(frozen(),terms_facts(terms())));assert label.texts==(('refund','If 250,000.00 USDC is not raised by 31 March 2027, 17:00 UTC, you get every penny back.'),)
def test_missing_fact_is_refused()->None:assert render_label(frozen(),{'target':'1 USDC'})==Err(('facts missing for: deadline',))
def test_label_hash_ignores_fact_order_but_not_fact_values()->None:facts=terms_facts(terms());forward=unwrap(render_label(frozen(),facts)).hash;backward=unwrap(render_label(frozen(),dict(reversed(list(facts.items()))))).hash;changed=unwrap(render_label(frozen(),facts|{'target':'250,000.01 USDC'})).hash;assert forward==backward!=changed
def test_amounts_show_whole_units_with_two_places()->None:assert format_amount(5000*10**6,USDC)=='5,000.00 USDC'
def test_amounts_never_round_away_base_units()->None:assert format_amount(1234567,USDC)=='1.234567 USDC'
def test_pence_format_as_pounds()->None:assert format_amount(123456,GBP)=='1,234.56 GBP'
def test_deadline_is_shown_in_utc()->None:bst=timezone(timedelta(hours=1));assert format_deadline(datetime(2027,6,1,18,30,tzinfo=bst))=='1 June 2027, 17:30 UTC'
def test_cap_above_target_is_refused()->None:result=RaiseTerms.create(issuer='X',currency=GBP,target=100,per_investor_cap=101,deadline=datetime(2027,1,1,tzinfo=UTC),escrow=ADDRESS,share_mint=ADDRESS);assert isinstance(result,Err)
def test_lone_dollar_sign_is_a_malformed_placeholder()->None:assert isinstance(LabelItem.create(key='cost',wording='It costs $',tier=Tier.CORE),Err)
def test_template_needs_a_core_item()->None:supporting=unwrap(LabelItem.create(key='about',wording='About us',tier=Tier.SUPPORTING));assert isinstance(LabelTemplate.create(version='0.1',items=[supporting]),Err)
def test_valid_address_parses()->None:assert isinstance(SolanaAddress.create('11111111111111111111111111111111'),Ok)