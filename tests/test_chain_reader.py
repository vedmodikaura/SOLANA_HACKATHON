import base64
import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass,field,replace
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from threading import Thread
import pytest
from solders.keypair import Keypair
from solders.pubkey import Pubkey
from pipeline.chain_layout import TOKEN_2022_PROGRAM,TOKEN_PROGRAM,CommitmentAccount,Event,MintAccount,RaiseAccount,TokenAccount,commitment_address,decode_commitment_account,decode_event,decode_raise_account,encode_commitment_account,encode_event,encode_mint,encode_raise_account,encode_token_account
from pipeline.chain_reader import Cluster,HttpRpc,RaiseReading,RpcError,demo_evidence,explorer_link,read_raise
from pipeline.devnet import demo_criterion
from pipeline.escrow import REQUIRED_EXTENSIONS,Attestation,Call,CancelCall,ClaimProceedsCall,ClaimSharesCall,CommitCall,EscrowInstruction,FinalizeCall,FlagCall,InitCall,Raise,RefundCall,Settlement,ShareMint,Status,WithdrawCall,apply_call,funding,init_raise,replay
from pipeline.phase6_pilot import OnChainRecord,ran_as_coded,snapshot_of
from pipeline.result import Err,Result
from tests.helpers import CONFIG,DEADLINE,FINALIZE_AT,unwrap
def address(seed:int)->str:return str(Keypair.from_seed(bytes([seed]*32)).pubkey())
PROGRAM_ID,OPERATOR,ISSUER,REGISTRAR,AUTHORITY,STABLECOIN,CREDENTIAL,A,B,C,OUTSIDER=(address(n)for n in range(201,212))
CHAIN_CONFIG=replace(CONFIG,operator=OPERATOR,issuer=ISSUER,registrar=REGISTRAR,program_address=AUTHORITY,stablecoin=STABLECOIN,credential=CREDENTIAL)
INIT=InitCall(signer=OPERATOR,config=CHAIN_CONFIG,mint=ShareMint(extensions=REQUIRED_EXTENSIONS,supply=0,mint_authority=AUTHORITY,permanent_delegate=REGISTRAR),now=0)
def attest(investor:str)->Attestation:return Attestation(credential=CREDENTIAL,subject=investor,expires_at=DEADLINE+1)
SUCCESS:tuple[Call,...]=(CommitCall(investor=A,amount=300,attestation=attest(A),now=1),CommitCall(investor=B,amount=200,attestation=attest(B),now=2),CommitCall(investor=C,amount=100,attestation=attest(C),now=3),WithdrawCall(signer=C,seq=3,now=4),FlagCall(signer=OPERATOR,now=5),FinalizeCall(now=FINALIZE_AT),ClaimSharesCall(seq=1),ClaimSharesCall(seq=2),ClaimProceedsCall())
FAILURE:tuple[Call,...]=(CommitCall(investor=A,amount=100,attestation=attest(A),now=1),FinalizeCall(now=FINALIZE_AT),RefundCall(seq=1))
CANCELLED:tuple[Call,...]=(CommitCall(investor=A,amount=100,attestation=attest(A),now=1),CancelCall(signer=OPERATOR),RefundCall(seq=1))
@dataclass(frozen=True,kw_only=True)
class RaiseFixture:
	raise_address:str;share_mint:str;vault:str
	@classmethod
	def numbered(cls,n:int)->'RaiseFixture':return cls(raise_address=address(10*n+1),share_mint=address(10*n+2),vault=address(10*n+3))
