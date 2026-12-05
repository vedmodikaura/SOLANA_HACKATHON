import argparse
import base64
import binascii
import json
import sys
import urllib.request
from collections.abc import Iterable,Mapping,Sequence
from dataclasses import dataclass
from enum import Enum
from typing import Final,Protocol
from solders.pubkey import Pubkey
from pipeline.chain_layout import TOKEN_2022_PROGRAM,TOKEN_PROGRAMS,Event,LayoutError,MintAccount,RaiseAccount,TokenAccount,commitment_address,decode_commitment_account,decode_event,decode_mint,decode_raise_account,decode_token_account
from pipeline.devnet import DevnetSignature,DevnetTransaction
from pipeline.escrow import Call,Commitment,EscrowInstruction,InitCall
from pipeline.phase6_pilot import ChainSnapshot,OnChainRecord,nonzero,ran_as_coded
from pipeline.result import Err,Ok,Result
from pipeline.validation import InvariantViolation
MAX_ACCOUNTS_PER_CALL:Final=100
SIGNATURE_PAGE:Final=1000
FINALIZED:Final='finalized'
class ChainDataError(Exception):0
class RpcError(Exception):0
class Rpc(Protocol):
	def call(self,method:str,params:list[object])->object:...
@dataclass(frozen=True)
class HttpRpc:
	url:str;timeout:float=30
	def call(self,method:str,params:list[object])->object:
		body=json.dumps({'jsonrpc':'2.0','id':1,'method':method,'params':params}).encode()
		request=urllib.request.Request(self.url,data=body,headers={'Content-Type':'application/json'})
		with urllib.request.urlopen(request,timeout=self.timeout)as response:reply=mapping(json.loads(response.read()),f"{method} reply")
		if'error'in reply:raise RpcError(f"{method}: {reply['error']}")
		return reply.get('result')
class Cluster(Enum):
	DEVNET='EtWTRABZaYq6iMfeYKouRu166VU2xqa1wcaWoxPkrZBG';MAINNET='5eykt4UsFv8P8NJdTREpY1vzqKqZKvdpKuc147dw2N9d'
	@property
	def explorer_suffix(self)->str:return'?cluster=devnet'if self is Cluster.DEVNET else''
def explorer_link(signature:str,cluster:Cluster)->str:return f"https://explorer.solana.com/tx/{signature}{cluster.explorer_suffix}"
def mapping(value:object,what:str)->Mapping[str,object]:
	if not isinstance(value,dict):raise ChainDataError(f"{what} is not a JSON object")
	return value
def items(value:object,what:str)->list[object]:
	if not isinstance(value,list):raise ChainDataError(f"{what} is not a JSON list")
	return value
def text(value:object,what:str)->str:
	if not isinstance(value,str):raise ChainDataError(f"{what} is not a string")
	return value
def account_data(account:Mapping[str,object],what:str)->bytes:
	match items(account.get('data'),f"{what} data"):
		case[str(encoded),'base64']:
			try:return base64.b64decode(encoded,validate=True)
			except binascii.Error as problem:raise ChainDataError(f"{what} data is not valid base64")from problem
		case _:raise ChainDataError(f"{what} data is not base64-encoded")
@dataclass(frozen=True,kw_only=True)
class AccountInfo:owner:str;data:bytes
def account_info(value:object,what:str)->AccountInfo|None:
	if value is None:return None
	account=mapping(value,what);return AccountInfo(owner=text(account.get('owner'),f"{what} owner"),data=account_data(account,what))
def chunks[T](values:Sequence[T],size:int)->Iterable[Sequence[T]]:return(values[n:n+size]for n in range(0,len(values),size))
def multiple_accounts(rpc:Rpc,addresses:Sequence[str])->list[AccountInfo|None]:
	found:list[AccountInfo|None]=[]
	for chunk in chunks(addresses,MAX_ACCOUNTS_PER_CALL):
		values=items(mapping(rpc.call('getMultipleAccounts',[list(chunk),{'encoding':'base64','commitment':FINALIZED}]),'getMultipleAccounts reply').get('value'),'account list')
		if len(values)!=len(chunk):raise ChainDataError('getMultipleAccounts returned the wrong number of accounts')
		found+=[account_info(v,a)for(a,v)in zip(chunk,values)]
	return found
def owned(info:AccountInfo|None,owners:frozenset[str],what:str)->bytes:
	if info is None:raise ChainDataError(f"the {what} does not exist")
	if info.owner not in owners:raise ChainDataError(f"the {what} is owned by {info.owner}, not {' or '.join(sorted(owners))}")
	return info.data
