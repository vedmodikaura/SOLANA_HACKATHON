from collections.abc import Iterable,Mapping,Sequence
from dataclasses import dataclass,replace
from enum import Enum
from functools import reduce
from typing import Final,assert_never
from pipeline.result import Ok,Result,build,then
from pipeline.validation import Check,failed_checks,is_blank
class EscrowInstruction(Enum):INIT_RAISE='init_raise';COMMIT='commit';WITHDRAW='withdraw';FLAG_MATERIAL_CHANGE='flag_material_change';FINALIZE='finalize';CLAIM_SHARES='claim_shares';CLAIM_PROCEEDS='claim_proceeds';REFUND='refund';CANCEL='cancel'
class Status(Enum):OPEN='open';SUCCEEDED='succeeded';FAILED='failed';CANCELLED='cancelled'
class Settlement(Enum):PENDING='pending';CLAIMED='claimed';REFUNDED='refunded'
class ClosingWindowWithdrawals(Enum):EVERYONE='every investor may withdraw during the closing window';COVERED_ONLY='during the closing window, only commitments covered by a material change may withdraw'
class MintExtension(Enum):NON_TRANSFERABLE='NonTransferable';PERMANENT_DELEGATE='PermanentDelegate';METADATA_POINTER='MetadataPointer';TOKEN_METADATA='TokenMetadata'
REQUIRED_EXTENSIONS:Final=frozenset(MintExtension)
REFUNDABLE:Final=frozenset({Status.FAILED,Status.CANCELLED})
@dataclass(frozen=True,kw_only=True)
class RaiseConfig:operator:str;issuer:str;registrar:str;program_address:str;stablecoin:str;credential:str;target:int;hard_cap:int;per_investor_cap:int;share_price:int;deadline:int;closing_window:int;closing_window_withdrawals:ClosingWindowWithdrawals
def config_problems(config:RaiseConfig)->tuple[str,...]:names=config.operator,config.issuer,config.registrar,config.program_address,config.stablecoin,config.credential;return failed_checks(Check(not any(is_blank(n)for n in names),'every party and the credential must be named'),Check(config.share_price>0,'the share price must be positive'),Check(0<config.target<=config.hard_cap,'the target must be positive and at most the hard cap'),Check(config.share_price<=config.per_investor_cap<=config.hard_cap,'the per-investor cap must buy at least one share and stay within the hard cap'),Check(config.closing_window>0,'the closing window must be longer than zero'))
@dataclass(frozen=True,kw_only=True)
class ShareMint:extensions:frozenset[MintExtension];supply:int;mint_authority:str|None;permanent_delegate:str
@dataclass(frozen=True,kw_only=True)
class Attestation:credential:str;subject:str;expires_at:int
@dataclass(frozen=True,kw_only=True)
class Commitment:investor:str;amount:int;settlement:Settlement
@dataclass(frozen=True,kw_only=True)
class Raise:config:RaiseConfig;status:Status;mint:ShareMint;vault:int;finalize_after:int;seq:int;last_flag_seq:int;commitments:Mapping[int,Commitment];investor_totals:Mapping[str,int];wallets:Mapping[str,int];shares:Mapping[str,int]
def init_raise(*,signer:str,config:RaiseConfig,mint:ShareMint,wallets:Mapping[str,int],now:int)->Result[Raise]:return build(config_problems(config)+init_problems(signer,config,mint,now)+balance_problems(wallets),lambda:Raise(config=config,status=Status.OPEN,mint=mint,vault=0,finalize_after=config.deadline+config.closing_window,seq=0,last_flag_seq=0,commitments={},investor_totals={},wallets=dict(wallets),shares={}))
def init_problems(signer:str,config:RaiseConfig,mint:ShareMint,now:int)->tuple[str,...]:return failed_checks(Check(signer==config.operator,'only the operator can set up the raise'),Check(now<config.deadline,'the deadline must be in the future'),Check(mint.extensions==REQUIRED_EXTENSIONS,'the share mint must carry exactly NonTransferable, PermanentDelegate and metadata'),Check(mint.supply==0,'the share mint must start at supply 0'),Check(mint.mint_authority==config.program_address,"the raise's program address must hold mint authority"),Check(mint.permanent_delegate==config.registrar,"the permanent delegate must be the registrar's multisig"))
def balance_problems(wallets:Mapping[str,int])->tuple[str,...]:return failed_checks(Check(all(b>=0 for b in wallets.values()),'balances cannot be negative'))
def commit(state:Raise,*,investor:str,amount:int,attestation:Attestation,now:int)->Result[Raise]:return build(commit_problems(state,investor,amount,attestation,now),lambda:replace(state,vault=state.vault+amount,seq=state.seq+1,wallets=adjusted(state.wallets,investor,-amount),commitments={**state.commitments,state.seq+1:Commitment(investor=investor,amount=amount,settlement=Settlement.PENDING)},investor_totals=adjusted(state.investor_totals,investor,amount)))
def commit_problems(state:Raise,investor:str,amount:int,attestation:Attestation,now:int)->tuple[str,...]:config=state.config;return failed_checks(Check(state.status is Status.OPEN and now<config.deadline,'the raise is not taking commitments'),Check(attestation_holds(attestation,config.credential,investor,now),'no valid eligibility attestation'),Check(amount>0 and amount%config.share_price==0,'the amount must buy a whole number of shares'),Check(state.investor_totals.get(investor,0)+amount<=config.per_investor_cap,'over the per-investor cap'),Check(state.vault+amount<=config.hard_cap,'over the hard cap'),Check(state.wallets.get(investor,0)>=amount,'not enough stablecoins'))
def withdraw(state:Raise,*,signer:str,seq:int,now:int)->Result[Raise]:return build(withdraw_problems(state,signer,seq,now),lambda:closed(state,seq))
def withdraw_problems(state:Raise,signer:str,seq:int,now:int)->tuple[str,...]:commitment=state.commitments.get(seq);return failed_checks(Check(commitment is not None,'no such commitment'),Check(commitment is None or signer==commitment.investor,'only the investor can withdraw their commitment'),Check(state.status is Status.OPEN,'the raise has been cancelled'),Check(now<state.finalize_after,'withdrawals ended when the closing window closed'),Check(now<state.config.deadline or everyone_may_withdraw(state)or is_covered(state,seq),'this commitment has no withdrawal right after the deadline'))
def everyone_may_withdraw(state:Raise)->bool:return state.config.closing_window_withdrawals is ClosingWindowWithdrawals.EVERYONE
def is_covered(state:Raise,seq:int)->bool:return seq<state.last_flag_seq
def closed(state:Raise,seq:int)->Raise:commitment=state.commitments[seq];return replace(state,vault=state.vault-commitment.amount,wallets=adjusted(state.wallets,commitment.investor,commitment.amount),commitments={n:c for(n,c)in state.commitments.items()if n!=seq},investor_totals=adjusted(state.investor_totals,commitment.investor,-commitment.amount))
def flag_material_change(state:Raise,*,signer:str,now:int)->Result[Raise]:return build(failed_checks(Check(signer==state.config.operator,'only the operator can flag a material change'),Check(state.status is Status.OPEN,'the raise has been cancelled'),Check(now<state.finalize_after,"the closing window has closed; the operator's lever now is cancel")),lambda:replace(state,seq=state.seq+1,last_flag_seq=state.seq+1,finalize_after=max(state.finalize_after,now+state.config.closing_window)))
def finalize(state:Raise,*,now:int)->Result[Raise]:return build(failed_checks(Check(state.status is Status.OPEN,'the raise is already settled'),Check(now>=state.finalize_after,f"finalize opens at {state.finalize_after}")),lambda:replace(state,status=Status.SUCCEEDED if state.vault>=state.config.target else Status.FAILED))
def claim_shares(state:Raise,*,seq:int)->Result[Raise]:return build(claim_problems(state,seq),lambda:after_mint(minted(state,seq)))
def claim_problems(state:Raise,seq:int)->tuple[str,...]:return failed_checks(Check(state.status is Status.SUCCEEDED,'shares can only be claimed after a successful finalize'),Check(is_pending(state,seq),'no unsettled commitment'),Check(state.mint.mint_authority==state.config.program_address,'the program no longer holds mint authority'))
def minted(state:Raise,seq:int)->Raise:commitment=state.commitments[seq];allocation=commitment.amount//state.config.share_price;return replace(state,shares=adjusted(state.shares,commitment.investor,allocation),commitments=settled(state.commitments,seq,Settlement.CLAIMED),mint=replace(state.mint,supply=state.mint.supply+allocation))
def after_mint(state:Raise)->Raise:
	if state.mint.supply==total_allocation(state):return replace(state,mint=replace(state.mint,mint_authority=None))
	return state