FIRST=RaiseFixture.numbered(1)
def program_logs(payloads:Sequence[bytes],program:str=PROGRAM_ID)->list[str]:return['Program ComputeBudget111111111111111111111111111111 invoke [1]','Program ComputeBudget111111111111111111111111111111 success',f"Program {program} invoke [1]",'Program log: Instruction: Escrow',f"Program {TOKEN_PROGRAM} invoke [2]",f"Program {TOKEN_PROGRAM} success"]+[f"Program data: {base64.b64encode(p).decode()}"for p in payloads]+[f"Program {program} consumed 5000 of 200000 compute units",f"Program {program} success"]
def account_json(owner:str,data:bytes)->dict[str,object]:return{'data':[base64.b64encode(data).decode(),'base64'],'owner':owner,'lamports':1,'executable':False}
def options_of(params:list[object])->dict[str,object]:options=params[1];assert isinstance(options,dict);return options
@dataclass
class FakeChain:
	genesis:str=Cluster.DEVNET.value;accounts:dict[str,tuple[str,bytes]]=field(default_factory=dict);history:dict[str,list[str]]=field(default_factory=dict);transactions:dict[str,tuple[object,list[str]]]=field(default_factory=dict);token_accounts:dict[str,bytes]=field(default_factory=dict);calls:list[str]=field(default_factory=list);listing_hides_errors:bool=False
	def call(self,method:str,params:list[object])->object:
		self.calls.append(method)
		match method:
			case'getGenesisHash':return self.genesis
			case'getSignaturesForAddress':return self.signature_page(str(params[0]),options_of(params))
			case'getTransaction':return self.transaction(str(params[0]))
			case'getMultipleAccounts':keys=params[0];assert isinstance(keys,list);return{'context':{'slot':1},'value':[None if k not in self.accounts else account_json(*self.accounts[k])for k in keys]}
			case'getProgramAccounts':return self.token_accounts_of(options_of(params))
			case _:raise AssertionError(method)
	def signature_page(self,address:str,options:dict[str,object])->list[object]:
		newest_first=list(reversed(self.history.get(address,[])));before=options.get('before');limit=options['limit'];assert isinstance(limit,int)
		start=0 if before is None else newest_first.index(str(before))+1;return[{'signature':s,'slot':1,'err':None if self.listing_hides_errors else self.transactions[s][0]}for s in newest_first[start:start+limit]]
	def transaction(self,signature:str)->object:
		if signature not in self.transactions:return None
		err,logs=self.transactions[signature];return{'slot':1,'meta':{'err':err,'logMessages':logs}}
	def token_accounts_of(self,options:dict[str,object])->list[object]:
		filters=options['filters'];assert isinstance(filters,list);mint=bytes(Pubkey.from_string(filters[0]['memcmp']['bytes']))
		return[{'pubkey':k,'account':account_json(TOKEN_2022_PROGRAM,d)}for(k,d)in self.token_accounts.items()if d[:32]==mint]
	def add_transaction(self,address:str,payloads:Sequence[bytes],*,err:object=None,logs:list[str]|None=None)->str:
		signature=str(Keypair.from_seed(bytes([7]*32)).sign_message(f"{address}:{len(self.transactions)}".encode()))
		self.transactions[signature]=(err,program_logs(payloads)if logs is None else logs);self.history.setdefault(address,[]).append(signature);return signature
	def add_raise(self,fixture:RaiseFixture,init:InitCall,calls:Sequence[Call])->Raise:
		state=unwrap(init_raise(signer=init.signer,config=init.config,mint=init.mint,wallets=funding(calls),now=init.now));events=[Event(raise_address=fixture.raise_address,number=1,call=init)]
		for number,call in enumerate(calls,start=2):
			state=unwrap(apply_call(state,call));events.append(Event(raise_address=fixture.raise_address,number=number,call=call,assigned_seq=state.seq if isinstance(call,(CommitCall,FlagCall))else None))
		for event in events:self.add_transaction(fixture.raise_address,[encode_event(event)])
		self.write_state(fixture,state,len(events));return state
	def write_state(self,fixture:RaiseFixture,state:Raise,event_count:int)->None:
		self.accounts[fixture.raise_address]=(PROGRAM_ID,encode_raise_account(RaiseAccount(share_mint=fixture.share_mint,vault=fixture.vault,status=state.status,seq=state.seq,last_flag_seq=state.last_flag_seq,finalize_after=state.finalize_after,event_count=event_count)))
		self.accounts[fixture.share_mint]=(TOKEN_2022_PROGRAM,encode_mint(MintAccount(mint_authority=state.mint.mint_authority,supply=state.mint.supply)))
		self.accounts[fixture.vault]=(TOKEN_PROGRAM,encode_token_account(TokenAccount(mint=state.config.stablecoin,owner=state.config.program_address,amount=state.vault)))
		for seq,c in state.commitments.items():self.accounts[commitment_address(PROGRAM_ID,fixture.raise_address,seq)]=(PROGRAM_ID,encode_commitment_account(CommitmentAccount(raise_address=fixture.raise_address,seq=seq,investor=c.investor,amount=c.amount,settlement=c.settlement)))
		for owner,amount in state.shares.items():self.token_accounts[str(Pubkey(hashlib.sha256(f"{owner}{fixture.share_mint}".encode()).digest()))]=encode_token_account(TokenAccount(mint=fixture.share_mint,owner=owner,amount=amount))
