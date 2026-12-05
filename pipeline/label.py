import hashlib
import re
from collections.abc import Collection,Mapping,Sequence
from dataclasses import dataclass
from datetime import UTC,datetime
from decimal import Decimal
from enum import Enum
from functools import cached_property
from string import Template
from typing import Final
import jcs
from pipeline.devnet import SolanaAddress
from pipeline.phase import HumanSignOff
from pipeline.result import Result,build
from pipeline.validation import Check,failed_checks,is_blank,require
MONTHS:Final=('January','February','March','April','May','June','July','August','September','October','November','December')
class Tier(Enum):CORE='core';SUPPORTING='supporting'
@dataclass(frozen=True,kw_only=True)
class LabelItem:
	key:str;wording:str;tier:Tier
	def __post_init__(self)->None:require(item_problems(self.key,self.wording))
	@classmethod
	def create(cls,*,key:str,wording:str,tier:Tier)->'Result[LabelItem]':return build(item_problems(key,wording),lambda:cls(key=key,wording=wording,tier=tier))
def item_problems(key:str,wording:str)->tuple[str,...]:return failed_checks(Check(re.fullmatch('[a-z][a-z0-9_]*',key)is not None,f"item key {key!r} must be snake_case"),Check(not is_blank(wording),'an item needs wording'),Check(Template(wording).is_valid(),f"item {key!r} has a malformed $placeholder"))
@dataclass(frozen=True,kw_only=True)
class LabelTemplate:
	version:str;items:tuple[LabelItem,...]
	def __post_init__(self)->None:require(template_problems(self.version,self.items))
	@classmethod
	def create(cls,*,version:str,items:Sequence[LabelItem])->'Result[LabelTemplate]':return build(template_problems(version,items),lambda:cls(version=version,items=tuple(items)))
def template_problems(version:str,items:Sequence[LabelItem])->tuple[str,...]:return failed_checks(Check(not is_blank(version),'a template needs a version'),Check(any(i.tier is Tier.CORE for i in items),'a template needs at least one core item'),Check(len({i.key for i in items})==len(items),'item keys must be distinct'))
def core_keys(template:LabelTemplate)->frozenset[str]:return frozenset(i.key for i in template.items if i.tier is Tier.CORE)
def placeholders(template:LabelTemplate)->frozenset[str]:return frozenset(name for i in template.items for name in Template(i.wording).get_identifiers())
def sha256_of_canonical(document:object)->str:return hashlib.sha256(jcs.canonicalize(document)).hexdigest()
def template_document(template:LabelTemplate)->dict[str,object]:return{'version':template.version,'items':[{'key':i.key,'wording':i.wording,'tier':i.tier.value}for i in template.items]}
@dataclass(frozen=True)
class FrozenTemplate:
	template:LabelTemplate;sign_off:HumanSignOff
	@cached_property
	def hash(self)->str:return sha256_of_canonical(template_document(self.template))
@dataclass(frozen=True)
class RenderedLabel:
	frozen:FrozenTemplate;facts:tuple[tuple[str,str],...]
	def __post_init__(self)->None:require(missing_fact_problems(self.frozen.template,dict(self.facts).keys()))
	@cached_property
	def texts(self)->tuple[tuple[str,str],...]:return tuple((i.key,Template(i.wording).substitute(dict(self.facts)))for i in self.frozen.template.items)
	@cached_property
	def hash(self)->str:return sha256_of_canonical(label_document(self))
def missing_fact_problems(template:LabelTemplate,keys:Collection[str])->tuple[str,...]:missing=sorted(placeholders(template)-set(keys));return failed_checks(Check(not missing,'facts missing for: '+', '.join(missing)))
def label_document(label:RenderedLabel)->dict[str,object]:return{'template_version':label.frozen.template.version,'template_hash':label.frozen.hash,'items':[{'key':key,'text':text}for(key,text)in label.texts],'facts':dict(label.facts)}
def render_label(frozen:FrozenTemplate,facts:Mapping[str,str])->Result[RenderedLabel]:return build(missing_fact_problems(frozen.template,facts.keys()),lambda:RenderedLabel(frozen,tuple(sorted(facts.items()))))
@dataclass(frozen=True,kw_only=True)
class Currency:
	code:str;decimals:int
	def __post_init__(self)->None:require(currency_problems(self.code,self.decimals))
	@classmethod
	def create(cls,*,code:str,decimals:int)->'Result[Currency]':return build(currency_problems(code,decimals),lambda:cls(code=code,decimals=decimals))
def currency_problems(code:str,decimals:int)->tuple[str,...]:return failed_checks(Check(re.fullmatch('[A-Z]{3,5}',code)is not None,f"currency code {code!r} must be 3-5 capitals"),Check(0<=decimals<=18,f"decimals must lie in [0, 18], got {decimals}"))
USDC:Final=Currency(code='USDC',decimals=6)
GBP:Final=Currency(code='GBP',decimals=2)
def format_amount(base_units:int,currency:Currency)->str:return f"{display_value(Decimal(base_units).scaleb(-currency.decimals)):,} {currency.code}"
def display_value(value:Decimal)->Decimal:two_places=value.quantize(Decimal('0.01'));return two_places if two_places==value else value
def format_deadline(moment:datetime)->str:utc=moment.astimezone(UTC);return f"{utc.day} {MONTHS[utc.month-1]} {utc.year}, {utc:%H:%M} UTC"
@dataclass(frozen=True,kw_only=True)
class RaiseTerms:
	issuer:str;currency:Currency;target:int;per_investor_cap:int;deadline:datetime;escrow:SolanaAddress;share_mint:SolanaAddress
	def __post_init__(self)->None:require(terms_problems(self.issuer,self.target,self.per_investor_cap,self.deadline))
	@classmethod
	def create(cls,*,issuer:str,currency:Currency,target:int,per_investor_cap:int,deadline:datetime,escrow:SolanaAddress,share_mint:SolanaAddress)->'Result[RaiseTerms]':return build(terms_problems(issuer,target,per_investor_cap,deadline),lambda:cls(issuer=issuer,currency=currency,target=target,per_investor_cap=per_investor_cap,deadline=deadline,escrow=escrow,share_mint=share_mint))
def terms_problems(issuer:str,target:int,per_investor_cap:int,deadline:datetime)->tuple[str,...]:return failed_checks(Check(not is_blank(issuer),'terms need an issuer'),Check(target>0,'the target must be positive'),Check(0<per_investor_cap<=target,'the per-investor cap must be positive and at most the target'),Check(deadline.utcoffset()is not None,'the deadline must carry a time zone'))
def terms_facts(terms:RaiseTerms)->dict[str,str]:return{'issuer':terms.issuer,'target':format_amount(terms.target,terms.currency),'per_investor_cap':format_amount(terms.per_investor_cap,terms.currency),'deadline':format_deadline(terms.deadline),'escrow':terms.escrow.text,'share_mint':terms.share_mint.text}