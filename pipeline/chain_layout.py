import hashlib
from collections.abc import Iterable,Sequence
from dataclasses import dataclass
from typing import Final,assert_never
from solders.pubkey import Pubkey
from pipeline.escrow import Attestation,Call,CancelCall,ClaimProceedsCall,ClaimSharesCall,ClosingWindowWithdrawals,CommitCall,EscrowInstruction,FinalizeCall,FlagCall,InitCall,MintExtension,RaiseConfig,RefundCall,Settlement,ShareMint,Status,WithdrawCall
class LayoutError(Exception):0
TOKEN_PROGRAM:Final='TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA'
TOKEN_2022_PROGRAM:Final='TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb'
TOKEN_PROGRAMS:Final=frozenset({TOKEN_PROGRAM,TOKEN_2022_PROGRAM})
COMMITMENT_SEED:Final=b'commitment'
MINT_BASE_SIZE:Final=82
TOKEN_ACCOUNT_SIZE:Final=165
MINT_ACCOUNT_TYPE:Final=1
TOKEN_ACCOUNT_TYPE:Final=2
EXTENSION_TYPES:Final={9:MintExtension.NON_TRANSFERABLE,12:MintExtension.PERMANENT_DELEGATE,18:MintExtension.METADATA_POINTER,19:MintExtension.TOKEN_METADATA}
EXTENSION_CODES:Final={extension:code for(code,extension)in EXTENSION_TYPES.items()}
STATUS_CODES:Final=(Status.OPEN,Status.SUCCEEDED,Status.FAILED,Status.CANCELLED)
SETTLEMENT_CODES:Final=(Settlement.PENDING,Settlement.CLAIMED,Settlement.REFUNDED)
WINDOW_CODES:Final=(ClosingWindowWithdrawals.EVERYONE,ClosingWindowWithdrawals.COVERED_ONLY)
EVENT_NAMES:Final={EscrowInstruction.INIT_RAISE:'RaiseInitialized',EscrowInstruction.COMMIT:'Committed',EscrowInstruction.WITHDRAW:'Withdrawn',EscrowInstruction.FLAG_MATERIAL_CHANGE:'MaterialChangeFlagged',EscrowInstruction.FINALIZE:'Finalized',EscrowInstruction.CLAIM_SHARES:'SharesClaimed',EscrowInstruction.CLAIM_PROCEEDS:'ProceedsClaimed',EscrowInstruction.REFUND:'Refunded',EscrowInstruction.CANCEL:'Cancelled'}
def discriminator(namespace:str,name:str)->bytes:return hashlib.sha256(f"{namespace}:{name}".encode()).digest()[:8]
RAISE_DISCRIMINATOR:Final=discriminator('account','Raise')
COMMITMENT_DISCRIMINATOR:Final=discriminator('account','Commitment')
EVENT_DISCRIMINATORS:Final={instruction:discriminator('event',name)for(instruction,name)in EVENT_NAMES.items()}
EVENTS_BY_DISCRIMINATOR:Final={tag:instruction for(instruction,tag)in EVENT_DISCRIMINATORS.items()}
class Cursor:
	def __init__(self,data:bytes,what:str)->None:self.data=data;self.what=what;self.at=0
	def take(self,size:int)->bytes:
		end=self.at+size
		if end>len(self.data):raise LayoutError(f"{self.what} is too short: needed {end} bytes, got {len(self.data)}")
		chunk=self.data[self.at:end];self.at=end;return chunk
	def uint(self,size:int)->int:return int.from_bytes(self.take(size),'little')
	def int64(self)->int:return int.from_bytes(self.take(8),'little',signed=True)
	def pubkey(self)->str:return str(Pubkey(self.take(32)))
	def option_pubkey(self)->str|None:
		match self.uint(1):
			case 0:return None
			case 1:return self.pubkey()
			case tag:raise LayoutError(f"{self.what} has an invalid option tag {tag}")
	def code[E](self,codes:Sequence[E],what:str)->E:
		number=self.uint(1)
		if number>=len(codes):raise LayoutError(f"{self.what} has an unknown {what} code {number}")
		return codes[number]
	def expect(self,tag:bytes)->None:
		if self.take(len(tag))!=tag:raise LayoutError(f"{self.what} has the wrong discriminator")
	def end(self)->None:
		if self.at!=len(self.data):raise LayoutError(f"{self.what} has {len(self.data)-self.at} unexpected trailing bytes")
class Writer:
	def __init__(self)->None:self.parts:list[bytes]=[]
	def raw(self,data:bytes)->'Writer':self.parts.append(data);return self
	def uint(self,value:int,size:int)->'Writer':return self.raw(value.to_bytes(size,'little'))
	def int64(self,value:int)->'Writer':return self.raw(value.to_bytes(8,'little',signed=True))
	def pubkey(self,address:str)->'Writer':return self.raw(bytes(Pubkey.from_string(address)))
	def option_pubkey(self,address:str|None)->'Writer':return self.uint(0,1)if address is None else self.uint(1,1).pubkey(address)
	def code[E](self,codes:Sequence[E],value:E)->'Writer':return self.uint(codes.index(value),1)
	def done(self)->bytes:return b''.join(self.parts)