def claim_proceeds(state:Raise)->Result[Raise]:return build(failed_checks(Check(state.status is Status.SUCCEEDED,'proceeds can only be claimed after a successful finalize'),Check(state.vault>0,'proceeds already paid')),lambda:replace(state,vault=0,wallets=adjusted(state.wallets,state.config.issuer,state.vault)))
def refund(state:Raise,*,seq:int)->Result[Raise]:return build(failed_checks(Check(state.status in REFUNDABLE,'refunds need a failed finalize or a cancellation'),Check(is_pending(state,seq),'no unsettled commitment')),lambda:refunded(state,seq))
def refunded(state:Raise,seq:int)->Raise:commitment=state.commitments[seq];return replace(state,vault=state.vault-commitment.amount,wallets=adjusted(state.wallets,commitment.investor,commitment.amount),commitments=settled(state.commitments,seq,Settlement.REFUNDED))
def cancel(state:Raise,*,signer:str)->Result[Raise]:return build(failed_checks(Check(signer==state.config.operator,'only the operator can cancel'),Check(state.status is Status.OPEN,'only a raise that has not been finalized can be cancelled')),lambda:replace(state,status=Status.CANCELLED))
def crank_targets(state:Raise)->tuple[int,...]:return tuple(n for n in range(1,state.seq+1)if is_pending(state,n))
def settle(state:Raise,*,seq:int)->Result[Raise]:
	if state.status is Status.SUCCEEDED:return claim_shares(state,seq=seq)
	return refund(state,seq=seq)
