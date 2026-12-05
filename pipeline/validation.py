import re
from collections.abc import Iterable
from typing import NamedTuple
class InvariantViolation(Exception):0
class Check(NamedTuple):holds:bool;problem:str
def failed_checks(*checks:Check)->tuple[str,...]:return tuple(check.problem for check in checks if not check.holds)
def require(problems:tuple[str,...])->None:
	if problems:raise InvariantViolation('; '.join(problems))
def is_blank(text:str)->bool:return not text.strip()
def name_key(text:str)->str:return' '.join(text.split()).casefold()
def count_distinct_texts(texts:Iterable[str])->int:return len(set(map(name_key,texts)))
def is_sha256_hex(text:str)->bool:return re.fullmatch('[0-9a-f]{64}',text)is not None