@dataclass(frozen=True,kw_only=True)
class RaiseAccount:share_mint:str;vault:str;status:Status;seq:int;last_flag_seq:int;finalize_after:int;event_count:int
def decode_raise_account(data:bytes)->RaiseAccount:c=Cursor(data,'raise account');c.expect(RAISE_DISCRIMINATOR);return RaiseAccount(share_mint=c.pubkey(),vault=c.pubkey(),status=c.code(STATUS_CODES,'status'),seq=c.uint(8),last_flag_seq=c.uint(8),finalize_after=c.int64(),event_count=c.uint(8))
def encode_raise_account(a:RaiseAccount)->bytes:return Writer().raw(RAISE_DISCRIMINATOR).pubkey(a.share_mint).pubkey(a.vault).code(STATUS_CODES,a.status).uint(a.seq,8).uint(a.last_flag_seq,8).int64(a.finalize_after).uint(a.event_count,8).done()
@dataclass(frozen=True,kw_only=True)
class CommitmentAccount:raise_address:str;seq:int;investor:str;amount:int;settlement:Settlement
def decode_commitment_account(data:bytes)->CommitmentAccount:c=Cursor(data,'commitment account');c.expect(COMMITMENT_DISCRIMINATOR);return CommitmentAccount(raise_address=c.pubkey(),seq=c.uint(8),investor=c.pubkey(),amount=c.uint(8),settlement=c.code(SETTLEMENT_CODES,'settlement'))
def encode_commitment_account(a:CommitmentAccount)->bytes:return Writer().raw(COMMITMENT_DISCRIMINATOR).pubkey(a.raise_address).uint(a.seq,8).pubkey(a.investor).uint(a.amount,8).code(SETTLEMENT_CODES,a.settlement).done()
def commitment_address(program:str,raise_address:str,seq:int)->str:address,_bump=Pubkey.find_program_address([COMMITMENT_SEED,bytes(Pubkey.from_string(raise_address)),seq.to_bytes(8,'little')],Pubkey.from_string(program));return str(address)
@dataclass(frozen=True,kw_only=True)
class MintAccount:mint_authority:str|None;supply:int
def is_extended_as(data:bytes,account_type:int)->bool:return len(data)>TOKEN_ACCOUNT_SIZE and data[TOKEN_ACCOUNT_SIZE]==account_type
def decode_mint(data:bytes)->MintAccount:
	if not(len(data)==MINT_BASE_SIZE or is_extended_as(data,MINT_ACCOUNT_TYPE)):raise LayoutError('the share mint is not a mint account')
	c=Cursor(data,'mint');tag=c.uint(4);authority=c.take(32);supply=c.uint(8)
	match tag:
		case 0:return MintAccount(mint_authority=None,supply=supply)
		case 1:return MintAccount(mint_authority=str(Pubkey(authority)),supply=supply)
		case _:raise LayoutError(f"the mint has an invalid authority tag {tag}")
def encode_mint(m:MintAccount)->bytes:authority=bytes(32)if m.mint_authority is None else bytes(Pubkey.from_string(m.mint_authority));return Writer().uint(0 if m.mint_authority is None else 1,4).raw(authority).uint(m.supply,8).uint(0,1).uint(1,1).uint(0,4).raw(bytes(32)).raw(bytes(TOKEN_ACCOUNT_SIZE-MINT_BASE_SIZE)).uint(MINT_ACCOUNT_TYPE,1).done()
@dataclass(frozen=True,kw_only=True)
class TokenAccount:mint:str;owner:str;amount:int
def decode_token_account(data:bytes)->TokenAccount:
	if not(len(data)==TOKEN_ACCOUNT_SIZE or is_extended_as(data,TOKEN_ACCOUNT_TYPE)):raise LayoutError('not a token account')
	c=Cursor(data,'token account');return TokenAccount(mint=c.pubkey(),owner=c.pubkey(),amount=c.uint(8))
def encode_token_account(a:TokenAccount)->bytes:return Writer().pubkey(a.mint).pubkey(a.owner).uint(a.amount,8).raw(bytes(TOKEN_ACCOUNT_SIZE-72)).done()
def instruction_of(call:InitCall|Call)->EscrowInstruction:
	match call:
		case InitCall():return EscrowInstruction.INIT_RAISE
		case CommitCall():return EscrowInstruction.COMMIT
		case WithdrawCall():return EscrowInstruction.WITHDRAW
		case FlagCall():return EscrowInstruction.FLAG_MATERIAL_CHANGE
		case FinalizeCall():return EscrowInstruction.FINALIZE
		case ClaimSharesCall():return EscrowInstruction.CLAIM_SHARES
		case ClaimProceedsCall():return EscrowInstruction.CLAIM_PROCEEDS
		case RefundCall():return EscrowInstruction.REFUND
		case CancelCall():return EscrowInstruction.CANCEL
		case _:assert_never(call)
@dataclass(frozen=True,kw_only=True)
class Event:
	raise_address:str;number:int;call:InitCall|Call;assigned_seq:int|None=None
	@property
	def instruction(self)->EscrowInstruction:return instruction_of(self.call)