def chain_with(calls:Sequence[Call])->FakeChain:fake=FakeChain();fake.add_raise(FIRST,INIT,calls);return fake
def read(fake:FakeChain,fixture:RaiseFixture=FIRST,*,page_size:int=1000,cluster:Cluster=Cluster.DEVNET)->Result[RaiseReading]:return read_raise(fake,cluster=cluster,program=PROGRAM_ID,raise_address=fixture.raise_address,page_size=page_size)
def expected_record(calls:tuple[Call,...])->OnChainRecord:return OnChainRecord(init=INIT,calls=calls,snapshot=snapshot_of(unwrap(replay(INIT,calls))))
def reasons(result:Result[RaiseReading])->str:assert isinstance(result,Err),result;return'; '.join(result.reasons)
@pytest.mark.parametrize('calls',[SUCCESS,FAILURE,CANCELLED])
def test_reader_recovers_the_exact_record_the_model_predicts(calls:tuple[Call,...])->None:record=unwrap(read(chain_with(calls))).record;assert record==expected_record(calls);assert ran_as_coded(record).met
def test_transactions_list_every_instruction_in_order()->None:reading=unwrap(read(chain_with(SUCCESS)));assert[tx.instruction for tx in reading.transactions]==[EscrowInstruction.INIT_RAISE]+[EscrowInstruction.COMMIT]*3+[EscrowInstruction.WITHDRAW,EscrowInstruction.FLAG_MATERIAL_CHANGE,EscrowInstruction.FINALIZE,EscrowInstruction.CLAIM_SHARES,EscrowInstruction.CLAIM_SHARES,EscrowInstruction.CLAIM_PROCEEDS]
def test_pages_through_the_signature_history()->None:fake=chain_with(SUCCESS);assert unwrap(read(fake,page_size=2)).record==expected_record(SUCCESS);assert fake.calls.count('getSignaturesForAddress')==6
@pytest.mark.parametrize('listing_hides_errors',[False,True])
def test_failed_transactions_are_ignored(listing_hides_errors:bool)->None:fake=chain_with(FAILURE);fake.listing_hides_errors=listing_hides_errors;fake.add_transaction(FIRST.raise_address,[encode_event(Event(raise_address=FIRST.raise_address,number=2,call=CancelCall(signer=OPERATOR)))],err={'InstructionError':[0,{'Custom':1}]});assert unwrap(read(fake)).record==expected_record(FAILURE)
def test_events_logged_by_another_program_are_ignored()->None:fake=chain_with(FAILURE);spoof=encode_event(Event(raise_address=FIRST.raise_address,number=5,call=CancelCall(signer=OUTSIDER)));fake.add_transaction(FIRST.raise_address,[],logs=program_logs([spoof],program=OUTSIDER));assert unwrap(read(fake)).record==expected_record(FAILURE)
def test_events_for_another_raise_are_ignored()->None:fake=chain_with(FAILURE);other=Event(raise_address=address(99),number=1,call=CancelCall(signer=OPERATOR));fake.add_transaction(FIRST.raise_address,[encode_event(other)]);assert unwrap(read(fake)).record==expected_record(FAILURE)
def test_missing_transaction_is_reported()->None:fake=chain_with(SUCCESS);fake.history[FIRST.raise_address].pop(3);assert'missing events: 4'in reasons(read(fake))
def test_truncated_logs_are_reported()->None:fake=chain_with(FAILURE);signature=fake.history[FIRST.raise_address][1];err,logs=fake.transactions[signature];fake.transactions[signature]=(err,logs[:4]+['Log truncated']);assert'truncated'in reasons(read(fake))
def test_wrong_cluster_is_reported()->None:assert'not mainnet'in reasons(read(chain_with(FAILURE),cluster=Cluster.MAINNET))
def test_raise_that_changes_while_being_read_is_reported()->None:
	class Changing(FakeChain):
		def call(self,method:str,params:list[object])->object:
			if method=='getTransaction':self.accounts[FIRST.vault]=(TOKEN_PROGRAM,encode_token_account(TokenAccount(mint=STABLECOIN,owner=AUTHORITY,amount=1)))
			return super().call(method,params)
	fake=Changing();fake.add_raise(FIRST,INIT,FAILURE);assert'changed while it was being read'in reasons(read(fake))