def run_crank(state:Raise)->Result[Raise]:start:Result[Raise]=Ok(state);return reduce(lambda result,seq:then(result,lambda s:settle(s,seq=seq)),crank_targets(state),start)
@dataclass(frozen=True,kw_only=True)
class InitCall:signer:str;config:RaiseConfig;mint:ShareMint;now:int
@dataclass(frozen=True,kw_only=True)
class CommitCall:investor:str;amount:int;attestation:Attestation;now:int
@dataclass(frozen=True,kw_only=True)
class WithdrawCall:signer:str;seq:int;now:int
@dataclass(frozen=True,kw_only=True)
class FlagCall:signer:str;now:int
@dataclass(frozen=True,kw_only=True)
class FinalizeCall:now:int
@dataclass(frozen=True,kw_only=True)
class ClaimSharesCall:seq:int
@dataclass(frozen=True)
class ClaimProceedsCall:0
@dataclass(frozen=True,kw_only=True)
class RefundCall:seq:int
@dataclass(frozen=True,kw_only=True)
class CancelCall:signer:str
type Call=CommitCall|WithdrawCall|FlagCall|FinalizeCall|ClaimSharesCall|ClaimProceedsCall|RefundCall|CancelCall
def apply_call(state:Raise,call:Call)->Result[Raise]:
	match call:
		case CommitCall():return commit(state,investor=call.investor,amount=call.amount,attestation=call.attestation,now=call.now)
		case WithdrawCall():return withdraw(state,signer=call.signer,seq=call.seq,now=call.now)
		case FlagCall():return flag_material_change(state,signer=call.signer,now=call.now)
		case FinalizeCall():return finalize(state,now=call.now)
		case ClaimSharesCall():return claim_shares(state,seq=call.seq)
		case ClaimProceedsCall():return claim_proceeds(state)
		case RefundCall():return refund(state,seq=call.seq)
		case CancelCall():return cancel(state,signer=call.signer)
		case _:assert_never(call)
