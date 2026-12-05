from collections.abc import Collection,Iterable,Mapping,Sequence
from dataclasses import dataclass
from functools import cached_property
from enum import Enum
from math import isclose,nan
from typing import Final
from sklearn.metrics import cohen_kappa_score
from pipeline.phase import HumanSignOff
from pipeline.result import Result,build
from pipeline.validation import Check,failed_checks,is_blank,require
JEV_VERSION:Final='jev-1.13.0'
GOLD_SET_SIZE:Final=200
KAPPA_BAR:Final=.8
ACCEPT_FROM:Final=.9
RAISED_ACCEPT_FROM:Final=.95
THRESHOLDS_TO_TRY:Final=(ACCEPT_FROM,RAISED_ACCEPT_FROM)
MIN_PRECISION:Final=.9
PROBABILITY_SUM_TOLERANCE:Final=.001
class Kind(Enum):YES_NO='yes/no';CHOICE='choice'
class Automation(Enum):WHEN_VALIDATED='auto-accept questions that pass the gold set';NEVER='people read every item; Jev only sets the reading order'
@dataclass(frozen=True,kw_only=True)
class JevTask[L]:
	name:str;kind:Kind;options:tuple[L,...];automation:Automation
	def __post_init__(self)->None:require(task_problems(self.name,self.kind,self.options))
	@classmethod
	def create(cls,*,name:str,kind:Kind,options:Sequence[L],automation:Automation)->'Result[JevTask[L]]':return build(task_problems(name,kind,options),lambda:cls(name=name,kind=kind,options=tuple(options),automation=automation))
def task_problems(name:str,kind:Kind,options:Sequence[object])->tuple[str,...]:return failed_checks(Check(not is_blank(name),'a Jev task needs a name'),Check(len(options)>=2,'a Jev task needs at least two options'),Check(len(set(options))==len(options),'options must be distinct'),Check(kind is Kind.CHOICE or tuple(options)==(True,False),"a yes/no task's options are exactly (True, False)"))
def yes_no_task(name:str,automation:Automation)->'Result[JevTask[bool]]':return JevTask.create(name=name,kind=Kind.YES_NO,options=(True,False),automation=automation)
@dataclass(frozen=True)
class Question[L]:task:str;option:L|None
def question_for[L](task:JevTask[L],label:L)->Question[L]:return Question(task.name,None if task.kind is Kind.YES_NO else label)
def questions_of[L](task:JevTask[L])->tuple[Question[L],...]:return tuple(dict.fromkeys(question_for(task,option)for option in task.options))
def on_question[L](question:Question[L],label:L)->bool:return bool(label)if question.option is None else label==question.option
@dataclass(frozen=True,kw_only=True)
class JevOutput[L]:
	item:str;task:JevTask[L];probabilities:Mapping[L,float];model:str
	def __post_init__(self)->None:require(output_problems(self.item,self.task,self.probabilities,self.model))
	@classmethod
	def create(cls,*,item:str,task:JevTask[L],probabilities:Mapping[L,float],model:str)->'Result[JevOutput[L]]':return build(output_problems(item,task,probabilities,model),lambda:cls(item=item,task=task,probabilities=dict(probabilities),model=model))
def output_problems[L](item:str,task:JevTask[L],probabilities:Mapping[L,float],model:str)->tuple[str,...]:return failed_checks(Check(not is_blank(item),'a Jev output needs an item'),Check(model==JEV_VERSION,f"model {model!r} is not the pinned {JEV_VERSION}"),Check(set(probabilities)==set(task.options),"probabilities must cover exactly the task's options"),Check(all(0<=p<=1 for p in probabilities.values()),'each probability must lie in [0, 1]'),Check(isclose(sum(probabilities.values()),1,abs_tol=PROBABILITY_SUM_TOLERANCE),'probabilities must sum to 1'))
def yes_no_output(*,item:str,task:JevTask[bool],p_yes:float,model:str)->'Result[JevOutput[bool]]':return JevOutput.create(item=item,task=task,probabilities={True:p_yes,False:1-p_yes},model=model)
@dataclass(frozen=True)
class Answer[L]:label:L;probability:float
def winner[L](output:JevOutput[L])->Answer[L]:label,probability=max(output.probabilities.items(),key=lambda pair:pair[1]);return Answer(label,probability)
def yes_probability(output:JevOutput[bool])->float:return output.probabilities[True]
def reading_order(outputs:Iterable[JevOutput[bool]])->list[JevOutput[bool]]:return sorted(outputs,key=yes_probability,reverse=True)
@dataclass(frozen=True,kw_only=True)
class GoldItem[L]:
	coder_a:L;coder_b:L;gold:L;jev:JevOutput[L]
	def __post_init__(self)->None:require(gold_item_problems(self.coder_a,self.coder_b,self.gold,self.jev.task.options))
