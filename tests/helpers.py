from collections.abc import Sequence
from datetime import UTC,date,datetime,timedelta
from solders.keypair import Keypair
from pipeline.devnet import DevnetSignature,DevnetTransaction
from pipeline.jev import GOLD_SET_SIZE,JEV_VERSION,Decided,GoldItem,JevOutput,TaskValidation,validate_task
from pipeline.label import FrozenTemplate,LabelItem,LabelTemplate,Tier
from pipeline.phase2_legal import CounselMemo,Phase2Evidence,Phase2Legal,SettlementDecision,SettlementRail,VendorView
from pipeline.phase4_partner import DueDiligence,DueDiligenceOutcome,Phase4Evidence,Phase4Partner,PilotIssuer,PilotPartner,SignedLoi
from pipeline.phase5_harden import SEVERITY_TASK,Dismissed,Finding,Fixed,FuzzCampaign,KeyCeremony,Phase5Evidence,Phase5Harden,Revision,Runbook,RunbookApproval,Severity
from pipeline.phase3_prototype import ComprehensionAnswer,Phase3Evidence,Phase3Prototype,Walkthrough,comprehension_task_name
from pipeline.escrow import REQUIRED_EXTENSIONS,Attestation,ClosingWindowWithdrawals,EscrowInstruction,Raise,RaiseConfig,ShareMint,commit,init_raise
from pipeline.phase import GateCleared,GateReport,HumanSignOff
from pipeline.phase0_frame import MIN_HYPOTHESES,AgreedLedger,BookedConversation,HypothesesLedger,Hypothesis,KillIf,KillMetric,Phase0Evidence,Phase0Frame
from pipeline.phase1_discover import LADDER_TASK,MIN_CODED_INTERVIEWS,Codebook,Contact,FcaAuthorisation,Interview,LadderScore,PainRanking,Phase1Discover,Phase1Evidence,Rung
from pipeline.result import Ok,Result
from pipeline.stakeholders import StakeholderGroup
SIGNED_AT=datetime(2026,12,5,13,0,tzinfo=UTC)
def unwrap[T](result:Result[T])->T:assert isinstance(result,Ok),result;return result.value
def sign_off(signer:str)->HumanSignOff:return unwrap(HumanSignOff.create(signer,SIGNED_AT))
def unmet_names(report:GateReport)->list[str]:return[c.criterion for c in report.unmet]
def signature(seed:int)->DevnetSignature:text=str(Keypair.from_seed(bytes([seed]*32)).sign_message(b'devnet demo'));return unwrap(DevnetSignature.create(text))
def kill_metric()->KillMetric:return unwrap(KillMetric.create(measure='operators at rung 3+',kill_if=KillIf.BELOW,threshold=2,deadline_week=8))
def ledger_of(statements:Sequence[str])->Result[HypothesesLedger]:return HypothesesLedger.create([unwrap(Hypothesis.create(s,kill_metric()))for s in statements])
def numbered_statements(count:int)->list[str]:return[f"Hypothesis {n}"for n in range(count)]
def bookings(contacts:Sequence[str])->tuple[BookedConversation,...]:return tuple(unwrap(BookedConversation.create(c,StakeholderGroup.OPERATOR,date(2026,12,10)))for c in contacts)
def demo_transactions()->tuple[DevnetTransaction[EscrowInstruction],...]:return tuple(DevnetTransaction(instruction,signature(seed))for(seed,instruction)in enumerate(EscrowInstruction,start=1))
def phase0_passing_evidence()->Phase0Evidence:transactions=demo_transactions();return Phase0Evidence(agreed_ledger=AgreedLedger(unwrap(ledger_of(numbered_statements(MIN_HYPOTHESES))),sign_off('Founder')),booked_conversations=bookings(['A','B','C','D','E']),demo_transactions=transactions,confirmed_on_devnet=frozenset(tx.signature for tx in transactions))
def cleared_phase0()->GateCleared[Phase0Frame]:phase=Phase0Frame();return unwrap(phase.clear(phase0_passing_evidence(),sign_off('Founder')))
def ladder_output(contact:str,rung:Rung,probability:float)->JevOutput[Rung]:rest=(1-probability)/(len(Rung)-1);probabilities={r:probability if r is rung else rest for r in Rung};return unwrap(JevOutput.create(item=contact,task=LADDER_TASK,probabilities=probabilities,model=JEV_VERSION))
def ladder_gold_set()->list[GoldItem[Rung]]:rungs=[Rung(n%len(Rung)+1)for n in range(GOLD_SET_SIZE)];return[GoldItem(coder_a=r,coder_b=r,gold=r,jev=ladder_output(f"contact {n}",r,.97))for(n,r)in enumerate(rungs)]
def validated_ladder_task()->TaskValidation[Rung]:return unwrap(validate_task(LADDER_TASK,ladder_gold_set(),sign_off('Analyst')))
def rung_by_jev(contact:str,rung:Rung)->Decided[Rung]:return Decided(item=contact,task='evidence-ladder',label=rung,by=validated_ladder_task())
def rung_by_human(contact:str,rung:Rung)->Decided[Rung]:return Decided(item=contact,task='evidence-ladder',label=rung,by=sign_off('Analyst'))
CODEBOOK=unwrap(Codebook.create(['pain','trust']))
def firm(name:str,frn:str,group:StakeholderGroup=StakeholderGroup.OPERATOR)->Contact:authorisation=unwrap(FcaAuthorisation.create(frn=frn,checked_by=sign_off('Researcher')));return unwrap(Contact.create(name=name,group=group,authorisation=authorisation))
def person(name:str,group:StakeholderGroup)->Contact:return unwrap(Contact.create(name=name,group=group,authorisation=None))
def interview(n:int)->Interview:return unwrap(Interview.create(contact=f"Founder {n}",segments=[f"i{n}-s1",f"i{n}-s2"]))
def human_codes(interviews:tuple[Interview,...])->tuple[Decided[bool],...]:return tuple(Decided(item=s,task=q,label=True,by=sign_off('Analyst'))for i in interviews for s in i.segments for q in CODEBOOK.questions)
def ladder(*decisions:Decided[Rung])->tuple[LadderScore,...]:return tuple(unwrap(LadderScore.create(d))for d in decisions)
def rankings(*pairs:tuple[str,int])->tuple[PainRanking,...]:return tuple(unwrap(PainRanking.create(contact,rank))for(contact,rank)in pairs)
def phase1_passing_evidence()->Phase1Evidence:interviews=tuple(interview(n)for n in range(MIN_CODED_INTERVIEWS));return Phase1Evidence(contacts=(firm('Op A','100001'),firm('Op B','100002'),firm('Op C','1000003'),person('Founder 0',StakeholderGroup.FOUNDER)),interviews=interviews,codebook=CODEBOOK,segment_codes=human_codes(interviews),pain_rankings=rankings(('Op A',1),('Op B',2),('op c',3)),ladder=ladder(rung_by_human('Op A',Rung.SHARED_INTERNAL_DATA),rung_by_human('Op B',Rung.SIGNED_LOI),rung_by_jev('Op C',Rung.COMPLIANCE_FOLLOW_UP)),fatal_legal_blockers=())
def cleared_phase1()->GateCleared[Phase1Discover]:phase=Phase1Discover(after=cleared_phase0());return unwrap(phase.clear(phase1_passing_evidence(),sign_off('Founder')))
def memo(view:VendorView)->CounselMemo:return unwrap(CounselMemo.create(counsel='Counsel LLP',issued_on=date(2027,2,1),sha256='a'*64,vendor_view=view))
def phase2_passing_evidence()->Phase2Evidence:return Phase2Evidence(counsel_memo=memo(VendorView.NO_AUTHORISATION_NEEDED),settlement=SettlementDecision(SettlementRail.FIAT_CLIENT_MONEY,sign_off('Founder')))
LABEL_TEMPLATE=LabelTemplate(version='0.3',items=(LabelItem(key='refund',wording='If the target is missed you get every penny back.',tier=Tier.CORE),LabelItem(key='about',wording='About the company.',tier=Tier.SUPPORTING)))
FROZEN_LABEL=FrozenTemplate(LABEL_TEMPLATE,sign_off('Founder'))
def scored(item_key:str,correct:bool)->Decided[bool]:return Decided(item='answer',task=comprehension_task_name(item_key),label=correct,by=sign_off('Researcher'))
def comprehension_answer(participant:str,correct:bool|None,*,item_key:str='refund',interview_round:int=3,template_hash:str=FROZEN_LABEL.hash)->ComprehensionAnswer:score=None if correct is None else scored(item_key,correct);return unwrap(ComprehensionAnswer.create(interview_round=interview_round,participant=participant,item_key=item_key,template_hash=template_hash,score=score))
def comprehension_answers(correct:int,wrong:int)->tuple[ComprehensionAnswer,...]:marks=[True]*correct+[False]*wrong;return tuple(comprehension_answer(f"P{n}",mark)for(n,mark)in enumerate(marks))
def escrow_demo()->tuple[DevnetTransaction[EscrowInstruction],...]:return tuple(DevnetTransaction(i,signature(seed))for(seed,i)in enumerate(EscrowInstruction,start=40))
def walkthrough()->Walkthrough:firm=unwrap(FcaAuthorisation.create(frn='123456',checked_by=sign_off('Researcher')));return unwrap(Walkthrough.create(officer='Compliance Officer',firm=firm,held_on=date(2027,2,10),recorded_by=sign_off('Founder')))
def phase3_passing_evidence()->Phase3Evidence:transactions=escrow_demo();return Phase3Evidence(walkthrough=walkthrough(),demo_transactions=transactions,confirmed_on_devnet=frozenset(tx.signature for tx in transactions),frozen_label=FROZEN_LABEL,comprehension=comprehension_answers(correct=7,wrong=3))
def cleared_phase2()->GateCleared[Phase2Legal]:phase=Phase2Legal(after=cleared_phase0());return unwrap(phase.clear(phase2_passing_evidence(),sign_off('Founder')))
def cleared_phase3()->GateCleared[Phase3Prototype]:phase=Phase3Prototype(after=cleared_phase0());return unwrap(phase.clear(phase3_passing_evidence(),sign_off('Founder')))
OPERATOR='operator'
ISSUER='issuer-multisig'
REGISTRAR='registrar-multisig'
PROGRAM='raise-program-address'
CREDENTIAL='partner-eligibility-v1'
PRICE=10
DEADLINE=1000
WINDOW=100
FINALIZE_AT=DEADLINE+WINDOW
INVESTORS='A','B','C','Mallory'
WALLETS={'A':1000,'B':1000,'C':1000,'Mallory':1000,ISSUER:0}
CONFIG=RaiseConfig(operator=OPERATOR,issuer=ISSUER,registrar=REGISTRAR,program_address=PROGRAM,stablecoin='usdc-mint',credential=CREDENTIAL,target=500,hard_cap=1000,per_investor_cap=300,share_price=PRICE,deadline=DEADLINE,closing_window=WINDOW,closing_window_withdrawals=ClosingWindowWithdrawals.COVERED_ONLY)
MINT=ShareMint(extensions=REQUIRED_EXTENSIONS,supply=0,mint_authority=PROGRAM,permanent_delegate=REGISTRAR)
def attest(investor:str)->Attestation:expires_at=0 if investor=='Mallory'else DEADLINE+1;return Attestation(credential=CREDENTIAL,subject=investor,expires_at=expires_at)
def opened(config:RaiseConfig=CONFIG)->Raise:return unwrap(init_raise(signer=OPERATOR,config=config,mint=MINT,wallets=WALLETS,now=0))
def committed(state:Raise,investor:str,amount:int,now:int=1)->Raise:return unwrap(commit(state,investor=investor,amount=amount,attestation=attest(investor),now=now))
LOI_HASH='b'*64
def authorised_firm(frn:str)->FcaAuthorisation:return unwrap(FcaAuthorisation.create(frn=frn,checked_by=sign_off('Researcher')))
def loi(frn:str)->SignedLoi:return unwrap(SignedLoi.create(firm=authorised_firm(frn),signatory='CEO',signed_on=date(2027,3,1),sha256=LOI_HASH))
def diligence(frn:str,outcome:DueDiligenceOutcome=DueDiligenceOutcome.PASSED)->DueDiligence:return unwrap(DueDiligence.create(firm=authorised_firm(frn),outcome=outcome,completed_on=date(2027,3,20),signed_by='Compliance Officer',report_sha256=LOI_HASH))
def issuer(due_diligence:DueDiligence|None)->PilotIssuer:return unwrap(PilotIssuer.create(name='Fictional Ltd',company_number='12345678',due_diligence=due_diligence))
def phase4_passing_evidence()->Phase4Evidence:return Phase4Evidence(lois=(loi('100001'),loi('100002')),partner=unwrap(PilotPartner.create(firm=authorised_firm('100001'),compliance_owner='Compliance Officer')),issuer=issuer(diligence('100001')))
RELEASE=unwrap(Revision.create('a'*40))
EARLIER=unwrap(Revision.create('b'*40))
FUZZ_START=datetime(2027,6,1,tzinfo=UTC)
AUDIT_HASH='c'*64
def severity(level:Severity)->Decided[Severity]:return Decided(item='finding',task=SEVERITY_TASK.name,label=level,by=sign_off('Auditor'))
def finding(level:Severity,resolution:Fixed|Dismissed|None=None)->Finding:return unwrap(Finding.create(reference=f"F-{level.value}",title='Issue',severity=severity(level),resolution=resolution))
def campaign(hours:float,revision:Revision=RELEASE,failures:int=0)->FuzzCampaign:return unwrap(FuzzCampaign.create(revision=revision,started_at=FUZZ_START,ended_at=FUZZ_START+timedelta(hours=hours),invariant_failures=failures))
def ceremony()->KeyCeremony:return unwrap(KeyCeremony.create(held_on=date(2027,7,1),record_sha256=AUDIT_HASH,signers=('Ana','Ben','Cal'),threshold=2,witnessed_by=sign_off('Partner')))
def approval()->RunbookApproval:partner=unwrap(FcaAuthorisation.create(frn='100001',checked_by=sign_off('Researcher')));runbooks=Runbook(name='Incident response',sha256=AUDIT_HASH),Runbook(name='Crank operation',sha256='d'*64);return unwrap(RunbookApproval.create(partner=partner,runbooks=runbooks,approved_by='Compliance Officer',approved_on=date(2027,7,2)))
def phase5_passing_evidence()->Phase5Evidence:return Phase5Evidence(release=RELEASE,findings=(finding(Severity.CRITICAL,Fixed(RELEASE,sign_off('Lead'))),finding(Severity.HIGH,Dismissed('not reachable: guarded by signer check',sign_off('Lead'))),finding(Severity.MEDIUM)),fuzz_campaigns=(campaign(24),),key_ceremony=ceremony(),runbook_approval=approval())
def cleared_phase4()->GateCleared[Phase4Partner]:return unwrap(Phase4Partner(after=cleared_phase1()).clear(phase4_passing_evidence(),sign_off('Founder')))
def cleared_phase5()->GateCleared[Phase5Harden]:phase=Phase5Harden(legal=cleared_phase2(),prototype=cleared_phase3());return unwrap(phase.clear(phase5_passing_evidence(),sign_off('Founder')))