def replay(init:InitCall,calls:Sequence[Call])->Result[Raise]:opened=init_raise(signer=init.signer,config=init.config,mint=init.mint,wallets=funding(calls),now=init.now);return reduce(lambda result,call:then(result,lambda s:apply_call(s,call)),calls,opened)
def funding(calls:Iterable[Call])->dict[str,int]:return sums_by((c.investor,c.amount)for c in calls if isinstance(c,CommitCall))
def is_pending(state:Raise,seq:int)->bool:commitment=state.commitments.get(seq);return commitment is not None and commitment.settlement is Settlement.PENDING
def attestation_holds(attestation:Attestation,credential:str,investor:str,now:int)->bool:return attestation.credential==credential and attestation.subject==investor and now<attestation.expires_at
def adjusted[K](balances:Mapping[K,int],holder:K,delta:int)->dict[K,int]:return{**balances,holder:balances.get(holder,0)+delta}
def settled(commitments:Mapping[int,Commitment],seq:int,settlement:Settlement)->dict[int,Commitment]:return{**commitments,seq:replace(commitments[seq],settlement=settlement)}
def per_investor(commitments:Iterable[Commitment])->dict[str,int]:return sums_by((c.investor,c.amount)for c in commitments)
def sums_by(pairs:Iterable[tuple[str,int]])->dict[str,int]:start:dict[str,int]={};return reduce(lambda totals,pair:adjusted(totals,pair[0],pair[1]),pairs,start)
def total_allocation(state:Raise)->int:return sum(c.amount for c in state.commitments.values())//state.config.share_price
def claimed_allocation(state:Raise)->int:claimed=sum(c.amount for c in state.commitments.values()if c.settlement is Settlement.CLAIMED);return claimed//state.config.share_price
def amount_raised(commitments:Iterable[Commitment])->int:return sum(c.amount for c in commitments if c.settlement is not Settlement.REFUNDED)
def fully_claimed(state:Raise)->bool:return state.status is Status.SUCCEEDED and all(c.settlement is Settlement.CLAIMED for c in state.commitments.values())
def vault_matches(state:Raise)->bool:
	total=sum(c.amount for c in state.commitments.values())
	if state.status is Status.SUCCEEDED:return state.vault in(0,total)
	return state.vault==sum(c.amount for c in state.commitments.values()if c.settlement is Settlement.PENDING)
def investor_totals_match(state:Raise)->bool:expected=per_investor(state.commitments.values());return{i:t for(i,t)in state.investor_totals.items()if t}=={i:t for(i,t)in expected.items()if t}
def sequence_consistent(state:Raise)->bool:return all(1<=n<=state.seq for n in state.commitments)and 0<=state.last_flag_seq<=state.seq and state.last_flag_seq not in state.commitments
def invariant_problems(state:Raise)->tuple[str,...]:config=state.config;amounts=[c.amount for c in state.commitments.values()];return failed_checks(Check(vault_matches(state),'the vault does not match the commitments'),Check(investor_totals_match(state),"an investor's running total does not match their commitments"),Check(all(t<=config.per_investor_cap for t in state.investor_totals.values()),'over the per-investor cap'),Check(sum(amounts)<=config.hard_cap,'commitments exceed the hard cap'),Check(all(a>0 and a%config.share_price==0 for a in amounts),'a commitment holds a fractional share'),Check(sequence_consistent(state),'sequence numbers are inconsistent'),Check(state.mint.supply==sum(state.shares.values()),'share supply differs from share balances'),Check(state.mint.supply==claimed_allocation(state),'share supply differs from claimed allocations'),Check(state.mint.mint_authority==(None if fully_claimed(state)else config.program_address),'mint authority must be revoked exactly when every claim is done'),Check(state.finalize_after>=config.deadline+config.closing_window,'finalize could open before a full closing window'),Check(state.vault>=0 and all(b>=0 for b in state.wallets.values()),'a balance went negative'))