@dataclass(frozen=True,kw_only=True)
class RaiseState:account:RaiseAccount;vault:TokenAccount;snapshot:ChainSnapshot
def commitments_of(program:str,raise_address:str,infos:Sequence[AccountInfo|None])->dict[int,Commitment]:
	found:dict[int,Commitment]={}
	for seq,info in enumerate(infos,start=1):
		if info is None:continue
		c=decode_commitment_account(owned(info,frozenset({program}),f"commitment account {seq}"))
		if(c.raise_address,c.seq)!=(raise_address,seq):raise ChainDataError(f"commitment account {seq} belongs to raise {c.raise_address}, seq {c.seq}")
		found[seq]=Commitment(investor=c.investor,amount=c.amount,settlement=c.settlement)
	return found
def share_balances(rpc:Rpc,share_mint:str)->dict[str,int]:
	accounts=items(rpc.call('getProgramAccounts',[TOKEN_2022_PROGRAM,{'encoding':'base64','commitment':FINALIZED,'filters':[{'memcmp':{'offset':0,'bytes':share_mint}}]}]),'getProgramAccounts reply')
	balances:dict[str,int]={}
	for entry in accounts:
		account=decode_token_account(account_data(mapping(mapping(entry,'program account').get('account'),'program account'),'share token account'))
		if account.mint!=share_mint:raise ChainDataError('getProgramAccounts returned a token account for another mint')
		balances[account.owner]=balances.get(account.owner,0)+account.amount
	return nonzero(balances)
def read_state(rpc:Rpc,program:str,raise_address:str)->RaiseState:
	(raise_info,)=multiple_accounts(rpc,[raise_address]);account=decode_raise_account(owned(raise_info,frozenset({program}),'raise account'))
	infos=multiple_accounts(rpc,[account.vault,account.share_mint]+[commitment_address(program,raise_address,n)for n in range(1,account.seq+1)])
	vault=decode_token_account(owned(infos[0],TOKEN_PROGRAMS,'vault'));mint:MintAccount=decode_mint(owned(infos[1],frozenset({TOKEN_2022_PROGRAM}),'share mint'))
	snapshot=ChainSnapshot(status=account.status,vault=vault.amount,mint_supply=mint.supply,mint_authority=mint.mint_authority,commitments=commitments_of(program,raise_address,infos[2:]),shares=share_balances(rpc,account.share_mint))
	return RaiseState(account=account,vault=vault,snapshot=snapshot)
def signatures_for(rpc:Rpc,address:str,page_size:int)->list[str]:
	found:list[str]=[];before:str|None=None
	while True:
		options:dict[str,object]={'limit':page_size,'commitment':FINALIZED}|({}if before is None else{'before':before})
		page=[mapping(e,'signature entry')for e in items(rpc.call('getSignaturesForAddress',[address,options]),'signature page')]
		found+=[text(e.get('signature'),'signature')for e in page if e.get('err')is None]
		if len(page)<page_size:return found
		before=text(page[-1].get('signature'),'signature')
def logged_payloads(logs:Sequence[str],program:str)->list[bytes]:
	stack:list[str]=[];payloads:list[bytes]=[]
	for line in logs:
		if line.startswith('Log truncated'):raise ChainDataError('a transaction log was truncated, so its events cannot be trusted')
		match line.split():
			case['Program','data:',*fields]if stack and stack[-1]==program:
				if len(fields)!=1:raise ChainDataError('the program logged an event with more than one data field')
				try:payloads.append(base64.b64decode(fields[0],validate=True))
				except binascii.Error as problem:raise ChainDataError('the program logged an event that is not valid base64')from problem
			case['Program',invoked,'invoke',_]:stack.append(invoked)
			case['Program',ended,'success']|['Program',ended,'failed:',*_]if stack and stack[-1]==ended:stack.pop()
			case _:pass
	return payloads
def transaction_events(rpc:Rpc,signature:str,program:str)->list[Event]:
	reply=rpc.call('getTransaction',[signature,{'encoding':'json','commitment':FINALIZED,'maxSupportedTransactionVersion':0}])
	if reply is None:raise ChainDataError(f"transaction {signature} is not available at finalized commitment")
	meta=mapping(mapping(reply,'transaction').get('meta'),'transaction meta')
	if meta.get('err')is not None:return[]
	logs=[text(line,'log line')for line in items(meta.get('logMessages'),'log messages')];return[decode_event(p)for p in logged_payloads(logs,program)]
@dataclass(frozen=True,kw_only=True)
class LoggedEvent:signature:str;event:Event
def history_problems(numbers:Sequence[int],event_count:int)->tuple[str,...]:
	expected=set(range(1,event_count+1));missing=sorted(expected-set(numbers));extra=sorted(set(numbers)-expected);repeated=sorted({n for n in numbers if numbers.count(n)>1})
	return tuple(f"{label}: {', '.join(map(str,ns))}"for(label,ns)in(('missing events',missing),('events beyond the raise\'s count',extra),('repeated events',repeated))if ns)
