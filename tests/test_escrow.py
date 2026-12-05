from dataclasses import replace
from functools import reduce
import hypothesis.strategies as st
import pytest
from hypothesis import event,settings
from hypothesis.stateful import RuleBasedStateMachine,invariant,rule
from pipeline.escrow import REQUIRED_EXTENSIONS,Attestation,ClosingWindowWithdrawals,MintExtension,Raise,RaiseConfig,ShareMint,Status,cancel,claim_proceeds,claim_shares,commit,crank_targets,finalize,flag_material_change,init_raise,invariant_problems,is_covered,refund,run_crank,withdraw
from pipeline.result import Err,Ok,Result
from tests.helpers import CONFIG,DEADLINE,FINALIZE_AT,INVESTORS,ISSUER,MINT,OPERATOR,PRICE,PROGRAM,WALLETS,WINDOW,attest,committed,opened,unwrap
def with_commits(*pairs:tuple[str,int],config:RaiseConfig=CONFIG)->Raise:return reduce(lambda state,pair:committed(state,pair[0],pair[1]),pairs,opened(config))
def flagged(state:Raise,now:int)->Raise:return unwrap(flag_material_change(state,signer=OPERATOR,now=now))
def succeeded()->Raise:return unwrap(finalize(with_commits(('A',300),('B',200)),now=FINALIZE_AT))
def failed()->Raise:return unwrap(finalize(with_commits(('A',100)),now=FINALIZE_AT))
def balances(state:Raise)->tuple[object,...]:return dict(state.wallets),dict(state.shares),state.vault,state.mint.supply
def conserved_total(state:Raise)->int:return sum(state.wallets.values())+state.vault
def test_each_commitment_can_be_claimed_exactly_once()->None:once=unwrap(claim_shares(succeeded(),seq=1));assert isinstance(claim_shares(once,seq=1),Err)
def test_total_minted_equals_committed_over_price()->None:settled=unwrap(run_crank(succeeded()));assert settled.mint.supply==(300+200)//PRICE;assert dict(settled.shares)=={'A':30,'B':20}
def test_mint_authority_is_none_once_every_claim_is_done()->None:first=unwrap(claim_shares(succeeded(),seq=1));assert first.mint.mint_authority==PROGRAM;assert unwrap(claim_shares(first,seq=2)).mint.mint_authority is None
@pytest.mark.parametrize('pairs',[(('A',300),('B',200)),(('A',100),)])
def test_finalize_changes_no_balance(pairs:tuple[tuple[str,int],...])->None:state=with_commits(*pairs);assert balances(unwrap(finalize(state,now=FINALIZE_AT)))==balances(state)
def test_claims_cannot_run_before_finalize_even_after_the_window()->None:pending=with_commits(('A',300),('B',200));assert isinstance(claim_shares(pending,seq=1),Err);assert isinstance(claim_proceeds(pending),Err)
@pytest.mark.parametrize('state',[with_commits(('A',300),('B',200)),succeeded()])
def test_refund_needs_a_failed_finalize_or_a_cancel(state:Raise)->None:assert isinstance(refund(state,seq=1),Err)
def test_refund_works_after_a_failed_finalize()->None:assert unwrap(refund(failed(),seq=1)).wallets['A']==1000
@pytest.mark.parametrize(('now','opens'),[(DEADLINE,False),(FINALIZE_AT-1,False),(FINALIZE_AT,True)])
def test_finalize_waits_for_the_closing_window(now:int,opens:bool)->None:assert isinstance(finalize(with_commits(('A',300)),now=now),Ok)is opens
def test_flag_inside_the_window_pushes_finalize_out()->None:late_flag=flagged(with_commits(('A',300)),now=DEADLINE+50);assert isinstance(finalize(late_flag,now=FINALIZE_AT),Err);assert isinstance(finalize(late_flag,now=DEADLINE+50+WINDOW),Ok)
def test_early_flag_never_shortens_the_window()->None:assert flagged(with_commits(('A',300)),now=10).finalize_after==FINALIZE_AT
def test_flag_is_refused_once_the_window_has_closed()->None:assert isinstance(flag_material_change(with_commits(('A',300)),signer=OPERATOR,now=FINALIZE_AT),Err)
@pytest.mark.parametrize(('now','allowed'),[(FINALIZE_AT-1,True),(FINALIZE_AT,False),(FINALIZE_AT+500,False)])
def test_covered_right_ends_at_finalize_after_even_before_finalize_runs(now:int,allowed:bool)->None:state=flagged(with_commits(('A',300)),now=5);assert isinstance(withdraw(state,signer='A',seq=1,now=now),Ok)is allowed
def test_top_up_after_a_flag_is_not_covered()->None:state=committed(flagged(with_commits(('A',100)),now=5),'A',100,now=6);assert isinstance(withdraw(state,signer='A',seq=3,now=DEADLINE),Err);assert isinstance(withdraw(state,signer='A',seq=1,now=DEADLINE),Ok)
def test_order_within_one_second_is_exact()->None:before_flag=flagged(committed(opened(),'A',100,now=5),now=5);after_flag=committed(flagged(opened(),now=5),'A',100,now=5);assert is_covered(before_flag,1);assert not is_covered(after_flag,2)
def test_crank_walks_the_sequence_and_skips_closed_accounts()->None:state=flagged(with_commits(('A',100),('B',300)),now=5);state=committed(unwrap(withdraw(committed(state,'C',200,now=6),signer='A',seq=1,now=7)),'A',100,now=8);assert crank_targets(state)==(2,4,5)
def test_uncovered_commitment_cannot_withdraw_after_the_deadline()->None:assert isinstance(withdraw(with_commits(('A',300)),signer='A',seq=1,now=DEADLINE),Err)
@pytest.mark.parametrize(('now','allowed'),[(DEADLINE+50,True),(FINALIZE_AT,False)])
def test_everyone_may_withdraw_during_the_window_when_the_setting_says_so(now:int,allowed:bool)->None:everyone=replace(CONFIG,closing_window_withdrawals=ClosingWindowWithdrawals.EVERYONE);state=with_commits(('A',300),config=everyone);assert isinstance(withdraw(state,signer='A',seq=1,now=now),Ok)is allowed
def test_withdraw_closes_the_whole_commitment_and_frees_the_cap()->None:out=unwrap(withdraw(with_commits(('A',300)),signer='A',seq=1,now=2));assert 1 not in out.commitments and out.investor_totals['A']==0;assert committed(out,'A',300,now=3).investor_totals['A']==300
def test_only_the_owner_can_withdraw()->None:assert isinstance(withdraw(with_commits(('A',300)),signer='B',seq=1,now=2),Err)
def test_cap_counts_every_commitment_of_one_investor()->None:state=committed(with_commits(('A',200)),'A',100,now=2);assert isinstance(commit(state,investor='A',amount=10,attestation=attest('A'),now=3),Err)
def test_cancel_leaves_only_refunds()->None:cancelled=unwrap(cancel(with_commits(('A',300),('B',200)),signer=OPERATOR));blocked:list[Result[Raise]]=[commit(cancelled,investor='C',amount=100,attestation=attest('C'),now=1),withdraw(cancelled,signer='A',seq=1,now=1),flag_material_change(cancelled,signer=OPERATOR,now=1),finalize(cancelled,now=FINALIZE_AT),claim_shares(cancelled,seq=1),claim_proceeds(cancelled),cancel(cancelled,signer=OPERATOR)];assert all(isinstance(r,Err)for r in blocked);assert unwrap(run_crank(cancelled)).wallets==WALLETS
def test_cancel_is_still_possible_after_the_window_until_finalize()->None:assert isinstance(cancel(with_commits(('A',300)),signer=OPERATOR),Ok);assert isinstance(cancel(succeeded(),signer=OPERATOR),Err)
def test_proceeds_go_to_the_issuer_multisig_once()->None:paid=unwrap(claim_proceeds(succeeded()));assert paid.wallets[ISSUER]==500 and isinstance(claim_proceeds(paid),Err)
@pytest.mark.parametrize(('mint','problem'),[(replace(MINT,extensions=REQUIRED_EXTENSIONS-{MintExtension.NON_TRANSFERABLE}),'exactly'),(replace(MINT,supply=1),'supply 0'),(replace(MINT,mint_authority='someone'),'mint authority'),(replace(MINT,permanent_delegate='someone'),'registrar')])
def test_init_checks_the_pre_created_share_mint(mint:ShareMint,problem:str)->None:result=init_raise(signer=OPERATOR,config=CONFIG,mint=mint,wallets=WALLETS,now=0);assert isinstance(result,Err)and problem in result.reasons[0]
@pytest.mark.parametrize('config',[replace(CONFIG,target=CONFIG.hard_cap+1),replace(CONFIG,closing_window=0)])
def test_init_refuses_bad_terms(config:RaiseConfig)->None:assert isinstance(init_raise(signer=OPERATOR,config=config,mint=MINT,wallets=WALLETS,now=0),Err)
def test_only_the_operator_can_init_flag_or_cancel()->None:state=with_commits(('A',300));assert isinstance(init_raise(signer='A',config=CONFIG,mint=MINT,wallets=WALLETS,now=0),Err);assert isinstance(flag_material_change(state,signer='A',now=2),Err);assert isinstance(cancel(state,signer='A'),Err)
@pytest.mark.parametrize(('investor','amount','attestation'),[('A',105,attest('A')),('A',310,attest('A')),('Mallory',100,attest('Mallory')),('A',100,attest('B')),('A',100,replace(attest('A'),credential='other'))])
def test_commit_refusals(investor:str,amount:int,attestation:Attestation)->None:assert isinstance(commit(opened(),investor=investor,amount=amount,attestation=attestation,now=1),Err)
def test_commit_respects_the_hard_cap()->None:two=with_commits(('A',300),('B',300),config=replace(CONFIG,hard_cap=800));assert isinstance(commit(two,investor='C',amount=210,attestation=attest('C'),now=1),Err);assert committed(two,'C',200).vault==800
def test_commit_closes_at_the_deadline()->None:assert isinstance(commit(opened(),investor='A',amount=100,attestation=attest('A'),now=DEADLINE),Err)
class EscrowMachine(RuleBasedStateMachine):
	scope=ClosingWindowWithdrawals.COVERED_ONLY
	def __init__(self)->None:super().__init__();self.state=opened(replace(CONFIG,target=150,hard_cap=700,closing_window_withdrawals=self.scope));self.now=0;self.total=conserved_total(self.state)
	def apply(self,result:Result[Raise])->None:
		if isinstance(result,Ok):self.state=result.value
	def pick(self,index:int)->int:live=sorted(self.state.commitments);return live[index%len(live)]if live else 1
	@rule(investor=st.sampled_from(INVESTORS),shares=st.integers(-1,31),extra=st.sampled_from((0,0,0,1)))
	def commit_some(self,investor:str,shares:int,extra:int)->None:amount=shares*PRICE+extra;self.apply(commit(self.state,investor=investor,amount=amount,attestation=attest(investor),now=self.now))
	@rule(index=st.integers(0,20),as_owner=st.booleans())
	def withdraw_one(self,index:int,as_owner:bool)->None:seq=self.pick(index);commitment=self.state.commitments.get(seq);owner=commitment.investor if commitment else'A';open_window=self.state.status is Status.OPEN and self.now<self.state.finalize_after;must_work=as_owner and commitment is not None and open_window and is_covered(self.state,seq);result=withdraw(self.state,signer=owner if as_owner else'B',seq=seq,now=self.now);assert isinstance(result,Ok)or not must_work;assert isinstance(result,Err)or self.now<self.state.finalize_after;self.apply(result)
	@rule(signer=st.sampled_from((OPERATOR,'A')))
	def flag(self,signer:str)->None:result=flag_material_change(self.state,signer=signer,now=self.now);assert isinstance(result,Err)or self.now<self.state.finalize_after and result.value.finalize_after>=self.now+WINDOW;self.apply(result)
	@rule(seconds=st.integers(0,150))
	def wait(self,seconds:int)->None:self.now+=seconds
	@rule()
	def pass_the_deadline(self)->None:self.now=max(self.now,DEADLINE)
	@rule()
	def pass_the_window(self)->None:self.now=max(self.now,self.state.finalize_after)
	@rule()
	def finalize_without_moving_anything(self)->None:before,opens_at=balances(self.state),self.state.finalize_after;result=finalize(self.state,now=self.now);assert isinstance(result,Err)or self.now>=opens_at;self.apply(result);assert balances(self.state)==before
	@rule(index=st.integers(0,20))
	def claim(self,index:int)->None:self.apply(claim_shares(self.state,seq=self.pick(index)))
	@rule()
	def proceeds(self)->None:self.apply(claim_proceeds(self.state))
	@rule(index=st.integers(0,20))
	def refund_one(self,index:int)->None:self.apply(refund(self.state,seq=self.pick(index)))
	@rule(signer=st.sampled_from((OPERATOR,'A')),roll=st.integers(0,9))
	def cancel_raise(self,signer:str,roll:int)->None:
		if roll==0:self.apply(cancel(self.state,signer=signer))
	@rule()
	def crank(self)->None:self.apply(run_crank(self.state))
	@invariant()
	def invariants_hold(self)->None:assert invariant_problems(self.state)==()
	@invariant()
	def stablecoins_are_conserved(self)->None:assert conserved_total(self.state)==self.total
	@invariant()
	def record_reach(self)->None:event(f"status {self.state.status.value}");event(f"mint authority {"revoked"if self.state.mint.mint_authority is None else"held"}");event(f"material change flagged: {self.state.last_flag_seq>0}");event(f"window extended: {self.state.finalize_after>FINALIZE_AT}")
class EveryoneMayWithdrawMachine(EscrowMachine):scope=ClosingWindowWithdrawals.EVERYONE
EXPLORATION=settings(max_examples=1000,stateful_step_count=40,deadline=None)
TestEscrowMachine=EscrowMachine.TestCase
TestEscrowMachine.settings=EXPLORATION
TestEveryoneMayWithdrawMachine=EveryoneMayWithdrawMachine.TestCase
TestEveryoneMayWithdrawMachine.settings=EXPLORATION