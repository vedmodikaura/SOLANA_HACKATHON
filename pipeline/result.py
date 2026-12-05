from collections.abc import Callable
from dataclasses import dataclass
@dataclass(frozen=True)
class Ok[T]:value:T
@dataclass(frozen=True)
class Err:reasons:tuple[str,...]
type Result[T]=Ok[T]|Err
def build[T](problems:tuple[str,...],make:Callable[[],T])->Result[T]:return Err(problems)if problems else Ok(make())
def then[T,U](result:Result[T],step:Callable[[T],Result[U]])->Result[U]:return step(result.value)if isinstance(result,Ok)else result