def history(events:Iterable[LoggedEvent],account:RaiseAccount)->tuple[InitCall,tuple[Call,...],tuple[LoggedEvent,...]]:
	ordered=tuple(sorted(events,key=lambda e:e.event.number));problems=history_problems([e.event.number for e in ordered],account.event_count)
	if problems:raise ChainDataError('the history is incomplete or inconsistent ('+'; '.join(problems)+'); read it from an archival RPC node')
	seqs=[e.event.assigned_seq for e in ordered if e.event.assigned_seq is not None]
	if seqs!=list(range(1,account.seq+1)):raise ChainDataError(f"commit and flag events carry sequence numbers {seqs}, not 1 to {account.seq} in order")
	match[e.event.call for e in ordered]:
		case[InitCall()as init,*rest]if not any(isinstance(c,InitCall)for c in rest):return init,tuple(c for c in rest if not isinstance(c,InitCall)),ordered
		case _:raise ChainDataError('the history must start with the only init_raise event')
@dataclass(frozen=True,kw_only=True)
class RaiseReading:cluster:Cluster;record:OnChainRecord;transactions:tuple[DevnetTransaction[EscrowInstruction],...]
def reading(rpc:Rpc,cluster:Cluster,program:str,raise_address:str,page_size:int)->RaiseReading:
	genesis=text(rpc.call('getGenesisHash',[]),'genesis hash')
	if genesis!=cluster.value:raise ChainDataError(f"the RPC endpoint is not {cluster.name.lower()} (genesis hash {genesis})")
	before=read_state(rpc,program,raise_address)
	logged=[LoggedEvent(signature=s,event=e)for s in signatures_for(rpc,raise_address,page_size)for e in transaction_events(rpc,s,program)if e.raise_address==raise_address]
	after=read_state(rpc,program,raise_address)
	if before!=after:raise ChainDataError('the raise changed while it was being read; read it again once it has settled')
	init,calls,ordered=history(logged,after.account)
	if after.vault.mint!=init.config.stablecoin:raise ChainDataError(f"the vault holds {after.vault.mint}, not the raise's stablecoin {init.config.stablecoin}")
	if after.vault.owner!=init.config.program_address:raise ChainDataError("the vault is not controlled by the raise's program address")
	transactions=tuple(DevnetTransaction(e.event.instruction,DevnetSignature(e.signature))for e in ordered)
	return RaiseReading(cluster=cluster,record=OnChainRecord(init=init,calls=calls,snapshot=after.snapshot),transactions=transactions)
def read_raise(rpc:Rpc,*,cluster:Cluster,program:str,raise_address:str,page_size:int=SIGNATURE_PAGE)->Result[RaiseReading]:
	try:Pubkey.from_string(program);Pubkey.from_string(raise_address)
	except ValueError:return Err(('the program and the raise must be base58 Solana addresses',))
	try:return Ok(reading(rpc,cluster,program,raise_address,page_size))
	except(ChainDataError,LayoutError,InvariantViolation)as problem:return Err((str(problem),))
def demo_evidence(readings:Iterable[RaiseReading])->Result[tuple[tuple[DevnetTransaction[EscrowInstruction],...],frozenset[DevnetSignature]]]:
	readings=tuple(readings)
	if any(r.cluster is not Cluster.DEVNET for r in readings):return Err(("Phase 0's demo evidence must come from devnet",))
	transactions=tuple(tx for r in readings for tx in r.transactions);return Ok((transactions,frozenset(tx.signature for tx in transactions)))
def main(argv:Sequence[str]|None=None)->int:
	parser=argparse.ArgumentParser(description='Read a raise from the chain, list its transactions with explorer links, and check it against the escrow model.');parser.add_argument('rpc_url');parser.add_argument('program');parser.add_argument('raise_address');parser.add_argument('--mainnet',action='store_true')
	args=parser.parse_args(argv);cluster=Cluster.MAINNET if args.mainnet else Cluster.DEVNET
	result=read_raise(HttpRpc(args.rpc_url),cluster=cluster,program=args.program,raise_address=args.raise_address)
	if isinstance(result,Err):print('\n'.join(result.reasons),file=sys.stderr);return 1
	for tx in result.value.transactions:print(f"{tx.instruction.value:<22}{explorer_link(tx.signature.text,cluster)}")
	coded=ran_as_coded(result.value.record);print(f"{coded.criterion}: {'yes'if coded.met else'no'} ({coded.detail})");return 0
if __name__=='__main__':raise SystemExit(main())