def test_unknown_share_mint_extension_is_reported()->None:fake=chain_with(FAILURE);first=fake.history[FIRST.raise_address][0];payload=encode_event(Event(raise_address=FIRST.raise_address,number=1,call=INIT));tampered=payload.replace((4).to_bytes(4,'little')+(9).to_bytes(2,'little'),(4).to_bytes(4,'little')+(14).to_bytes(2,'little'));assert tampered!=payload;fake.transactions[first]=(None,program_logs([tampered]));assert'[14]'in reasons(read(fake))
def test_vault_holding_another_mint_is_reported()->None:fake=chain_with(FAILURE);fake.accounts[FIRST.vault]=(TOKEN_PROGRAM,encode_token_account(TokenAccount(mint=OUTSIDER,owner=AUTHORITY,amount=0)));assert"not the raise's stablecoin"in reasons(read(fake))
def test_account_owned_by_another_program_is_reported()->None:fake=chain_with(FAILURE);owner,data=fake.accounts[FIRST.raise_address];fake.accounts[FIRST.raise_address]=(OUTSIDER,data);assert'raise account is owned by'in reasons(read(fake))
def test_tampered_chain_state_fails_the_pilot_gate()->None:fake=chain_with(SUCCESS);fake.token_accounts[next(iter(fake.token_accounts))]=encode_token_account(TokenAccount(mint=FIRST.share_mint,owner=A,amount=31));assert not ran_as_coded(unwrap(read(fake)).record).met
def test_layouts_round_trip()->None:raise_account=RaiseAccount(share_mint=A,vault=B,status=Status.SUCCEEDED,seq=5,last_flag_seq=5,finalize_after=FINALIZE_AT,event_count=10);commitment=CommitmentAccount(raise_address=A,seq=2,investor=B,amount=200,settlement=Settlement.CLAIMED);event=Event(raise_address=A,number=1,call=INIT);assert decode_raise_account(encode_raise_account(raise_account))==raise_account;assert decode_commitment_account(encode_commitment_account(commitment))==commitment;assert decode_event(encode_event(event))==event
def test_two_devnet_raises_cover_every_instruction_for_phase0()->None:
	fake=FakeChain();second=RaiseFixture.numbered(2);fake.add_raise(FIRST,INIT,SUCCESS);fake.add_raise(second,INIT,CANCELLED)
	transactions,confirmed=unwrap(demo_evidence([unwrap(read(fake)),unwrap(read(fake,second))]))
	assert demo_criterion(what='escrow instruction',every=tuple(EscrowInstruction),claimed=transactions,confirmed=confirmed).met
def test_demo_evidence_must_come_from_devnet()->None:fake=chain_with(FAILURE);fake.genesis=Cluster.MAINNET.value;assert isinstance(demo_evidence([unwrap(read(fake,cluster=Cluster.MAINNET))]),Err)
def test_explorer_links_name_the_cluster()->None:assert explorer_link('sig',Cluster.DEVNET)=='https://explorer.solana.com/tx/sig?cluster=devnet';assert explorer_link('sig',Cluster.MAINNET)=='https://explorer.solana.com/tx/sig'
def test_http_rpc_sends_json_rpc_and_surfaces_errors(monkeypatch:pytest.MonkeyPatch)->None:
	received:list[object]=[]
	class Handler(BaseHTTPRequestHandler):
		def do_POST(self)->None:
			body=json.loads(self.rfile.read(int(self.headers.get('Content-Length','0'))));received.append(body)
			reply=json.dumps({'jsonrpc':'2.0','id':1,'result':Cluster.DEVNET.value}if body['method']=='getGenesisHash'else{'jsonrpc':'2.0','id':1,'error':{'code':-32601,'message':'Method not found'}}).encode()
			self.send_response(200);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(reply)));self.end_headers();self.wfile.write(reply)
		def log_message(self,format:str,*args:object)->None:0
	monkeypatch.setenv('NO_PROXY','127.0.0.1');monkeypatch.setenv('no_proxy','127.0.0.1')
	server=ThreadingHTTPServer(('127.0.0.1',0),Handler);Thread(target=server.serve_forever,daemon=True).start()
	try:
		rpc=HttpRpc(f"http://127.0.0.1:{server.server_port}");assert rpc.call('getGenesisHash',[])==Cluster.DEVNET.value
		with pytest.raises(RpcError,match='Method not found'):rpc.call('getNothing',[])
		assert received[0]=={'jsonrpc':'2.0','id':1,'method':'getGenesisHash','params':[]}
	finally:server.shutdown()