def gold_item_problems[L](coder_a:L,coder_b:L,gold:L,options:Collection[L])->tuple[str,...]:return failed_checks(Check({coder_a,coder_b,gold}<=set(options),'gold labels must be options of the task'),Check(coder_a!=coder_b or gold==coder_a,'when both coders agree, their label is the gold label'))
@dataclass(frozen=True)
class Automated:accept_from:float
@dataclass(frozen=True)
class Manual:reasons:tuple[str,...]
@dataclass(frozen=True,kw_only=True)
class QuestionValidation[L]:question:Question[L];coder_kappa:float;jev_kappa:float;verdict:Automated|Manual
@dataclass(frozen=True,kw_only=True)
class TaskValidation[L]:
	task:JevTask[L];gold:tuple[GoldItem[L],...];sign_off:HumanSignOff
	def __post_init__(self)->None:require(gold_set_problems(self.task,self.gold))
	@cached_property
	def questions(self)->tuple[QuestionValidation[L],...]:return tuple(validate_question(q,self.gold)for q in questions_of(self.task))
	def verdict_for(self,question:Question[L])->Automated|Manual:return next((q.verdict for q in self.questions if q.question==question),Manual(('question was not validated',)))
def validate_task[L](task:JevTask[L],gold:Collection[GoldItem[L]],sign_off:HumanSignOff)->Result[TaskValidation[L]]:return build(gold_set_problems(task,gold),lambda:TaskValidation(task=task,gold=tuple(gold),sign_off=sign_off))
def gold_set_problems[L](task:JevTask[L],gold:Iterable[GoldItem[L]])->tuple[str,...]:return failed_checks(Check(all(g.jev.task==task for g in gold),f"every gold item must be Jev's answer on {task.name!r}"))
def validate_question[L](question:Question[L],gold:Collection[GoldItem[L]])->QuestionValidation[L]:coder_kappa=kappa([(on_question(question,g.coder_a),on_question(question,g.coder_b))for g in gold]);jev_kappa=kappa([(on_question(question,g.gold),on_question(question,winner(g.jev).label))for g in gold]);problems=failed_checks(Check(len(gold)>=GOLD_SET_SIZE,f"gold set has {len(gold)} items, needs {GOLD_SET_SIZE}"),Check(coder_kappa>=KAPPA_BAR,f"the two coders agree at kappa {coder_kappa:.2f}, below {KAPPA_BAR}: fix the codebook first"),Check(jev_kappa>=KAPPA_BAR,f"Jev agrees with gold at kappa {jev_kappa:.2f}, below {KAPPA_BAR}"));return QuestionValidation(question=question,coder_kappa=coder_kappa,jev_kappa=jev_kappa,verdict=Manual(problems)if problems else calibrated(question,gold))
def kappa(pairs:Collection[tuple[bool,bool]])->float:
	if len({label for pair in pairs for label in pair})<2:return nan
	return float(cohen_kappa_score([a for(a,_)in pairs],[b for(_,b)in pairs]))
def calibrated[L](question:Question[L],gold:Collection[GoldItem[L]])->Automated|Manual:return next((Automated(t)for t in THRESHOLDS_TO_TRY if precision(question,gold,t)>=MIN_PRECISION),Manual((f"under {MIN_PRECISION:.0%} of the answers Jev would auto-accept are correct, even at {RAISED_ACCEPT_FROM}",)))
def precision[L](question:Question[L],gold:Iterable[GoldItem[L]],threshold:float)->float:
	accepted=[g for g in gold if would_auto_accept(question,g.jev,threshold)]
	if not accepted:return nan
	return sum(winner(g.jev).label==g.gold for g in accepted)/len(accepted)
def would_auto_accept[L](question:Question[L],output:JevOutput[L],threshold:float)->bool:answer=winner(output);return answer.probability>=threshold and question_for(output.task,answer.label)==question
@dataclass(frozen=True,kw_only=True)
class Decided[L]:
	item:str;task:str;label:L;by:TaskValidation[L]|HumanSignOff
	def __post_init__(self)->None:require(decision_problems(self.task,self.label,self.by))
def decision_problems[L](task:str,label:L,by:TaskValidation[L]|HumanSignOff)->tuple[str,...]:
	if isinstance(by,HumanSignOff):return()
	return failed_checks(Check(by.task.name==task,f"Jev was validated for {by.task.name!r}, not {task!r}"),Check(by.task.automation is Automation.WHEN_VALIDATED,'people read every item on this task'),Check(isinstance(by.verdict_for(question_for(by.task,label)),Automated),'this question is coded by hand'))
@dataclass(frozen=True)
class NeedsReview[L]:output:JevOutput[L];reasons:tuple[str,...]
def route[L](output:JevOutput[L],validation:TaskValidation[L]|None)->Decided[L]|NeedsReview[L]:
	if validation is None:return NeedsReview(output,('task not yet validated against a gold set',))
	answer=winner(output);reasons=acceptance_problems(output.task,answer,validation)
	if reasons:return NeedsReview(output,reasons)
	return Decided(item=output.item,task=output.task.name,label=answer.label,by=validation)
def acceptance_problems[L](task:JevTask[L],answer:Answer[L],validation:TaskValidation[L])->tuple[str,...]:task_checks=failed_checks(Check(validation.task==task,f"validation covers {validation.task.name!r}, not {task.name!r}"),Check(task.automation is Automation.WHEN_VALIDATED,'people read every item on this task'));return task_checks+threshold_problems(validation.verdict_for(question_for(task,answer.label)),answer.probability)
def threshold_problems(verdict:Automated|Manual,probability:float)->tuple[str,...]:
	if isinstance(verdict,Manual):return verdict.reasons
	return failed_checks(Check(probability>=verdict.accept_from,f"winning answer's probability {probability:.2f} is below {verdict.accept_from}"))