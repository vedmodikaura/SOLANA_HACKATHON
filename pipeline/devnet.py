from collections.abc import Callable,Container,Iterable,Sequence
from dataclasses import dataclass
from enum import Enum
from solders.pubkey import Pubkey
from solders.signature import Signature
from pipeline.phase import CriterionResult
from pipeline.result import Result,build
from pipeline.validation import Check,failed_checks,require
def parses(parse:Callable[[str],object],text:str)->bool:
	try:parse(text)
	except ValueError:return False
	return True
@dataclass(frozen=True)
class DevnetSignature:
	text:str
	def __post_init__(self)->None:require(signature_problems(self.text))
	@classmethod
	def create(cls,text:str)->'Result[DevnetSignature]':return build(signature_problems(text),lambda:cls(text))
def signature_problems(text:str)->tuple[str,...]:return failed_checks(Check(parses(Signature.from_string,text),f"not a base58 Solana signature: {text!r}"))
@dataclass(frozen=True)
class SolanaAddress:
	text:str
	def __post_init__(self)->None:require(address_problems(self.text))
	@classmethod
	def create(cls,text:str)->'Result[SolanaAddress]':return build(address_problems(text),lambda:cls(text))
def address_problems(text:str)->tuple[str,...]:return failed_checks(Check(parses(Pubkey.from_string,text),f"not a base58 Solana address: {text!r}"))
@dataclass(frozen=True)
class DevnetTransaction[I:Enum]:instruction:I;signature:DevnetSignature
def unconfirmed_instructions[I:Enum](every:Iterable[I],claimed:Iterable[DevnetTransaction[I]],confirmed:Container[DevnetSignature])->tuple[I,...]:covered={tx.instruction for tx in claimed if tx.signature in confirmed};return tuple(i for i in every if i not in covered)
def demo_criterion[I:Enum](*,what:str,every:Sequence[I],claimed:Iterable[DevnetTransaction[I]],confirmed:Container[DevnetSignature])->CriterionResult:missing=unconfirmed_instructions(every,claimed,confirmed);return CriterionResult(criterion=f"Confirmed devnet signature for every {what}",met=not missing,detail='missing: '+', '.join(str(i.value)for i in missing)if missing else'all confirmed')