def mint_extensions(codes:Iterable[int])->frozenset[MintExtension]:
	unknown=sorted(set(codes)-EXTENSION_TYPES.keys())
	if unknown:raise LayoutError(f"the share mint carries Token-2022 extension types {unknown}, which the escrow model does not allow")
	return frozenset(EXTENSION_TYPES[code]for code in codes)
def decode_init(c:Cursor)->InitCall:now=c.int64();signer=c.pubkey();config=RaiseConfig(operator=c.pubkey(),issuer=c.pubkey(),registrar=c.pubkey(),program_address=c.pubkey(),stablecoin=c.pubkey(),credential=c.pubkey(),target=c.uint(8),hard_cap=c.uint(8),per_investor_cap=c.uint(8),share_price=c.uint(8),deadline=c.int64(),closing_window=c.int64(),closing_window_withdrawals=c.code(WINDOW_CODES,'closing-window rule'));mint=ShareMint(extensions=mint_extensions([c.uint(2)for _ in range(c.uint(4))]),supply=c.uint(8),mint_authority=c.option_pubkey(),permanent_delegate=c.pubkey());return InitCall(signer=signer,config=config,mint=mint,now=now)
def decode_body(c:Cursor,instruction:EscrowInstruction)->tuple[InitCall|Call,int|None]:
	match instruction:
		case EscrowInstruction.INIT_RAISE:return decode_init(c),None
		case EscrowInstruction.COMMIT:now=c.int64();seq=c.uint(8);return CommitCall(investor=c.pubkey(),amount=c.uint(8),attestation=Attestation(credential=c.pubkey(),subject=c.pubkey(),expires_at=c.int64()),now=now),seq
		case EscrowInstruction.WITHDRAW:now=c.int64();seq=c.uint(8);return WithdrawCall(signer=c.pubkey(),seq=seq,now=now),None
		case EscrowInstruction.FLAG_MATERIAL_CHANGE:now=c.int64();seq=c.uint(8);return FlagCall(signer=c.pubkey(),now=now),seq
		case EscrowInstruction.FINALIZE:return FinalizeCall(now=c.int64()),None
		case EscrowInstruction.CLAIM_SHARES:return ClaimSharesCall(seq=c.uint(8)),None
		case EscrowInstruction.CLAIM_PROCEEDS:return ClaimProceedsCall(),None
		case EscrowInstruction.REFUND:return RefundCall(seq=c.uint(8)),None
		case EscrowInstruction.CANCEL:return CancelCall(signer=c.pubkey()),None
		case _:assert_never(instruction)
def decode_event(payload:bytes)->Event:
	instruction=EVENTS_BY_DISCRIMINATOR.get(payload[:8])
	if instruction is None:raise LayoutError('the program logged an event the reader does not know')
	c=Cursor(payload,f"{EVENT_NAMES[instruction]} event");c.take(8);raise_address=c.pubkey();number=c.uint(8);call,seq=decode_body(c,instruction);c.end();return Event(raise_address=raise_address,number=number,call=call,assigned_seq=seq)
def assigned(event:Event)->int:
	if event.assigned_seq is None:raise LayoutError(f"a {EVENT_NAMES[event.instruction]} event needs its sequence number")
	return event.assigned_seq
def encode_init(w:Writer,call:InitCall)->Writer:
	k=call.config;m=call.mint;codes=sorted(EXTENSION_CODES[e]for e in m.extensions);w.int64(call.now).pubkey(call.signer)
	for address in(k.operator,k.issuer,k.registrar,k.program_address,k.stablecoin,k.credential):w.pubkey(address)
	for amount in(k.target,k.hard_cap,k.per_investor_cap,k.share_price):w.uint(amount,8)
	w.int64(k.deadline).int64(k.closing_window).code(WINDOW_CODES,k.closing_window_withdrawals).uint(len(codes),4)
	for code in codes:w.uint(code,2)
	return w.uint(m.supply,8).option_pubkey(m.mint_authority).pubkey(m.permanent_delegate)
def encode_body(w:Writer,event:Event)->Writer:
	match event.call:
		case InitCall():return encode_init(w,event.call)
		case CommitCall(investor=investor,amount=amount,attestation=a,now=now):return w.int64(now).uint(assigned(event),8).pubkey(investor).uint(amount,8).pubkey(a.credential).pubkey(a.subject).int64(a.expires_at)
		case WithdrawCall(signer=signer,seq=seq,now=now):return w.int64(now).uint(seq,8).pubkey(signer)
		case FlagCall(signer=signer,now=now):return w.int64(now).uint(assigned(event),8).pubkey(signer)
		case FinalizeCall(now=now):return w.int64(now)
		case ClaimSharesCall(seq=seq)|RefundCall(seq=seq):return w.uint(seq,8)
		case ClaimProceedsCall():return w
		case CancelCall(signer=signer):return w.pubkey(signer)
		case _:assert_never(event.call)
def encode_event(event:Event)->bytes:return encode_body(Writer().raw(EVENT_DISCRIMINATORS[event.instruction]).pubkey(event.raise_address).uint(event.number,8),event).done()
