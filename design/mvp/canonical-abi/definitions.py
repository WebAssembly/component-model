# After the Boilerplate section, this file is ordered to line up with the code
# blocks in ../CanonicalABI.md (split by # comment lines). If you update this
# file, don't forget to update ../CanonicalABI.md.

### Boilerplate

from dataclasses import dataclass
from typing import Optional, Callable, Literal
from enum import Enum, IntEnum
import math
import struct
import random
import threading

class Trap(BaseException): pass
class CoreWebAssemblyException(BaseException): pass

class Type: pass
class ValType(Type): pass
class ExternType(Type): pass
class CoreExternType(Type): pass

@dataclass
class CoreImportDecl:
  module: str
  field: str
  t: CoreExternType

@dataclass
class CoreExportDecl:
  name: str
  t: CoreExternType

@dataclass
class ModuleType(ExternType):
  imports: list[CoreImportDecl]
  exports: list[CoreExportDecl]

@dataclass
class CoreFuncType(CoreExternType):
  params: list[str]
  results: list[str]
  def __eq__(self, other):
    return self.params == other.params and self.results == other.results

CoreValType = int | float

def types_match_values(ts, vs):
  if len(ts) != len(vs):
    return False
  return all(type_matches_value(t, v) for t,v in zip(ts, vs))

def type_matches_value(t, v):
  match t:
    case 'i32' | 'i64': return type(v) == int
    case 'f32' | 'f64': return type(v) == float
    case CoreRefType(): return ref_test(v, t)
  assert(False)

# Core Wasm GC types. Rec groups are compared structurally, which gives
# iso-recursive type canonicalization for free, since references to other types
# in the same rec group are rec-group-relative (`CoreRecIdx`).

@dataclass(frozen = True)
class CoreRecIdx:
  i: int

@dataclass(frozen = True)
class CoreRefType:
  heap_type: str | CoreDefType # 'extern', 'any', 'eq', 'struct', 'array' or a defined type
  nullable: bool = False

@dataclass(frozen = True)
class CoreFieldType:
  t: str | CoreRefType # 'i8', 'i16', 'i32', 'i64', 'f32', 'f64' or a reference type
  mutable: bool = False

@dataclass(frozen = True)
class CoreStructType:
  fields: tuple[CoreFieldType, ...]

@dataclass(frozen = True)
class CoreArrayType:
  elem: CoreFieldType

@dataclass(frozen = True)
class CoreSubType:
  final: bool
  supertypes: tuple[CoreRecIdx | CoreDefType, ...]
  comptype: CoreStructType | CoreArrayType

@dataclass(frozen = True)
class CoreRecType:
  subtypes: tuple[CoreSubType, ...]

@dataclass(frozen = True)
class CoreDefType:
  rec: CoreRecType
  i: int

  def comptype(self):
    return self.rec.subtypes[self.i].comptype

  def supertypes(self):
    for st in self.rec.subtypes[self.i].supertypes:
      if isinstance(st, CoreRecIdx):
        yield CoreDefType(self.rec, st.i)
      else:
        yield st

  def matches(self, other):
    return self == other or any(st.matches(other) for st in self.supertypes())

# Core Wasm GC objects and the subset of GC instructions used by the Canonical
# ABI. Packed (`i8` and `i16`) fields hold their zero-extended bits.

@dataclass(eq = False)
class GcStruct:
  t: CoreDefType
  fields: list[any]

@dataclass(eq = False)
class GcArray:
  t: CoreDefType
  elems: list[any]

def wrap_packed(t, v):
  match t:
    case 'i8'                                          : return v % (1 << 8)
    case 'i16'                                         : return v % (1 << 16)
    case 'i32' | 'i64' | 'f32' | 'f64' | CoreRefType() : return v

def struct_new(t: CoreDefType, vs): # struct.new
  fields = t.comptype().fields
  assert(len(fields) == len(vs))
  return GcStruct(t, [wrap_packed(f.t, v) for f,v in zip(fields, vs)])

def struct_get(s: GcStruct, i): # struct.get or struct.get_u
  return s.fields[i]

def struct_set(s: GcStruct, i, v): # struct.set
  field = s.t.comptype().fields[i]
  assert(field.mutable)
  s.fields[i] = wrap_packed(field.t, v)

def array_new_fixed(t: CoreDefType, vs): # array.new_fixed
  return GcArray(t, [wrap_packed(t.comptype().elem.t, v) for v in vs])

def array_len(a: GcArray): # array.len
  return len(a.elems)

def array_get(a: GcArray, i): # array.get or array.get_u
  return a.elems[i]

def storage_byte_size(t):
  match t:
    case 'i8'          : return 1
    case 'i16'         : return 2
    case 'i32' | 'f32' : return 4
    case 'i64' | 'f64' : return 8

def ref_test(v, rt: CoreRefType): # ref.test
  if v is None:
    return rt.nullable
  match rt.heap_type:
    case 'extern'      : return True
    case 'any' | 'eq'  : return isinstance(v, GcStruct | GcArray)
    case 'struct'      : return isinstance(v, GcStruct)
    case 'array'       : return isinstance(v, GcArray)
    case CoreDefType() : return isinstance(v, GcStruct | GcArray) and v.t.matches(rt.heap_type)
  assert(False)

@dataclass
class CoreMemoryType(CoreExternType):
  initial: list[int]
  maximum: Optional[int]

@dataclass
class ExternDecl:
  name: str
  t: ExternType

@dataclass
class ComponentType(ExternType):
  imports: list[ExternDecl]
  exports: list[ExternDecl]

@dataclass
class InstanceType(ExternType):
  exports: list[ExternDecl]

@dataclass
class FuncType(ExternType):
  params: list[tuple[str,ValType]]
  result: list[ValType|tuple[str,ValType]]
  async_: bool = False
  def param_types(self):
    return self.extract_types(self.params)
  def result_type(self):
    return self.extract_types(self.result)
  def extract_types(self, vec):
    if len(vec) == 0:
      return []
    if isinstance(vec[0], ValType):
      return vec
    return [t for name,t in vec]

@dataclass
class PrimValType(ValType):
  pass

class BoolType(PrimValType): pass
class S8Type(PrimValType): pass
class U8Type(PrimValType): pass
class S16Type(PrimValType): pass
class U16Type(PrimValType): pass
class S32Type(PrimValType): pass
class U32Type(PrimValType): pass
class S64Type(PrimValType): pass
class U64Type(PrimValType): pass
class F32Type(PrimValType): pass
class F64Type(PrimValType): pass
class CharType(PrimValType): pass
class StringType(PrimValType): pass
class ErrorContextType(ValType): pass

@dataclass
class ListType(ValType):
  t: ValType
  l: Optional[int] = None

@dataclass
class FieldType:
  label: str
  t: ValType

@dataclass
class RecordType(ValType):
  fields: list[FieldType]

@dataclass
class TupleType(ValType):
  ts: list[ValType]

@dataclass
class CaseType:
  label: str
  t: Optional[ValType]

@dataclass
class VariantType(ValType):
  cases: list[CaseType]

@dataclass
class EnumType(ValType):
  labels: list[str]

@dataclass
class OptionType(ValType):
  t: ValType

@dataclass
class ResultType(ValType):
  ok: Optional[ValType]
  error: Optional[ValType]

@dataclass
class MapType(ValType):
  k: ValType # <keytype>
  v: ValType

@dataclass
class UnionType(ValType):
  cases: list[CaseType] # every case has a payload

@dataclass
class FlagsType(ValType):
  labels: list[str]

@dataclass
class OwnType(ValType):
  rt: ResourceType

@dataclass
class BorrowType(ValType):
  rt: ResourceType

@dataclass
class StreamType(ValType):
  t: Optional[ValType]

@dataclass
class FutureType(ValType):
  t: Optional[ValType]

# START

def trap():
  current_instance().store.lock_down()
  raise Trap()

def trap_if(cond):
  if cond:
    trap()

## Component Instances

class ComponentInstance:
  store: Store
  handles: Table[ResourceHandle | Waitable | WaitableSet | ErrorContext]
  threads: Table[Thread]
  may_leave: bool
  backpressure: int
  num_waiting_to_enter: int
  exclusive_thread: Optional[Thread]

  def __init__(self, store):
    self.store = store
    self.handles = Table()
    self.threads = Table()
    self.may_leave = True
    self.backpressure = 0
    self.num_waiting_to_enter = 0
    self.exclusive_thread = None

## Concurrency

### Stack Switching

class Continuation:
  lock: threading.Lock
  handler: Handler

class Handler:
  lock: threading.Lock
  current_thread: Thread
  cont: Optional[Continuation]
  result: Optional[Thread] | Trap

thread_local_handler = threading.local()

def new_already_acquired_lock() -> threading.Lock:
  lock = threading.Lock()
  lock.acquire()
  return lock

def cont_new(f: Callable[[], Optional[Thread]]) -> Continuation:
  cont = Continuation()
  cont.lock = new_already_acquired_lock()
  def thread_base():
    cont.lock.acquire()
    thread_local_handler.value = cont.handler
    try:
      result = f()
    except Trap as t:
      result = t
    handler = thread_local_handler.value
    handler.cont = None
    handler.result = result
    handler.lock.release()
  threading.Thread(target = thread_base).start()
  return cont

def resume(cont: Continuation, current_thread: Thread) -> \
           tuple[Optional[Continuation], Optional[Thread]]:
  handler = Handler()
  handler.lock = new_already_acquired_lock()
  handler.current_thread = current_thread
  cont.handler = handler
  cont.lock.release()
  handler.lock.acquire()
  if isinstance(handler.result, Trap):
    raise handler.result
  return (handler.cont, handler.result)

def block(switch_to: Optional[Thread] = None):
  cont = Continuation()
  cont.lock = new_already_acquired_lock()
  handler = thread_local_handler.value
  handler.cont = cont
  handler.result = switch_to
  handler.lock.release()
  cont.lock.acquire()
  thread_local_handler.value = cont.handler

def current_thread() -> Thread:
  return thread_local_handler.value.current_thread

def current_task() -> Task:
  return current_thread().task

def current_instance() -> ComponentInstance:
  return current_task().inst

### Threads

class Thread:
  cont: Optional[Continuation] | Literal['running']
  ready_func: Optional[Callable[[], bool]]
  task: Task
  index: Optional[int]
  storage: tuple[int,int]
  cancellable: bool

  def __init__(self, task, thread_func):
    self.cont = cont_new(thread_func)
    self.ready_func = None
    self.task = task
    self.index = None
    self.storage = [0,0]
    self.cancellable = False
    assert(self.suspended())

  def running(self):
    return self.cont == 'running'

  def exited(self):
    return self.cont is None

  def blocked(self):
    return not (self.running() or self.exited())

  def suspended(self):
    return self.blocked() and self.ready_func is None

  def waiting(self):
    return self.blocked() and self.ready_func is not None

  def ready(self):
    return self.waiting() and self.ready_func()

  def start_waiting(self, ready_func):
    assert(self.ready_func is None)
    self.ready_func = ready_func
    self.task.inst.store.waiting.append(self)

  def stop_waiting(self):
    assert(self.waiting())
    self.ready_func = None
    self.task.inst.store.waiting.remove(self)

  def resume_later(self):
    assert(self.suspended())
    self.start_waiting(ready_func = lambda: True)
    assert(self.ready())

  def resume(self):
    assert(self.blocked())
    if self.waiting():
      self.stop_waiting()
    thread = self
    while thread is not None:
      cont = thread.cont
      thread.cont = 'running'
      (thread.cont, thread) = resume(cont, thread)
    assert(self.blocked() or self.exited())

  def suspend(self):
    assert(self.running())
    block()
    assert(self.running())

  def wait_until(self, ready_func):
    assert(self.running())
    if ready_func() and not DETERMINISTIC_PROFILE and random.randint(0,1):
      return
    self.start_waiting(ready_func)
    block()
    assert(self.running())

  def yield_(self):
    return self.wait_until(ready_func = lambda: True)

  def suspend_then_resume(self, other: Thread):
    assert(self.running() and other.suspended())
    block(switch_to = other)
    assert(self.running())

  def yield_then_resume(self, other: Thread):
    assert(self.running() and other.suspended())
    self.start_waiting(ready_func = lambda: True)
    block(switch_to = other)
    assert(self.running())

  def suspend_then_promote(self, other: Thread):
    assert(self.running())
    if other.ready():
      other.stop_waiting()
      self.suspend_then_resume(other)
    else:
      self.suspend()
    assert(self.running())

  def yield_then_promote(self, other: Thread):
    assert(self.running())
    if other.ready():
      other.stop_waiting()
      self.yield_then_resume(other)
    else:
      self.yield_()
    assert(self.running())

### Tasks

OnStart = Callable[[], list[any]]
OnResolve = Callable[[Optional[list[any]]], None]
OnCancel = Callable[[], None]
FuncInst = Callable[[OnStart, OnResolve], OnCancel]

class Task:
  class State(Enum):
    INITIAL = 1
    STARTED = 2
    PENDING_CANCEL = 3
    CANCEL_DELIVERED = 4
    RESOLVED = 5

  ft: FuncType
  opts: CanonicalOptions
  inst: ComponentInstance
  on_start: OnStart
  on_resolve: OnResolve
  state: State
  num_borrows: int
  implicit_thread: Optional[Thread]

  def __init__(self, ft, opts, inst, on_start, on_resolve):
    self.ft = ft
    self.opts = opts
    self.inst = inst
    self.on_start = on_start
    self.on_resolve = on_resolve
    self.state = Task.State.INITIAL
    self.num_borrows = 0
    self.implicit_thread = None

  def needs_exclusive(self):
    assert(self.ft.async_)
    return not self.opts.async_ or self.opts.callback

  def enter_implicit_thread(self):
    assert(self.state == Task.State.INITIAL)
    self.implicit_thread = current_thread()
    if self.ft.async_:
      def has_backpressure():
        return (self.inst.backpressure > 0 or
                (self.needs_exclusive() and self.inst.exclusive_thread is not None))
      if has_backpressure() or self.inst.num_waiting_to_enter > 0:
        self.inst.num_waiting_to_enter += 1
        self.implicit_thread.wait_until(lambda: not has_backpressure())
        self.inst.num_waiting_to_enter -= 1
        if self.deliver_pending_cancel():
          self.cancel()
          return False
      if self.needs_exclusive():
        assert(self.inst.exclusive_thread is None)
        self.inst.exclusive_thread = self.implicit_thread
    self.implicit_thread.index = self.inst.threads.add(self.implicit_thread)
    return True

  def exit_implicit_thread(self):
    assert(current_thread() is self.implicit_thread)
    self.inst.threads.remove(self.implicit_thread.index)
    if self.ft.async_ and self.needs_exclusive():
      assert(self.inst.exclusive_thread is self.implicit_thread)
      self.inst.exclusive_thread = None

  def request_cancellation(self):
    if self.state == Task.State.INITIAL:
      self.state = Task.State.PENDING_CANCEL
      self.implicit_thread.resume()
      assert(self.state == Task.State.RESOLVED)
    else:
      assert(self.state == Task.State.STARTED)
      self.state = Task.State.PENDING_CANCEL
      if self.implicit_thread.cancellable and self.implicit_thread.ready():
        self.implicit_thread.resume()

  def has_pending_cancel(self):
    return self.state == Task.State.PENDING_CANCEL

  def deliver_pending_cancel(self) -> bool:
    if self.has_pending_cancel():
      self.state = Task.State.CANCEL_DELIVERED
      return True
    else:
      return False

  def start(self) -> list[any]:
    assert(self.state == Task.State.INITIAL)
    self.state = Task.State.STARTED
    return self.on_start()

  def return_(self, result):
    trap_if(self.state == Task.State.RESOLVED)
    trap_if(self.num_borrows > 0)
    assert(result is not None)
    self.on_resolve(result)
    self.state = Task.State.RESOLVED

  def cancel(self):
    trap_if(self.state != Task.State.CANCEL_DELIVERED)
    trap_if(self.num_borrows > 0)
    self.on_resolve(None)
    self.state = Task.State.RESOLVED

## Embedding API

class Store:
  waiting: list[Thread]
  nesting_depth: int
  lockdown: bool

  def __init__(self):
    self.waiting = []
    self.nesting_depth = 0
    self.lockdown = False

  def is_locked_down(self):
    return self.lockdown

  def lock_down(self):
    self.lockdown = True

  def invoke(self, f: FuncInst, on_start: OnStart, on_resolve: OnResolve) -> OnCancel:
    assert(not self.lockdown)
    self.nesting_depth += 1
    request_cancellation = f(on_start, on_resolve)
    self.nesting_depth -= 1
    def on_cancel():
      assert(not self.lockdown)
      self.nesting_depth += 1
      request_cancellation()
      self.nesting_depth -= 1
    return on_cancel

  CoreFuncInst = Callable[[list[CoreValType]], list[CoreValType]]

  def lift(self, f: CoreFuncInst, ft: FuncType, opts: CanonicalOptions, inst: ComponentInstance) -> FuncInst:
    def func_inst(on_start: OnStart, on_resolve: OnResolve) -> OnCancel:
      assert(self.nesting_depth > 0)
      on_cancel = canon_lift(f, ft, opts, inst, on_start, on_resolve)
      assert(self.nesting_depth > 0)
      return on_cancel
    return func_inst

  def lower(self, f: FuncInst, ft: FuncType, opts: CanonicalOptions, inst: ComponentInstance) -> CoreFuncInst:
    def core_func_inst(args: list[CoreValType]) -> list[CoreValType]:
      assert(inst is current_instance())
      assert(self.nesting_depth > 0)
      flat_results = canon_lower(f, ft, opts, args)
      assert(self.nesting_depth > 0)
      return flat_results
    return core_func_inst

  def tick(self):
    assert(not self.lockdown)
    assert(self.nesting_depth == 0)
    self.nesting_depth += 1
    candidates = { thread for thread in self.waiting if thread.ready() }
    if candidates:
      thread = random.choice(list(candidates))
      thread.resume()
    self.nesting_depth -= 1

## Canonical ABI Options

def ptr_size(ptr_type):
  match ptr_type:
    case 'i32':
      return 4
    case 'i64':
      return 8

@dataclass
class MemInst:
  bytes: bytearray
  addrtype: Literal['i32', 'i64']

  def __getitem__(self, i):
    return self.bytes[i]

  def __setitem__(self, i, v):
    self.bytes[i] = v

  def __len__(self):
    return len(self.bytes)

  def ptr_type(self):
    return self.addrtype

  def ptr_size(self):
    return ptr_size(self.ptr_type())

@dataclass
class LiftOptions:
  string_encoding: str = 'utf8'
  memory: Optional[MemInst] = None
  gc: bool = False

  def equal(lhs, rhs):
    return lhs.string_encoding == rhs.string_encoding and \
           lhs.memory is rhs.memory and \
           lhs.gc == rhs.gc

@dataclass
class LiftLowerOptions(LiftOptions):
  realloc: Optional[Callable] = None

@dataclass
class CanonicalOptions(LiftLowerOptions):
  post_return: Optional[Callable] = None
  async_: bool = False
  callback: Optional[Callable] = None

## Lifting and Lowering Context

class LiftLowerContext:
  direction: Literal['lift', 'lower']
  opts: LiftLowerOptions
  inst: ComponentInstance
  borrow_scope: Optional[Task|Subtask]

  def __init__(self, direction, opts, inst, borrow_scope = None):
    self.direction = direction
    self.opts = opts
    self.inst = inst
    self.borrow_scope = borrow_scope

  def reverse_direction(self):
    new_direction = 'lift' if self.direction == 'lower' else 'lower'
    return LiftLowerContext(new_direction, self.opts, self.inst, self.borrow_scope)

  def reallocate(self, old, old_byte_length, alignment, new_byte_length):
    ptrt = U32Type() if self.opts.memory.ptr_type() == 'i32' else U64Type()
    ft = FuncType([ptrt, ptrt, ptrt, ptrt], [ptrt], async_ = False)
    opts = CanonicalOptions(async_ = False)
    realloc = self.inst.store.lift(self.opts.realloc, ft, opts, self.inst)
    def on_start():
      return [old, old_byte_length, alignment, new_byte_length]
    ptr = None
    def on_resolve(result):
      nonlocal ptr
      [ptr] = result
    assert(self.inst.may_leave)
    self.inst.may_leave = False
    self.inst.store.invoke(realloc, on_start, on_resolve)
    self.inst.may_leave = True
    assert(ptr is not None)
    trap_if(ptr != align_to(ptr, alignment))
    trap_if(ptr + new_byte_length > len(self.opts.memory))
    return ptr

  def allocate(self, alignment, byte_length):
    return self.reallocate(0, 0, alignment, byte_length)

## Runtime State

### Table State

@dataclass
class TableEntry:
  item: any
  handle_ref: Optional[HandleRef] = None

class Table:
  array: list[Optional[TableEntry]]
  free: list[int]

  MAX_LENGTH = 2**28 - 1

  def __init__(self):
    self.array = [None]
    self.free = []

  def __iter__(self):
    for entry in self.array:
      if entry is not None:
        yield entry.item

  def get(self, i):
    trap_if(i >= len(self.array))
    trap_if(self.array[i] is None)
    return self.array[i].item

  def add(self, e):
    if self.free:
      i = self.free.pop()
      assert(self.array[i] is None)
      self.array[i] = TableEntry(e)
    else:
      i = len(self.array)
      trap_if(i > Table.MAX_LENGTH)
      self.array.append(TableEntry(e))
    return i

  def remove(self, i):
    e = self.get(i)
    self.array[i] = None
    self.free.append(i)
    return e

  def get_handle_ref(self, i):
    trap_if(i >= len(self.array))
    if self.array[i] is None:
      return None
    else:
      return self.array[i].handle_ref

  def set_handle_ref(self, i, r):
    trap_if(i >= len(self.array))
    trap_if(self.array[i] is None)
    trap_if(self.array[i].handle_ref is not None)
    self.array[i].handle_ref = r

### Resource State

class ResourceHandle:
  rt: ResourceType
  rep_val: int
  own: bool
  borrow_scope: Optional[Task]
  num_lends: int

  def __init__(self, rt, rep_val, own, borrow_scope = None):
    self.rt = rt
    self.rep_val = rep_val
    self.own = own
    self.borrow_scope = borrow_scope
    self.num_lends = 0

ANYREF = CoreRefType('any')

class ResourceType(Type):
  impl_inst: ComponentInstance
  rep: Literal['i32', 'i64'] | CoreRefType
  dtor: Optional[Callable]

  def __init__(self, impl_inst, rep, dtor = None):
    self.impl_inst = impl_inst
    self.rep = rep
    self.dtor = dtor

### Waitable State

class EventCode(IntEnum):
  NONE = 0
  SUBTASK = 1
  STREAM_READ = 2
  STREAM_WRITE = 3
  FUTURE_READ = 4
  FUTURE_WRITE = 5
  TASK_CANCELLED = 6

EventTuple = tuple[EventCode, int, int]

class Waitable:
  pending_event: Optional[Callable[[], EventTuple]]
  wset: Optional[WaitableSet]
  has_sync_waiter: bool

  def __init__(self):
    self.pending_event = None
    self.wset = None
    self.has_sync_waiter = False

  def set_pending_event(self, pending_event):
    self.pending_event = pending_event

  def has_pending_event(self):
    return bool(self.pending_event)

  def in_waitable_set(self):
    return self.wset is not None

  def wait_for_pending_event(self):
    assert(not self.in_waitable_set() and not self.has_sync_waiter)
    self.has_sync_waiter = True
    current_thread().wait_until(self.has_pending_event)
    self.has_sync_waiter = False

  def get_pending_event(self) -> EventTuple:
    pending_event = self.pending_event
    self.pending_event = None
    return pending_event()

  def join(self, wset):
    assert(not self.has_sync_waiter)
    if self.wset:
      self.wset.elems.remove(self)
    self.wset = wset
    if wset:
      wset.elems.append(self)

  def drop(self):
    assert(not self.has_sync_waiter)
    self.join(None)

class WaitableSet:
  elems: list[Waitable]
  num_waiting: int

  def __init__(self):
    self.elems = []
    self.num_waiting = 0

  def has_pending_event(self):
    return any(w.has_pending_event() for w in self.elems)

  def get_pending_event(self) -> EventTuple:
    assert(self.has_pending_event())
    random.shuffle(self.elems)
    for w in self.elems:
      assert(self is w.wset)
      if w.has_pending_event():
        return w.get_pending_event()

  def wait(self) -> EventTuple:
    self.num_waiting += 1
    current_thread().wait_until(self.has_pending_event)
    self.num_waiting -= 1
    return self.get_pending_event()

  def poll(self) -> EventTuple:
    if not self.has_pending_event():
      return (EventCode.NONE, 0, 0)
    else:
      return self.get_pending_event()

  def wait_from_callback(self) -> EventTuple:
    thread = current_thread()
    def ready():
      return (thread.task.inst.exclusive_thread is None
              and (self.has_pending_event() or thread.task.has_pending_cancel()))
    self.num_waiting += 1
    thread.wait_until(ready)
    self.num_waiting -= 1
    if thread.task.deliver_pending_cancel():
      return (EventCode.TASK_CANCELLED, 0, 0)
    else:
      return self.get_pending_event()

  def drop(self):
    trap_if(len(self.elems) > 0)
    trap_if(self.num_waiting > 0)

### Subtask State

class Subtask(Waitable):
  class State(IntEnum):
    STARTING = 0
    STARTED = 1
    RETURNED = 2
    CANCELLED_BEFORE_STARTED = 3
    CANCELLED_BEFORE_RETURNED = 4

  state: State
  on_cancel: Optional[OnCancel]
  lenders: Optional[list[ResourceHandle]]
  cancellation_requested: bool
  flat_results: list[CoreValType]

  def __init__(self):
    Waitable.__init__(self)
    self.state = Subtask.State.STARTING
    self.on_cancel = None
    self.lenders = []
    self.cancellation_requested = False
    self.flat_results = []

  def resolved(self):
    match self.state:
      case (Subtask.State.STARTING |
            Subtask.State.STARTED):
        return False
      case (Subtask.State.RETURNED |
            Subtask.State.CANCELLED_BEFORE_STARTED |
            Subtask.State.CANCELLED_BEFORE_RETURNED):
        return True

  def add_lender(self, lending_handle):
    assert(not self.resolve_delivered() and not self.resolved())
    lending_handle.num_lends += 1
    self.lenders.append(lending_handle)

  def resolve(self, state, flat_results):
    assert(state == Subtask.State.RETURNED or flat_results == [])
    assert(not self.resolved())
    self.state = state
    self.flat_results = flat_results
    assert(self.resolved())

  def deliver_resolve(self):
    assert(not self.resolve_delivered() and self.resolved())
    for h in self.lenders:
      h.num_lends -= 1
    self.lenders = None

  def resolve_delivered(self):
    assert(self.lenders is not None or self.resolved())
    return self.lenders is None

  def drop(self):
    trap_if(not self.resolve_delivered())
    Waitable.drop(self)

### Buffer State

class Buffer:
  MAX_LENGTH = 2**28 - 1
  t: ValType
  remain: Callable[[], int]

class ReadableBuffer(Buffer):
  read: Callable[[int], list[any]]

class WritableBuffer(Buffer):
  write: Callable[[list[any]]]

class GuestBuffer(Buffer):
  cx: LiftLowerContext
  t: ValType
  ptr: int
  progress: int
  length: int

  def __init__(self, t, cx, ptr, length):
    trap_if(length > Buffer.MAX_LENGTH)
    if t is not None:
      trap_if(ptr != align_to(ptr, alignment(cx, t)))
      trap_if(ptr + length * elem_size(cx, t) > len(cx.opts.memory))
    self.cx = cx
    self.t = t
    self.ptr = ptr
    self.progress = 0
    self.length = length

  def remain(self):
    return self.length - self.progress

class ReadableGuestBuffer(GuestBuffer, ReadableBuffer):
  def read(self, n):
    assert(n <= self.remain())
    if self.t:
      vs = load_list_from_valid_range(self.cx, self.ptr, n, self.t)
      self.ptr += n * elem_size(self.cx, self.t)
    else:
      vs = n * [()]
    self.progress += n
    return vs

class WritableGuestBuffer(GuestBuffer, WritableBuffer):
  def write(self, vs):
    assert(len(vs) <= self.remain())
    if self.t:
      store_list_into_valid_range(self.cx, vs, self.ptr, self.t)
      self.ptr += len(vs) * elem_size(self.cx, self.t)
    else:
      assert(all(v == () for v in vs))
    self.progress += len(vs)

class GcBuffer(Buffer):
  cx: LiftLowerContext
  t: Optional[ValType]
  elems: list[any]
  offset: int
  length: int
  progress: int

  def __init__(self, t, cx, elems, offset, length):
    trap_if(length > Buffer.MAX_LENGTH)
    if t is not None:
      trap_if(offset + length > len(elems))
    self.cx = cx
    self.t = t
    self.elems = elems
    self.offset = offset
    self.length = length
    self.progress = 0

  def remain(self):
    return self.length - self.progress

class ReadableGcBuffer(GcBuffer, ReadableBuffer):
  def read(self, n):
    assert(n <= self.remain())
    if self.t:
      vs = []
      for i in range(n):
        vs.append(self.lift(self.elems[self.offset + self.progress + i]))
    else:
      vs = n * [()]
    self.progress += n
    return vs

  def lift(self, v):
    return lift_gc_value(self.cx, v, self.t)

class WritableGcBuffer(GcBuffer, WritableBuffer):
  def write(self, vs):
    assert(len(vs) <= self.remain())
    if self.t:
      for i,v in enumerate(vs):
        self.elems[self.offset + self.progress + i] = self.lower(v)
    else:
      assert(all(v == () for v in vs))
    self.progress += len(vs)

  def lower(self, v):
    return lower_gc_value(self.cx, v, self.t)

class ReadableGcValueBuffer(ReadableGcBuffer):
  def __init__(self, t, cx, v = None):
    assert(t is not None or v is None)
    ReadableGcBuffer.__init__(self, t, cx, [v], 0, 1)

  def lift(self, v):
    return lift_unpacked_gc_value(self.cx, v, self.t)

def lift_unpacked_gc_value(cx, v, t):
  match gc_storage_type(cx, t):
    case 'i8' | 'i16':
      return lift_flat(cx, CoreValueIter([v]), t)
    case 'i32' | 'i64' | 'f32' | 'f64' | CoreRefType():
      return lift_gc_value(cx, v, t)

### Stream and Future State

class End(Waitable):
  class State(Enum):
    IDLE = 1
    COPYING = 2
    CANCELLING_COPY = 3
    DONE = 4

  t: ValType
  state: State
  other: Optional[End]
  buffer: Optional[Buffer]
  owner: Optional[ComponentInstance]
  index: Optional[int]
  event_code: EventCode

  def __init__(self, t, owner, event_code):
    Waitable.__init__(self)
    self.t = t
    self.state = End.State.IDLE
    self.other = None
    self.buffer = None
    self.owner = owner
    self.index = None
    self.event_code = event_code

  def copy(self, buffer: Buffer, is_read: bool):
    assert(self.buffer is None)
    self.state = End.State.COPYING
    if self.other is None:
      assert(self.has_pending_event())
    elif self.other.buffer is None:
      self.buffer = buffer
    else:
      trap_if(self.owner and self.owner is self.other.owner and not none_or_number_type(self.t))
      if buffer.remain() > 0 and self.other.buffer.remain() > 0:
        n = min(buffer.remain(), self.other.buffer.remain())
        if is_read:
          buffer.write(self.other.buffer.read(n))
        else:
          self.other.buffer.write(buffer.read(n))
        self.notify(buffer.progress)
        self.other.notify(self.other.buffer.progress)
        if self.other.buffer.remain() == 0:
          self.other.buffer = None
      elif buffer.remain() > 0 or (is_read and self.other.buffer.remain() == 0):
        self.other.notify(progress = 0)
        self.other.buffer = None
        self.buffer = buffer
      else:
        self.notify(progress = 0)

  def cancel(self):
    assert(self.state == End.State.COPYING)
    self.state = End.State.CANCELLING_COPY
    if (not self.has_pending_event()
        and (self.other.owner is not None
             or DETERMINISTIC_PROFILE
             or random.randint(0,1))):
      self.notify(progress = 0)

  def forward(src: End, dst: End):
    if src.other is dst or src.other is None or dst.other is None:
      src.drop()
      dst.drop()
    else:
      writable_end = src.other
      readable_end = dst.other
      writable_end.other = readable_end
      readable_end.other = writable_end
      if writable_end.buffer is not None and readable_end.buffer is not None:
        if readable_end.buffer.remain() < writable_end.buffer.remain():
          smaller_end = readable_end
        else:
          smaller_end = writable_end
        smaller_buffer = smaller_end.buffer
        smaller_end.buffer = None
        smaller_end.copy(smaller_buffer)

  def drop(self):
    assert(not self.copying_or_cancelling())
    if self.other is not None:
      assert(self is self.other.other)
      self.other.other = None
      if self.other.state != End.State.DONE and not self.other.has_pending_event():
        self.other.notify(progress = 0)
      self.other = None
    Waitable.drop(self)

  def copying_or_cancelling(self):
    return self.state in { End.State.COPYING, End.State.CANCELLING_COPY }

class CopyResult(IntEnum):
  COMPLETED = 0
  DROPPED = 1
  CANCELLED = 2

class StreamEnd(End):
  def notify(self, progress):
    def stream_event():
      self.buffer = None
      if self.other is None:
        assert(self.state != End.State.DONE)
        result = CopyResult.DROPPED
        self.state = End.State.DONE
      elif self.state == End.State.CANCELLING_COPY:
        result = CopyResult.CANCELLED
        self.state = End.State.IDLE
      else:
        assert(self.state == End.State.COPYING)
        result = CopyResult.COMPLETED
        self.state = End.State.IDLE
      assert(0 <= result < 2**4)
      assert(progress <= Buffer.MAX_LENGTH < 2**28)
      packed_result = result | (progress << 4)
      return (self.event_code, self.index, packed_result)
    Waitable.set_pending_event(self, stream_event)

class FutureEnd(End):
  def notify(self, progress):
    assert(0 <= progress <= 1)
    def future_event():
      if progress == 1:
        assert(self.copying_or_cancelling())
        assert(self.buffer is None)
        self.state = End.State.DONE
        result = CopyResult.COMPLETED
      elif self.other is None:
        assert(self.state != End.State.DONE)
        self.buffer = None
        self.state = End.State.DONE
        result = CopyResult.DROPPED
      else:
        assert(self.state == End.State.CANCELLING_COPY)
        self.buffer = None
        self.state = End.State.IDLE
        result = CopyResult.CANCELLED
      return (self.event_code, self.index, result)
    Waitable.set_pending_event(self, future_event)

class ReadableStreamEnd(StreamEnd):
  def copy(self, dst: WritableBuffer):
    End.copy(self, dst, is_read = True)

class WritableStreamEnd(StreamEnd):
  def copy(self, src: ReadableBuffer):
    End.copy(self, src, is_read = False)

class ReadableFutureEnd(FutureEnd):
  def copy(self, dst: WritableBuffer):
    End.copy(self, dst, is_read = True)

class WritableFutureEnd(FutureEnd):
  def copy(self, src: ReadableBuffer):
    End.copy(self, src, is_read = False)

def new_stream(t: ValType, owner: Optional[ComponentInstance]):
  reader = ReadableStreamEnd(t, owner, EventCode.STREAM_READ)
  writer = WritableStreamEnd(t, owner, EventCode.STREAM_WRITE)
  reader.other = writer
  writer.other = reader
  return (reader, writer)

def new_future(t, owner: Optional[ComponentInstance]):
  reader = ReadableFutureEnd(t, owner, EventCode.FUTURE_READ)
  writer = WritableFutureEnd(t, owner, EventCode.FUTURE_WRITE)
  reader.other = writer
  writer.other = reader
  return (reader, writer)

## Despecialization

def despecialize(t):
  match t:
    case TupleType(ts)       : return RecordType([ FieldType(str(i), t) for i,t in enumerate(ts) ])
    case EnumType(labels)    : return VariantType([ CaseType(l, None) for l in labels ])
    case OptionType(t)       : return VariantType([ CaseType("none", None), CaseType("some", t) ])
    case ResultType(ok, err) : return VariantType([ CaseType("ok", ok), CaseType("error", err) ])
    case MapType(k, v)       : return ListType(despecialize(TupleType([k, v])))
    case UnionType(cases)    : return VariantType(cases)
    case _                   : return t

## Type Predicates

def contains_borrow(t):
  return contains(t, lambda u: isinstance(u, BorrowType))

def contains_async_value(t):
  return contains(t, lambda u: isinstance(u, StreamType | FutureType))

def contains(t, p):
  t = despecialize(t)
  match t:
    case None:
      return False
    case PrimValType() | FlagsType() | OwnType() | BorrowType() | ErrorContextType():
      return p(t)
    case ListType(u) | StreamType(u) | FutureType(u):
      return p(t) or contains(u, p)
    case RecordType(fields):
      return p(t) or any(contains(f.t, p) for f in fields)
    case VariantType(cases):
      return p(t) or any(contains(c.t, p) for c in cases)
    case FuncType():
      return any(contains(u, p) for u in t.param_types() + t.result_type())
    case _:
      assert(False)

def none_or_number_type(t):
  return t is None or isinstance(t, U8Type | U16Type | U32Type | U64Type |
                                    S8Type | S16Type | S32Type | S64Type |
                                    F32Type | F64Type)


## Alignment

def alignment(cx, t):
  match despecialize(t):
    case BoolType()                  : return 1
    case S8Type() | U8Type()         : return 1
    case S16Type() | U16Type()       : return 2
    case S32Type() | U32Type()       : return 4
    case S64Type() | U64Type()       : return 8
    case F32Type()                   : return 4
    case F64Type()                   : return 8
    case CharType()                  : return 4
    case StringType()                : return cx.opts.memory.ptr_size()
    case ErrorContextType()          : return 4
    case ListType(t, l)              : return alignment_list(cx, t, l)
    case RecordType(fields)          : return alignment_record(cx, fields)
    case VariantType(cases)          : return alignment_variant(cx, cases)
    case FlagsType(labels)           : return alignment_flags(labels)
    case OwnType()                   : return 4
    case BorrowType()                : return alignment_borrow(cx, t)
    case StreamType() | FutureType() : return 4

def alignment_list(cx, elem_type, maybe_length):
  if maybe_length is not None:
    return alignment(cx, elem_type)
  else:
    return cx.opts.memory.ptr_size()

def alignment_record(cx, fields):
  a = 1
  for f in fields:
    a = max(a, alignment(cx, f.t))
  return a

def alignment_variant(cx, cases):
  return max(alignment(cx, discriminant_type(cases)), max_case_alignment(cx, cases))

def discriminant_type(cases):
  n = len(cases)
  assert(0 < n < (1 << 32))
  match math.ceil(math.log2(n)/8):
    case 0: return U8Type()
    case 1: return U8Type()
    case 2: return U16Type()
    case 3: return U32Type()

def max_case_alignment(cx, cases):
  a = 1
  for c in cases:
    if c.t is not None:
      a = max(a, alignment(cx, c.t))
  return a

def alignment_flags(labels):
  n = len(labels)
  assert(0 < n <= 32)
  if n <= 8: return 1
  if n <= 16: return 2
  return 4

def alignment_borrow(cx, borrowt):
  if pass_rep_not_handle(cx, borrowt):
    assert(borrowt.rt.rep in ['i32', 'i64'])
    return ptr_size(borrowt.rt.rep)
  else:
    return 4

def pass_rep_not_handle(cx, borrowt):
  return cx.inst is borrowt.rt.impl_inst and cx.direction == 'lower'

## Element Size

def elem_size(cx, t):
  match despecialize(t):
    case BoolType()                  : return 1
    case S8Type() | U8Type()         : return 1
    case S16Type() | U16Type()       : return 2
    case S32Type() | U32Type()       : return 4
    case S64Type() | U64Type()       : return 8
    case F32Type()                   : return 4
    case F64Type()                   : return 8
    case CharType()                  : return 4
    case StringType()                : return 2 * cx.opts.memory.ptr_size()
    case ErrorContextType()          : return 4
    case ListType(t, l)              : return elem_size_list(cx, t, l)
    case RecordType(fields)          : return elem_size_record(cx, fields)
    case VariantType(cases)          : return elem_size_variant(cx, cases)
    case FlagsType(labels)           : return elem_size_flags(labels)
    case OwnType()                   : return 4
    case BorrowType()                : return elem_size_borrow(cx, t)
    case StreamType() | FutureType() : return 4

def elem_size_list(cx, elem_type, maybe_length):
  if maybe_length is not None:
    return maybe_length * elem_size(cx, elem_type)
  else:
    return 2 * cx.opts.memory.ptr_size()

def elem_size_record(cx, fields):
  s = 0
  for f in fields:
    s = align_to(s, alignment(cx, f.t))
    s += elem_size(cx, f.t)
  assert(s > 0)
  return align_to(s, alignment_record(cx, fields))

def align_to(ptr, alignment):
  return math.ceil(ptr / alignment) * alignment

def elem_size_variant(cx, cases):
  s = elem_size(cx, discriminant_type(cases))
  s = align_to(s, max_case_alignment(cx, cases))
  cs = 0
  for c in cases:
    if c.t is not None:
      cs = max(cs, elem_size(cx, c.t))
  s += cs
  return align_to(s, alignment_variant(cx, cases))

def elem_size_flags(labels):
  n = len(labels)
  assert(0 < n <= 32)
  if n <= 8: return 1
  if n <= 16: return 2
  return 4

def elem_size_borrow(cx, borrowt):
  if pass_rep_not_handle(cx, borrowt):
    assert(borrowt.rt.rep in ['i32', 'i64'])
    return ptr_size(borrowt.rt.rep)
  else:
    return 4

## 🛸 GC Types

EXTERNREF = CoreRefType('extern')

def handle_type(cx):
  if cx.opts.gc:
    return EXTERNREF
  else:
    return 'i32'

def gc_storage_type(cx, t):
  match despecialize(t):
    case BoolType() | S8Type() | U8Type()   : return 'i8'
    case S16Type() | U16Type()              : return 'i16'
    case S32Type() | U32Type() | CharType() : return 'i32'
    case F32Type()                          : return 'f32'
    case S64Type() | U64Type()              : return 'i64'
    case F64Type()                          : return 'f64'
    case StringType()                       : return CoreRefType(gc_string_type(cx))
    case ListType(t, l)                     : return CoreRefType(gc_list_type(cx, t))
    case RecordType(fields)                 : return CoreRefType(gc_record_type(cx, fields))
    case VariantType(cases)                 : return gc_variant_type(cx, cases)
    case FlagsType(labels)                  : return gc_packed_int_type(elem_size_flags(labels))
    case BorrowType()                       : return gc_borrow_type(cx, t)
    case OwnType() | StreamType() | FutureType() | ErrorContextType():
      return EXTERNREF

def gc_borrow_type(cx, borrowt):
  if pass_rep_not_handle(cx, borrowt):
    return borrowt.rt.rep
  else:
    return EXTERNREF

def gc_packed_int_type(nbytes):
  match nbytes:
    case 1: return 'i8'
    case 2: return 'i16'
    case 4: return 'i32'
    case 8: return 'i64'

def gc_final_type(comptype):
  return CoreDefType(CoreRecType((CoreSubType(True, (), comptype),)), 0)

GC_UTF8_ARRAY = gc_final_type(CoreArrayType(CoreFieldType('i8')))
GC_LATIN1_ARRAY = gc_final_type(CoreArrayType(CoreFieldType('i8')))
GC_UTF16_ARRAY = gc_final_type(CoreArrayType(CoreFieldType('i16')))

def gc_string_type(cx):
  match cx.opts.string_encoding:
    case 'utf8'         : return GC_UTF8_ARRAY
    case 'utf16'        : return GC_UTF16_ARRAY
    case 'latin1+utf16' : return 'array'

def gc_list_type(cx, elem_type):
  return gc_final_type(CoreArrayType(CoreFieldType(gc_storage_type(cx, elem_type))))

def gc_record_type(cx, fields):
  return gc_final_type(CoreStructType(tuple(CoreFieldType(gc_storage_type(cx, f.t)) for f in fields)))

def gc_variant_type(cx, cases):
  if has_payload(cases):
    return CoreRefType(gc_variant_base_type(cx, cases))
  else:
    return gc_storage_type(cx, discriminant_type(cases))

def has_payload(cases):
  return any(c.t is not None for c in cases)

def gc_variant_rec_type(cx, cases):
  discriminant = CoreFieldType(gc_storage_type(cx, discriminant_type(cases)))
  base = CoreSubType(False, (), CoreStructType((discriminant,)))
  case_types = []
  for c in cases:
    fields = (discriminant,)
    if c.t is not None:
      fields += (CoreFieldType(gc_storage_type(cx, c.t)),)
    case_types.append(CoreSubType(True, (CoreRecIdx(0),), CoreStructType(fields)))
  return CoreRecType((base, *case_types))

def gc_variant_base_type(cx, cases):
  return CoreDefType(gc_variant_rec_type(cx, cases), 0)

def gc_variant_case_type(cx, cases, case_index):
  return CoreDefType(gc_variant_rec_type(cx, cases), 1 + case_index)

def nullable_type(t):
  match t:
    case CoreRefType(heap_type, _)                    : return CoreRefType(heap_type, nullable = True)
    case 'i8' | 'i16' | 'i32' | 'i64' | 'f32' | 'f64' : return t

def unpacked_type(t):
  match t:
    case 'i8' | 'i16'                                  : return 'i32'
    case 'i32' | 'i64' | 'f32' | 'f64' | CoreRefType() : return t

def gc_async_results_type(cx, t):
  field = CoreFieldType(nullable_type(gc_storage_type(cx, t)), mutable = True)
  return gc_final_type(CoreStructType((field,)))

## Loading

def load(cx, ptr, t):
  assert(ptr == align_to(ptr, alignment(cx, t)))
  assert(ptr + elem_size(cx, t) <= len(cx.opts.memory))
  match despecialize(t):
    case BoolType()         : return convert_int_to_bool(load_int(cx, ptr, 1))
    case U8Type()           : return load_int(cx, ptr, 1)
    case U16Type()          : return load_int(cx, ptr, 2)
    case U32Type()          : return load_int(cx, ptr, 4)
    case U64Type()          : return load_int(cx, ptr, 8)
    case S8Type()           : return load_int(cx, ptr, 1, signed = True)
    case S16Type()          : return load_int(cx, ptr, 2, signed = True)
    case S32Type()          : return load_int(cx, ptr, 4, signed = True)
    case S64Type()          : return load_int(cx, ptr, 8, signed = True)
    case F32Type()          : return decode_i32_as_float(load_int(cx, ptr, 4))
    case F64Type()          : return decode_i64_as_float(load_int(cx, ptr, 8))
    case CharType()         : return convert_i32_to_char(cx, load_int(cx, ptr, 4))
    case StringType()       : return load_string(cx, ptr)
    case ErrorContextType() : return lift_error_context(cx, load_int(cx, ptr, 4))
    case ListType(t, l)     : return load_list(cx, ptr, t, l)
    case RecordType(fields) : return load_record(cx, ptr, fields)
    case VariantType(cases) : return load_variant(cx, ptr, cases)
    case FlagsType(labels)  : return load_flags(cx, ptr, labels)
    case OwnType()          : return lift_own(cx, load_int(cx, ptr, 4), t)
    case BorrowType()       : return lift_borrow(cx, load_int(cx, ptr, 4), t)
    case StreamType(t)      : return lift_stream(cx, load_int(cx, ptr, 4), t)
    case FutureType(t)      : return lift_future(cx, load_int(cx, ptr, 4), t)

def load_int(cx, ptr, nbytes, signed = False):
  return int.from_bytes(cx.opts.memory[ptr : ptr+nbytes], 'little', signed = signed)

def convert_int_to_bool(i):
  assert(i >= 0)
  return bool(i)

DETERMINISTIC_PROFILE = False # or True
CANONICAL_FLOAT32_NAN = 0x7fc00000
CANONICAL_FLOAT64_NAN = 0x7ff8000000000000

def canonicalize_nan32(f):
  if math.isnan(f):
    f = core_f32_reinterpret_i32(CANONICAL_FLOAT32_NAN)
    assert(math.isnan(f))
  return f

def canonicalize_nan64(f):
  if math.isnan(f):
    f = core_f64_reinterpret_i64(CANONICAL_FLOAT64_NAN)
    assert(math.isnan(f))
  return f

def decode_i32_as_float(i):
  return canonicalize_nan32(core_f32_reinterpret_i32(i))

def decode_i64_as_float(i):
  return canonicalize_nan64(core_f64_reinterpret_i64(i))

def core_f32_reinterpret_i32(i):
  return struct.unpack('<f', struct.pack('<I', i))[0] # f32.reinterpret_i32

def core_f64_reinterpret_i64(i):
  return struct.unpack('<d', struct.pack('<Q', i))[0] # f64.reinterpret_i64

def convert_i32_to_char(cx, i):
  assert(i >= 0)
  trap_if(i >= 0x110000)
  trap_if(0xD800 <= i <= 0xDFFF)
  return chr(i)

class StringHint(Enum):
  UTF8 = 0
  UTF16 = 1
  DYNAMIC_LATIN1 = 2
  DYNAMIC_UTF16 = 3

String = tuple[str, StringHint, int]

def load_string(cx, ptr) -> String:
  ptr_size = cx.opts.memory.ptr_size()
  begin = load_int(cx, ptr, ptr_size)
  tagged_code_units = load_int(cx, ptr + ptr_size, ptr_size)
  return load_string_from_range(cx, begin, tagged_code_units)

def utf16_tag(cx):
  return 1 << (cx.opts.memory.ptr_size() * 8 - 1)

REALLOC_I32_MAX = 2**32 - 1
MAX_STRING_BYTE_LENGTH = (1 << 28) - 1
assert(REALLOC_I32_MAX > 2 * MAX_STRING_BYTE_LENGTH)

def load_string_from_range(cx, ptr, tagged_code_units) -> String:
  tag = utf16_tag(cx)
  match cx.opts.string_encoding:
    case 'utf8':
      alignment = 1
      code_units = tagged_code_units
      byte_length = code_units
      encoding = 'utf-8'
      hint = StringHint.UTF8
    case 'utf16':
      alignment = 2
      code_units = tagged_code_units
      byte_length = 2 * code_units
      encoding = 'utf-16-le'
      hint = StringHint.UTF16
    case 'latin1+utf16':
      alignment = 2
      if bool(tagged_code_units & tag):
        code_units = tagged_code_units ^ tag
        byte_length = 2 * code_units
        encoding = 'utf-16-le'
        hint = StringHint.DYNAMIC_UTF16
      else:
        code_units = tagged_code_units
        byte_length = code_units
        encoding = 'latin-1'
        hint = StringHint.DYNAMIC_LATIN1

  trap_if(byte_length > MAX_STRING_BYTE_LENGTH)
  trap_if(ptr != align_to(ptr, alignment))
  trap_if(ptr + byte_length > len(cx.opts.memory))
  try:
    s = cx.opts.memory[ptr : ptr+byte_length].decode(encoding)
  except UnicodeError:
    trap()

  return (s, hint, code_units)

def lift_error_context(cx, i):
  errctx = cx.inst.handles.get(i)
  trap_if(not isinstance(errctx, ErrorContext))
  return errctx

MAX_LIST_BYTE_LENGTH = (1 << 28) - 1
assert(REALLOC_I32_MAX > 2 * MAX_LIST_BYTE_LENGTH)

def load_list(cx, ptr, elem_type, maybe_length):
  if maybe_length is not None:
    return load_list_from_valid_range(cx, ptr, maybe_length, elem_type)
  ptr_size = cx.opts.memory.ptr_size()
  begin = load_int(cx, ptr, ptr_size)
  length = load_int(cx, ptr + ptr_size, ptr_size)
  return load_list_from_range(cx, begin, length, elem_type)

def load_list_from_range(cx, ptr, length, elem_type):
  trap_if(length * elem_size(cx, elem_type) > MAX_LIST_BYTE_LENGTH)
  trap_if(ptr != align_to(ptr, alignment(cx, elem_type)))
  trap_if(ptr + length * elem_size(cx, elem_type) > len(cx.opts.memory))
  return load_list_from_valid_range(cx, ptr, length, elem_type)

def load_list_from_valid_range(cx, ptr, length, elem_type):
  a = []
  for i in range(length):
    a.append(load(cx, ptr + i * elem_size(cx, elem_type), elem_type))
  return a

def load_record(cx, ptr, fields):
  record = {}
  for field in fields:
    ptr = align_to(ptr, alignment(cx, field.t))
    record[field.label] = load(cx, ptr, field.t)
    ptr += elem_size(cx, field.t)
  return record

def load_variant(cx, ptr, cases):
  disc_size = elem_size(cx, discriminant_type(cases))
  case_index = load_int(cx, ptr, disc_size)
  ptr += disc_size
  trap_if(case_index >= len(cases))
  c = cases[case_index]
  ptr = align_to(ptr, max_case_alignment(cx, cases))
  if c.t is None:
    return { c.label: None }
  return { c.label: load(cx, ptr, c.t) }

def load_flags(cx, ptr, labels):
  i = load_int(cx, ptr, elem_size_flags(labels))
  return unpack_flags_from_int(i, labels)

def unpack_flags_from_int(i, labels):
  record = {}
  for l in labels:
    record[l] = bool(i & 1)
    i >>= 1
  return record

def lift_own(cx, i, ownt):
  h = cx.inst.handles.remove(i)
  trap_if(not isinstance(h, ResourceHandle))
  trap_if(h.rt is not ownt.rt)
  trap_if(h.num_lends != 0)
  trap_if(not h.own)
  return h.rep_val

def lift_borrow(cx, i, borrowt):
  assert(isinstance(cx.borrow_scope, Subtask))
  h = cx.inst.handles.get(i)
  trap_if(not isinstance(h, ResourceHandle))
  trap_if(h.rt is not borrowt.rt)
  cx.borrow_scope.add_lender(h)
  return h.rep_val

def lift_stream(cx, i, t):
  return lift_async_value(ReadableStreamEnd, cx, i, t)

def lift_future(cx, i, t):
  return lift_async_value(ReadableFutureEnd, cx, i, t)

def lift_async_value(ReadableEndT, cx, i, t):
  assert(not contains_borrow(t))
  end = cx.inst.handles.remove(i)
  trap_if(not isinstance(end, ReadableEndT))
  trap_if(end.t != t)
  trap_if(end.state != End.State.IDLE)
  trap_if(end.in_waitable_set())
  assert(end.owner is cx.inst and end.index == i)
  end.owner = None
  end.index = None
  return end

## Storing

def store(cx, v, t, ptr):
  assert(ptr == align_to(ptr, alignment(cx, t)))
  assert(ptr + elem_size(cx, t) <= len(cx.opts.memory))
  match despecialize(t):
    case BoolType()         : store_int(cx, int(bool(v)), ptr, 1)
    case U8Type()           : store_int(cx, v, ptr, 1)
    case U16Type()          : store_int(cx, v, ptr, 2)
    case U32Type()          : store_int(cx, v, ptr, 4)
    case U64Type()          : store_int(cx, v, ptr, 8)
    case S8Type()           : store_int(cx, v, ptr, 1, signed = True)
    case S16Type()          : store_int(cx, v, ptr, 2, signed = True)
    case S32Type()          : store_int(cx, v, ptr, 4, signed = True)
    case S64Type()          : store_int(cx, v, ptr, 8, signed = True)
    case F32Type()          : store_int(cx, encode_float_as_i32(v), ptr, 4)
    case F64Type()          : store_int(cx, encode_float_as_i64(v), ptr, 8)
    case CharType()         : store_int(cx, char_to_i32(v), ptr, 4)
    case StringType()       : store_string(cx, v, ptr)
    case ErrorContextType() : store_int(cx, lower_error_context(cx, v), ptr, 4)
    case ListType(t, l)     : store_list(cx, v, ptr, t, l)
    case RecordType(fields) : store_record(cx, v, ptr, fields)
    case VariantType(cases) : store_variant(cx, v, ptr, cases)
    case FlagsType(labels)  : store_flags(cx, v, ptr, labels)
    case OwnType()          : store_own(cx, v, ptr, t)
    case BorrowType()       : store_borrow(cx, v, ptr, t)
    case StreamType(t)      : store_int(cx, lower_stream(cx, v, t), ptr, 4)
    case FutureType(t)      : store_int(cx, lower_future(cx, v, t), ptr, 4)

def store_int(cx, v, ptr, nbytes, signed = False):
  cx.opts.memory[ptr : ptr+nbytes] = int.to_bytes(v, nbytes, 'little', signed = signed)

def maybe_scramble_nan32(f):
  if math.isnan(f):
    if DETERMINISTIC_PROFILE:
      f = core_f32_reinterpret_i32(CANONICAL_FLOAT32_NAN)
    else:
      f = core_f32_reinterpret_i32(random_nan_bits(32, 8))
    assert(math.isnan(f))
  return f

def maybe_scramble_nan64(f):
  if math.isnan(f):
    if DETERMINISTIC_PROFILE:
      f = core_f64_reinterpret_i64(CANONICAL_FLOAT64_NAN)
    else:
      f = core_f64_reinterpret_i64(random_nan_bits(64, 11))
    assert(math.isnan(f))
  return f

def random_nan_bits(total_bits, exponent_bits):
  fraction_bits = total_bits - exponent_bits - 1
  bits = random.getrandbits(total_bits)
  bits |= ((1 << exponent_bits) - 1) << fraction_bits
  bits |= 1 << random.randrange(fraction_bits - 1)
  return bits

def encode_float_as_i32(f):
  return core_i32_reinterpret_f32(maybe_scramble_nan32(f))

def encode_float_as_i64(f):
  return core_i64_reinterpret_f64(maybe_scramble_nan64(f))

def core_i32_reinterpret_f32(f):
  return struct.unpack('<I', struct.pack('<f', f))[0] # i32.reinterpret_f32

def core_i64_reinterpret_f64(f):
  return struct.unpack('<Q', struct.pack('<d', f))[0] # i64.reinterpret_f64

def char_to_i32(c):
  i = ord(c)
  assert(0 <= i <= 0xD7FF or 0xE000 <= i <= 0x10FFFF)
  return i

def store_string(cx, v: String, ptr):
  begin, tagged_code_units = store_string_into_range(cx, v)
  ptr_size = cx.opts.memory.ptr_size()
  store_int(cx, begin, ptr, ptr_size)
  store_int(cx, tagged_code_units, ptr + ptr_size, ptr_size)

def store_string_into_range(cx, v: String):
  src, src_hint, src_code_units = v
  match cx.opts.string_encoding:
    case 'utf8':
      match src_hint:
        case StringHint.UTF8           : return store_string_copy(cx, src, src_code_units, 1, 1, 'utf-8')
        case StringHint.UTF16          : return store_utf16_to_utf8(cx, src, src_code_units)
        case StringHint.DYNAMIC_LATIN1 : return store_latin1_to_utf8(cx, src, src_code_units)
        case StringHint.DYNAMIC_UTF16  : return store_utf16_to_utf8(cx, src, src_code_units)
    case 'utf16':
      match src_hint:
        case StringHint.UTF8           : return store_utf8_to_utf16(cx, src, src_code_units)
        case StringHint.UTF16          : return store_string_copy(cx, src, src_code_units, 2, 2, 'utf-16-le')
        case StringHint.DYNAMIC_LATIN1 : return store_string_copy(cx, src, src_code_units, 2, 2, 'utf-16-le')
        case StringHint.DYNAMIC_UTF16  : return store_string_copy(cx, src, src_code_units, 2, 2, 'utf-16-le')
    case 'latin1+utf16':
      match src_hint:
        case StringHint.UTF8           : return store_string_to_latin1_or_utf16(cx, src, src_code_units)
        case StringHint.UTF16          : return store_string_to_latin1_or_utf16(cx, src, src_code_units)
        case StringHint.DYNAMIC_LATIN1 : return store_string_copy(cx, src, src_code_units, 1, 2, 'latin-1')
        case StringHint.DYNAMIC_UTF16  : return store_probably_utf16_to_latin1_or_utf16(cx, src, src_code_units)

def store_string_copy(cx, src, src_code_units, dst_code_unit_size, dst_alignment, dst_encoding):
  dst_byte_length = dst_code_unit_size * src_code_units
  assert(dst_byte_length <= REALLOC_I32_MAX)
  ptr = cx.allocate(dst_alignment, dst_byte_length)
  encoded = src.encode(dst_encoding)
  assert(dst_byte_length == len(encoded))
  cx.opts.memory[ptr : ptr+len(encoded)] = encoded
  return (ptr, src_code_units)

def store_utf16_to_utf8(cx, src, src_code_units):
  worst_case_size = src_code_units * 3
  return store_string_to_utf8(cx, src, src_code_units, worst_case_size)

def store_latin1_to_utf8(cx, src, src_code_units):
  worst_case_size = src_code_units * 2
  return store_string_to_utf8(cx, src, src_code_units, worst_case_size)

def store_string_to_utf8(cx, src, src_code_units, worst_case_size):
  assert(src_code_units <= REALLOC_I32_MAX)
  ptr = cx.allocate(1, src_code_units)
  for i,code_point in enumerate(src):
    if ord(code_point) < 2**7:
      cx.opts.memory[ptr + i] = ord(code_point)
    else:
      assert(worst_case_size <= REALLOC_I32_MAX)
      ptr = cx.reallocate(ptr, src_code_units, 1, worst_case_size)
      encoded = src.encode('utf-8')
      cx.opts.memory[ptr+i : ptr+len(encoded)] = encoded[i : ]
      if worst_case_size > len(encoded):
        ptr = cx.reallocate(ptr, worst_case_size, 1, len(encoded))
      return (ptr, len(encoded))
  return (ptr, src_code_units)

def store_utf8_to_utf16(cx, src, src_code_units):
  worst_case_size = 2 * src_code_units
  assert(worst_case_size <= REALLOC_I32_MAX)
  ptr = cx.allocate(2, worst_case_size)
  encoded = src.encode('utf-16-le')
  cx.opts.memory[ptr : ptr+len(encoded)] = encoded
  if len(encoded) < worst_case_size:
    ptr = cx.reallocate(ptr, worst_case_size, 2, len(encoded))
  code_units = int(len(encoded) / 2)
  return (ptr, code_units)

def store_string_to_latin1_or_utf16(cx, src, src_code_units):
  assert(src_code_units <= REALLOC_I32_MAX)
  ptr = cx.allocate(2, src_code_units)
  dst_byte_length = 0
  for usv in src:
    if ord(usv) < (1 << 8):
      cx.opts.memory[ptr + dst_byte_length] = ord(usv)
      dst_byte_length += 1
    else:
      worst_case_size = 2 * src_code_units
      assert(worst_case_size <= REALLOC_I32_MAX)
      ptr = cx.reallocate(ptr, src_code_units, 2, worst_case_size)
      for j in range(dst_byte_length-1, -1, -1):
        cx.opts.memory[ptr + 2*j] = cx.opts.memory[ptr + j]
        cx.opts.memory[ptr + 2*j + 1] = 0
      encoded = src.encode('utf-16-le')
      cx.opts.memory[ptr+2*dst_byte_length : ptr+len(encoded)] = encoded[2*dst_byte_length : ]
      if worst_case_size > len(encoded):
        ptr = cx.reallocate(ptr, worst_case_size, 2, len(encoded))
      tagged_code_units = int(len(encoded) / 2) | utf16_tag(cx)
      return (ptr, tagged_code_units)
  if dst_byte_length < src_code_units:
    ptr = cx.reallocate(ptr, src_code_units, 2, dst_byte_length)
  return (ptr, dst_byte_length)

def store_probably_utf16_to_latin1_or_utf16(cx, src, src_code_units):
  src_byte_length = 2 * src_code_units
  assert(src_byte_length <= REALLOC_I32_MAX)
  ptr = cx.allocate(2, src_byte_length)
  encoded = src.encode('utf-16-le')
  cx.opts.memory[ptr : ptr+len(encoded)] = encoded
  if any(ord(c) >= (1 << 8) for c in src):
    tagged_code_units = int(len(encoded) / 2) | utf16_tag(cx)
    return (ptr, tagged_code_units)
  latin1_size = int(len(encoded) / 2)
  for i in range(latin1_size):
    cx.opts.memory[ptr + i] = cx.opts.memory[ptr + 2*i]
  ptr = cx.reallocate(ptr, src_byte_length, 2, latin1_size)
  return (ptr, latin1_size)

def lower_error_context(cx, v):
  return cx.inst.handles.add(v)

def store_list(cx, v, ptr, elem_type, maybe_length):
  if maybe_length is not None:
    assert(maybe_length == len(v))
    store_list_into_valid_range(cx, v, ptr, elem_type)
    return
  begin, length = store_list_into_range(cx, v, elem_type)
  ptr_size = cx.opts.memory.ptr_size()
  store_int(cx, begin, ptr, ptr_size)
  store_int(cx, length, ptr + ptr_size, ptr_size)

def store_list_into_range(cx, v, elem_type):
  byte_length = len(v) * elem_size(cx, elem_type)
  assert(byte_length <= REALLOC_I32_MAX)
  ptr = cx.allocate(alignment(cx, elem_type), byte_length)
  store_list_into_valid_range(cx, v, ptr, elem_type)
  return (ptr, len(v))

def store_list_into_valid_range(cx, v, ptr, elem_type):
  for i,e in enumerate(v):
    store(cx, e, elem_type, ptr + i * elem_size(cx, elem_type))

def store_record(cx, v, ptr, fields):
  for f in fields:
    ptr = align_to(ptr, alignment(cx, f.t))
    store(cx, v[f.label], f.t, ptr)
    ptr += elem_size(cx, f.t)

def store_variant(cx, v, ptr, cases):
  case_index, case_value = match_case(v, cases)
  disc_size = elem_size(cx, discriminant_type(cases))
  store_int(cx, case_index, ptr, disc_size)
  ptr += disc_size
  ptr = align_to(ptr, max_case_alignment(cx, cases))
  c = cases[case_index]
  if c.t is not None:
    store(cx, case_value, c.t, ptr)

def match_case(v, cases):
  [label] = v.keys()
  [index] = [i for i,c in enumerate(cases) if c.label == label]
  [value] = v.values()
  return (index, value)

def store_flags(cx, v, ptr, labels):
  i = pack_flags_into_int(v, labels)
  store_int(cx, i, ptr, elem_size_flags(labels))

def pack_flags_into_int(v, labels):
  i = 0
  shift = 0
  for l in labels:
    i |= (int(bool(v[l])) << shift)
    shift += 1
  return i

def store_own(cx, rep_val, ptr, ownt):
  store_int(cx, add_own(cx, rep_val, ownt), ptr, 4)

def add_own(cx, rep_val, ownt):
  h = ResourceHandle(ownt.rt, rep_val, own = True)
  return cx.inst.handles.add(h)

def store_borrow(cx, rep_val, ptr, borrowt):
  if pass_rep_not_handle(cx, borrowt):
    store_int(cx, rep_val, ptr, ptr_size(borrowt.rt.rep))
  else:
    store_int(cx, add_borrow(cx, rep_val, borrowt), ptr, 4)

def add_borrow(cx, rep_val, borrowt):
  assert(isinstance(cx.borrow_scope, Task))
  h = ResourceHandle(borrowt.rt, rep_val, own = False, borrow_scope = cx.borrow_scope)
  h.borrow_scope.num_borrows += 1
  return cx.inst.handles.add(h)

def lower_stream(cx, end, t):
  return lower_async_value(ReadableStreamEnd, cx, end, t)

def lower_future(cx, end, t):
  return lower_async_value(ReadableFutureEnd, cx, end, t)

def lower_async_value(ReadableEndT, cx, end, t):
  assert(not contains_borrow(t))
  assert(isinstance(end, ReadableEndT))
  assert(end.t == t)
  assert(end.state == End.State.IDLE)
  end.owner = cx.inst
  end.index = cx.inst.handles.add(end)
  return end.index

## Flattening

MAX_FLAT_PARAMS = 16
MAX_FLAT_ASYNC_PARAMS = 4
MAX_FLAT_RESULTS = 1
MAX_FLAT_GC_RESULTS = 16

def flatten_functype(cx, ft):
  flat_params = flatten_types(cx.reverse_direction(), ft.param_types())
  flat_results = flatten_types(cx, ft.result_type())
  if cx.opts.gc:
    if not cx.opts.async_:
      if len(flat_params) > MAX_FLAT_PARAMS:
        flat_params = [gc_storage_type(cx.reverse_direction(), TupleType(ft.param_types()))]
      if len(flat_results) > MAX_FLAT_GC_RESULTS:
        [result_type] = ft.result_type()
        flat_results = [gc_storage_type(cx, result_type)]
    else:
      match cx.direction:
        case 'lift':
          if len(flat_params) > MAX_FLAT_PARAMS:
            flat_params = [gc_storage_type(cx.reverse_direction(), TupleType(ft.param_types()))]
          if cx.opts.callback:
            flat_results = ['i32', nullable_type(EXTERNREF)]
          else:
            flat_results = []
        case 'lower':
          if len(flat_params) > MAX_FLAT_ASYNC_PARAMS:
            flat_params = [gc_storage_type(cx.reverse_direction(), TupleType(ft.param_types()))]
          if len(flat_results) > 0:
            [result_type] = ft.result_type()
            flat_params += [CoreRefType(gc_async_results_type(cx, result_type))]
          flat_results = ['i32', nullable_type(EXTERNREF)]
    return CoreFuncType(flat_params, flat_results)
  else:
    if not cx.opts.async_:
      if len(flat_params) > MAX_FLAT_PARAMS:
        flat_params = [cx.opts.memory.ptr_type()]
      if len(flat_results) > MAX_FLAT_RESULTS:
        match cx.direction:
          case 'lift':
            flat_results = [cx.opts.memory.ptr_type()]
          case 'lower':
            flat_params += [cx.opts.memory.ptr_type()]
            flat_results = []
      return CoreFuncType(flat_params, flat_results)
    else:
      match cx.direction:
        case 'lift':
          if len(flat_params) > MAX_FLAT_PARAMS:
            flat_params = [cx.opts.memory.ptr_type()]
          if cx.opts.callback:
            flat_results = ['i32']
          else:
            flat_results = []
        case 'lower':
          if len(flat_params) > MAX_FLAT_ASYNC_PARAMS:
            flat_params = [cx.opts.memory.ptr_type()]
          if len(flat_results) > 0:
            flat_params += [cx.opts.memory.ptr_type()]
          flat_results = ['i32']
      return CoreFuncType(flat_params, flat_results)

def flatten_types(cx, ts):
  return [ft for t in ts for ft in flatten_type(cx, t)]

def flatten_type(cx, t):
  match despecialize(t):
    case BoolType()                       : return ['i32']
    case U8Type() | U16Type() | U32Type() : return ['i32']
    case S8Type() | S16Type() | S32Type() : return ['i32']
    case S64Type() | U64Type()            : return ['i64']
    case F32Type()                        : return ['f32']
    case F64Type()                        : return ['f64']
    case CharType()                       : return ['i32']
    case StringType()                     : return flatten_string(cx)
    case ErrorContextType()               : return [handle_type(cx)]
    case ListType(t, l)                   : return flatten_list(cx, t, l)
    case RecordType(fields)               : return flatten_record(cx, fields)
    case VariantType(cases)               : return flatten_variant(cx, cases)
    case FlagsType(labels)                : return ['i32']
    case OwnType()                        : return [handle_type(cx)]
    case BorrowType()                     : return flatten_borrow(cx, t)
    case StreamType() | FutureType()      : return [handle_type(cx)]

def flatten_string(cx):
  if cx.opts.gc:
    return [CoreRefType(gc_string_type(cx))]
  else:
    return 2 * [cx.opts.memory.ptr_type()]

def flatten_list(cx, elem_type, maybe_length):
  if cx.opts.gc:
    return [CoreRefType(gc_list_type(cx, elem_type))]
  else:
    if maybe_length is not None:
      return flatten_type(cx, elem_type) * maybe_length
    return 2 * [cx.opts.memory.ptr_type()]

def flatten_record(cx, fields):
  flat = []
  for f in fields:
    flat += flatten_type(cx, f.t)
  return flat

def flatten_variant(cx, cases):
  if cx.opts.gc and has_payload(cases):
    return [CoreRefType(gc_variant_base_type(cx, cases))]
  else:
    flat = []
    for c in cases:
      if c.t is not None:
        for i,ft in enumerate(flatten_type(cx, c.t)):
          if i < len(flat):
            flat[i] = join(flat[i], ft)
          else:
            flat.append(ft)
    return flatten_type(cx, discriminant_type(cases)) + flat

def join(a, b):
  if a == b: return a
  if (a == 'i32' and b == 'f32') or (a == 'f32' and b == 'i32'): return 'i32'
  return 'i64'

def flatten_borrow(cx, borrowt):
  if pass_rep_not_handle(cx, borrowt):
    assert(cx.opts.gc or borrowt.rt.rep in ['i32', 'i64'])
    return [borrowt.rt.rep]
  else:
    return [handle_type(cx)]

## Flat Lifting

class CoreValueIter:
  values: list[int|float]
  i: int

  def __init__(self, vs):
    self.values = vs
    self.i = 0

  def next(self, t):
    v = self.values[self.i]
    self.i += 1
    match t:
      case 'i32': assert(isinstance(v, int) and 0 <= v < 2**32)
      case 'i64': assert(isinstance(v, int) and 0 <= v < 2**64)
      case 'f32': assert(isinstance(v, (int,float)))
      case 'f64': assert(isinstance(v, (int,float)))
      case CoreRefType(): assert(ref_test(v, t))
      case _    : assert(False)
    return v

def lift_flat(cx, vi, t):
  match despecialize(t):
    case BoolType()         : return convert_int_to_bool(vi.next('i32'))
    case U8Type()           : return lift_flat_unsigned(vi, 32, 8)
    case U16Type()          : return lift_flat_unsigned(vi, 32, 16)
    case U32Type()          : return lift_flat_unsigned(vi, 32, 32)
    case U64Type()          : return lift_flat_unsigned(vi, 64, 64)
    case S8Type()           : return lift_flat_signed(vi, 32, 8)
    case S16Type()          : return lift_flat_signed(vi, 32, 16)
    case S32Type()          : return lift_flat_signed(vi, 32, 32)
    case S64Type()          : return lift_flat_signed(vi, 64, 64)
    case F32Type()          : return canonicalize_nan32(vi.next('f32'))
    case F64Type()          : return canonicalize_nan64(vi.next('f64'))
    case CharType()         : return convert_i32_to_char(cx, vi.next('i32'))
    case StringType()       : return lift_flat_string(cx, vi)
    case ErrorContextType() : return lift_error_context(cx, lift_flat_handle(cx, vi))
    case ListType(t, l)     : return lift_flat_list(cx, vi, t, l)
    case RecordType(fields) : return lift_flat_record(cx, vi, fields)
    case VariantType(cases) : return lift_flat_variant(cx, vi, cases)
    case FlagsType(labels)  : return lift_flat_flags(vi, labels)
    case OwnType()          : return lift_own(cx, lift_flat_handle(cx, vi), t)
    case BorrowType()       : return lift_borrow(cx, lift_flat_handle(cx, vi), t)
    case StreamType(t)      : return lift_stream(cx, lift_flat_handle(cx, vi), t)
    case FutureType(t)      : return lift_future(cx, lift_flat_handle(cx, vi), t)

def lift_flat_unsigned(vi, core_width, t_width):
  i = vi.next('i' + str(core_width))
  assert(0 <= i < (1 << core_width))
  return i % (1 << t_width)

def lift_flat_signed(vi, core_width, t_width):
  i = vi.next('i' + str(core_width))
  assert(0 <= i < (1 << core_width))
  return lift_signed(i % (1 << t_width), t_width)

def lift_signed(i, width):
  assert(0 <= i < (1 << width))
  if i >= (1 << (width - 1)):
    return i - (1 << width)
  return i

def lift_flat_string(cx, vi):
  if cx.opts.gc:
    return lift_gc_string(cx, vi.next(CoreRefType(gc_string_type(cx))))
  else:
    ptr = vi.next(cx.opts.memory.ptr_type())
    packed_length = vi.next(cx.opts.memory.ptr_type())
    return load_string_from_range(cx, ptr, packed_length)

def lift_flat_list(cx, vi, elem_type, maybe_length):
  if cx.opts.gc:
    return lift_gc_list(cx, vi.next(CoreRefType(gc_list_type(cx, elem_type))), elem_type, maybe_length)
  else:
    if maybe_length is not None:
      a = []
      for i in range(maybe_length):
        a.append(lift_flat(cx, vi, elem_type))
      return a
    ptr = vi.next(cx.opts.memory.ptr_type())
    length = vi.next(cx.opts.memory.ptr_type())
    return load_list_from_range(cx, ptr, length, elem_type)

def lift_gc_string(cx, arr) -> String:
  match cx.opts.string_encoding:
    case 'utf8':
      code_unit_size = 1
      encoding = 'utf-8'
      hint = StringHint.UTF8
    case 'utf16':
      code_unit_size = 2
      encoding = 'utf-16-le'
      hint = StringHint.UTF16
    case 'latin1+utf16':
      if ref_test(arr, CoreRefType(GC_LATIN1_ARRAY)):
        code_unit_size = 1
        encoding = 'latin-1'
        hint = StringHint.DYNAMIC_LATIN1
      else:
        trap_if(not ref_test(arr, CoreRefType(GC_UTF16_ARRAY)))
        code_unit_size = 2
        encoding = 'utf-16-le'
        hint = StringHint.DYNAMIC_UTF16

  code_units = array_len(arr)
  trap_if(code_units * code_unit_size > MAX_STRING_BYTE_LENGTH)
  encoded = b''.join(int.to_bytes(array_get(arr, i), code_unit_size, 'little') for i in range(code_units))
  try:
    s = encoded.decode(encoding)
  except UnicodeError:
    trap()

  return (s, hint, code_units)

def lift_gc_list(cx, arr, elem_type, maybe_length):
  length = array_len(arr)
  if maybe_length is not None:
    trap_if(length != maybe_length)
  elif not isinstance(gc_storage_type(cx, elem_type), CoreRefType):
    trap_if(length * elem_size(cx, elem_type) > MAX_LIST_BYTE_LENGTH)
  else:
    # TODO FITZGEN: How do we want to impose `MAX_LIST_BYTE_LENGTH` on arrays of
    # references? Do we want to even impose any limit in this case?
    pass
  a = []
  for i in range(length):
    a.append(lift_gc_value(cx, array_get(arr, i), elem_type))
  return a

def lift_flat_record(cx, vi, fields):
  record = {}
  for f in fields:
    record[f.label] = lift_flat(cx, vi, f.t)
  return record

def lift_flat_variant(cx, vi, cases):
  if cx.opts.gc and has_payload(cases):
    return lift_gc_variant(cx, vi.next(CoreRefType(gc_variant_base_type(cx, cases))), cases)
  else:
    flat_types = flatten_variant(cx, cases)
    assert(flat_types.pop(0) == 'i32')
    case_index = vi.next('i32')
    trap_if(case_index >= len(cases))
    class CoerceValueIter:
      def next(self, want):
        have = flat_types.pop(0)
        x = vi.next(have)
        match (have, want):
          case ('i32', 'f32') : return decode_i32_as_float(x)
          case ('i64', 'i32') : return wrap_i64_to_i32(x)
          case ('i64', 'f32') : return decode_i32_as_float(wrap_i64_to_i32(x))
          case ('i64', 'f64') : return decode_i64_as_float(x)
          case _              : assert(have == want); return x
    c = cases[case_index]
    if c.t is None:
      v = None
    else:
      v = lift_flat(cx, CoerceValueIter(), c.t)
    for have in flat_types:
      _ = vi.next(have)
    return { c.label: v }

def wrap_i64_to_i32(i):
  assert(0 <= i < (1 << 64))
  return i % (1 << 32)

def lift_gc_variant(cx, v, cases):
  if has_payload(cases):
    case_index = struct_get(v, 0)
    trap_if(case_index >= len(cases))
    trap_if(not ref_test(v, CoreRefType(gc_variant_case_type(cx, cases, case_index))))
    c = cases[case_index]
    if c.t is None:
      return { c.label: None }
    return { c.label: lift_gc_value(cx, struct_get(v, 1), c.t) }
  else:
    trap_if(v >= len(cases))
    return { cases[v].label: None }

def lift_flat_flags(vi, labels):
  assert(0 < len(labels) <= 32)
  i = vi.next('i32')
  return unpack_flags_from_int(i, labels)

class HandleRef:
  index: int

  def __init__(self, inst, index):
    inst.handles.set_handle_ref(index, self)
    self.index = index

def lift_flat_handle(cx, vi):
  v = vi.next(handle_type(cx))
  if cx.opts.gc:
    return unbox_handle(cx.inst, v)
  else:
    return v

def unbox_handle(inst, r):
  trap_if(not isinstance(r, HandleRef))
  trap_if(inst.handles.get_handle_ref(r.index) is not r)
  return r.index

def lift_gc_value(cx, v, t):
  match despecialize(t):
    case BoolType()         : return convert_int_to_bool(v)
    case U8Type()           : return v
    case S8Type()           : return lift_signed(v, 8)
    case U16Type()          : return v
    case S16Type()          : return lift_signed(v, 16)
    case U32Type()          : return v
    case S32Type()          : return lift_signed(v, 32)
    case CharType()         : return convert_i32_to_char(cx, v)
    case F32Type()          : return canonicalize_nan32(v)
    case U64Type()          : return v
    case S64Type()          : return lift_signed(v, 64)
    case F64Type()          : return canonicalize_nan64(v)
    case StringType()       : return lift_gc_string(cx, v)
    case ListType(t, l)     : return lift_gc_list(cx, v, t, l)
    case RecordType(fields) : return lift_gc_record(cx, v, fields)
    case VariantType(cases) : return lift_gc_variant(cx, v, cases)
    case FlagsType(labels)  : return unpack_flags_from_int(v, labels)
    case BorrowType()       : return lift_borrow(cx, unbox_handle(cx.inst, v), t)
    case OwnType()          : return lift_own(cx, unbox_handle(cx.inst, v), t)
    case StreamType(t)      : return lift_stream(cx, unbox_handle(cx.inst, v), t)
    case FutureType(t)      : return lift_future(cx, unbox_handle(cx.inst, v), t)
    case ErrorContextType() : return lift_error_context(cx, unbox_handle(cx.inst, v))

def lift_gc_record(cx, s, fields):
  record = {}
  for i,f in enumerate(fields):
    record[f.label] = lift_gc_value(cx, struct_get(s, i), f.t)
  return record

## Flat Lowering

def lower_flat(cx, v, t):
  match despecialize(t):
    case BoolType()         : return [int(v)]
    case U8Type()           : return [v]
    case U16Type()          : return [v]
    case U32Type()          : return [v]
    case U64Type()          : return [v]
    case S8Type()           : return lower_flat_signed(v, 32)
    case S16Type()          : return lower_flat_signed(v, 32)
    case S32Type()          : return lower_flat_signed(v, 32)
    case S64Type()          : return lower_flat_signed(v, 64)
    case F32Type()          : return [maybe_scramble_nan32(v)]
    case F64Type()          : return [maybe_scramble_nan64(v)]
    case CharType()         : return [char_to_i32(v)]
    case StringType()       : return lower_flat_string(cx, v)
    case ErrorContextType() : return [lower_flat_handle(cx, lower_error_context(cx, v))]
    case ListType(t, l)     : return lower_flat_list(cx, v, t, l)
    case RecordType(fields) : return lower_flat_record(cx, v, fields)
    case VariantType(cases) : return lower_flat_variant(cx, v, cases)
    case FlagsType(labels)  : return lower_flat_flags(v, labels)
    case OwnType()          : return lower_flat_own(cx, v, t)
    case BorrowType()       : return lower_flat_borrow(cx, v, t)
    case StreamType(t)      : return [lower_flat_handle(cx, lower_stream(cx, v, t))]
    case FutureType(t)      : return [lower_flat_handle(cx, lower_future(cx, v, t))]

def lower_flat_signed(i, core_bits):
  return [lower_signed(i, core_bits)]

def lower_signed(i, width):
  if i < 0:
    i += (1 << width)
  return i

def lower_flat_string(cx, v):
  if cx.opts.gc:
    return [lower_gc_string(cx, v)]
  else:
    ptr, packed_length = store_string_into_range(cx, v)
    return [ptr, packed_length]

def lower_flat_list(cx, v, elem_type, maybe_length):
  if cx.opts.gc:
    return [lower_gc_list(cx, v, elem_type, maybe_length)]
  else:
    if maybe_length is not None:
      assert(maybe_length == len(v))
      flat = []
      for e in v:
        flat += lower_flat(cx, e, elem_type)
      return flat
    (ptr, length) = store_list_into_range(cx, v, elem_type)
    return [ptr, length]

def lower_gc_string(cx, v: String):
  src, _, _ = v
  match cx.opts.string_encoding:
    case 'utf8':
      return array_new_fixed(GC_UTF8_ARRAY, list(src.encode('utf-8')))
    case 'utf16':
      return array_new_fixed(GC_UTF16_ARRAY, encode_utf16_code_units(src))
    case 'latin1+utf16':
      if all(ord(c) < (1 << 8) for c in src):
        return array_new_fixed(GC_LATIN1_ARRAY, list(src.encode('latin-1')))
      return array_new_fixed(GC_UTF16_ARRAY, encode_utf16_code_units(src))

def encode_utf16_code_units(src):
  encoded = src.encode('utf-16-le')
  return [int.from_bytes(encoded[i : i+2], 'little') for i in range(0, len(encoded), 2)]

def lower_gc_list(cx, v, elem_type, maybe_length):
  assert(maybe_length is None or maybe_length == len(v))
  elems = []
  for e in v:
    elems.append(lower_gc_value(cx, e, elem_type))
  return array_new_fixed(gc_list_type(cx, elem_type), elems)

def lower_flat_record(cx, v, fields):
  flat = []
  for f in fields:
    flat += lower_flat(cx, v[f.label], f.t)
  return flat

def lower_flat_variant(cx, v, cases):
  if cx.opts.gc and has_payload(cases):
    return [lower_gc_variant(cx, v, cases)]
  else:
    case_index, case_value = match_case(v, cases)
    flat_types = flatten_variant(cx, cases)
    assert(flat_types.pop(0) == 'i32')
    c = cases[case_index]
    if c.t is None:
      payload = []
    else:
      payload = lower_flat(cx, case_value, c.t)
      for i,(fv,have) in enumerate(zip(payload, flatten_type(cx, c.t))):
        want = flat_types.pop(0)
        match (have, want):
          case ('f32', 'i32') : payload[i] = encode_float_as_i32(fv)
          case ('i32', 'i64') : payload[i] = fv
          case ('f32', 'i64') : payload[i] = encode_float_as_i32(fv)
          case ('f64', 'i64') : payload[i] = encode_float_as_i64(fv)
          case _              : assert(have == want)
    for _ in flat_types:
      payload.append(0)
    return [case_index] + payload

def lower_gc_variant(cx, v, cases):
  case_index, case_value = match_case(v, cases)
  if has_payload(cases):
    fields = [case_index]
    c = cases[case_index]
    if c.t is not None:
      fields.append(lower_gc_value(cx, case_value, c.t))
    return struct_new(gc_variant_case_type(cx, cases, case_index), fields)
  else:
    return case_index

def lower_flat_flags(v, labels):
  assert(0 < len(labels) <= 32)
  return [pack_flags_into_int(v, labels)]

def lower_flat_own(cx, rep_val, ownt):
  return [lower_flat_handle(cx, add_own(cx, rep_val, ownt))]

def lower_flat_borrow(cx, rep_val, borrowt):
  if pass_rep_not_handle(cx, borrowt):
    return [rep_val]
  else:
    return [lower_flat_handle(cx, add_borrow(cx, rep_val, borrowt))]

def lower_flat_handle(cx, i):
  if cx.opts.gc:
    return HandleRef(cx.inst, i)
  else:
    return i

def lower_gc_value(cx, v, t):
  match despecialize(t):
    case BoolType()         : return int(v)
    case U8Type()           : return v
    case S8Type()           : return lower_signed(v, 8)
    case U16Type()          : return v
    case S16Type()          : return lower_signed(v, 16)
    case U32Type()          : return v
    case S32Type()          : return lower_signed(v, 32)
    case CharType()         : return char_to_i32(v)
    case F32Type()          : return maybe_scramble_nan32(v)
    case U64Type()          : return v
    case S64Type()          : return lower_signed(v, 64)
    case F64Type()          : return maybe_scramble_nan64(v)
    case StringType()       : return lower_gc_string(cx, v)
    case ListType(t, l)     : return lower_gc_list(cx, v, t, l)
    case RecordType(fields) : return lower_gc_record(cx, v, fields)
    case VariantType(cases) : return lower_gc_variant(cx, v, cases)
    case FlagsType(labels)  : return pack_flags_into_int(v, labels)
    case BorrowType()       : return lower_gc_borrow(cx, v, t)
    case OwnType()          : return HandleRef(cx.inst, add_own(cx, v, t))
    case StreamType(t)      : return HandleRef(cx.inst, lower_stream(cx, v, t))
    case FutureType(t)      : return HandleRef(cx.inst, lower_future(cx, v, t))
    case ErrorContextType() : return HandleRef(cx.inst, lower_error_context(cx, v))

def lower_gc_borrow(cx, rep_val, borrowt):
  if pass_rep_not_handle(cx, borrowt):
    return rep_val
  else:
    return HandleRef(cx.inst, add_borrow(cx, rep_val, borrowt))

def lower_gc_record(cx, v, fields):
  vs = []
  for f in fields:
    vs.append(lower_gc_value(cx, v[f.label], f.t))
  return struct_new(gc_record_type(cx, fields), vs)

## Lifting and Lowering Values

def lift_flat_values(cx, max_flat, vi, ts, is_result = False):
  flat_types = flatten_types(cx, ts)
  if len(flat_types) > max_flat:
    if cx.opts.gc:
      if is_result:
        [t] = ts
        return [lift_gc_value(cx, vi.next(gc_storage_type(cx, t)), t)]
      else:
        tuple_type = TupleType(ts)
        return list(lift_gc_value(cx, vi.next(gc_storage_type(cx, tuple_type)), tuple_type).values())
    else:
      ptr = vi.next(cx.opts.memory.ptr_type())
      tuple_type = TupleType(ts)
      trap_if(ptr != align_to(ptr, alignment(cx, tuple_type)))
      trap_if(ptr + elem_size(cx, tuple_type) > len(cx.opts.memory))
      return list(load(cx, ptr, tuple_type).values())
  else:
    return [ lift_flat(cx, vi, t) for t in ts ]

def lower_flat_values(cx, max_flat, vs, ts, out_param = None, is_result = False):
  flat_types = flatten_types(cx, ts)
  if len(flat_types) > max_flat:
    tuple_type = TupleType(ts)
    tuple_value = {str(i): v for i,v in enumerate(vs)}
    if cx.opts.gc:
      if is_result:
        [v] = vs
        [t] = ts
        if cx.opts.async_:
          results = out_param.next(CoreRefType(gc_async_results_type(cx, t)))
          struct_set(results, 0, lower_gc_value(cx, v, t))
          return []
        else:
          return [lower_gc_value(cx, v, t)]
      else:
        return [lower_gc_value(cx, tuple_value, tuple_type)]
    else:
      if out_param is None:
        ptr = cx.allocate(alignment(cx, tuple_type), elem_size(cx, tuple_type))
        flat_vals = [ptr]
      else:
        ptr = out_param.next(cx.opts.memory.ptr_type())
        trap_if(ptr != align_to(ptr, alignment(cx, tuple_type)))
        trap_if(ptr + elem_size(cx, tuple_type) > len(cx.opts.memory))
        flat_vals = []
      store(cx, tuple_value, tuple_type, ptr)
  else:
    flat_vals = []
    for i in range(len(vs)):
      flat_vals += lower_flat(cx, vs[i], ts[i])
  return flat_vals

## Canonical Definitions

### `canon lift`

def canon_lift(callee, ft, opts, inst, on_start, on_resolve) -> OnCancel:
  def thread_func():
    if not task.enter_implicit_thread():
      return

    cx = LiftLowerContext('lift', opts, inst, task)
    flat_ft = flatten_functype(cx, ft)
    args = task.start()
    flat_args = lower_flat_values(cx.reverse_direction(), MAX_FLAT_PARAMS, args, ft.param_types())
    assert(types_match_values(flat_ft.params, flat_args))

    if not opts.async_:
      flat_results = call_and_trap_on_throw(callee, flat_args)
      assert(types_match_values(flat_ft.results, flat_results))
      max_flat_results = MAX_FLAT_GC_RESULTS if opts.gc else MAX_FLAT_RESULTS
      result = lift_flat_values(cx, max_flat_results, CoreValueIter(flat_results), ft.result_type(), is_result = True)
      task.return_(result)
      if opts.post_return is not None:
        assert(cx.inst.may_leave)
        inst.may_leave = False
        [] = call_and_trap_on_throw(opts.post_return, flat_results)
        inst.may_leave = True
      task.exit_implicit_thread()
      return

    if not opts.callback:
      [] = call_and_trap_on_throw(callee, flat_args)
      assert(types_match_values(flat_ft.results, []))
      task.exit_implicit_thread()
      return

    if opts.gc:
      [code, sr] = call_and_trap_on_throw(callee, flat_args)
      code,si = unpack_gc_callback_result(inst, code, sr)
    else:
      [packed] = call_and_trap_on_throw(callee, flat_args)
      code,si = unpack_callback_result(packed)
    while code != CallbackCode.EXIT:
      if thread.task.deliver_pending_cancel():
        event = (EventCode.TASK_CANCELLED, 0, 0)
      else:
        assert(inst.exclusive_thread is task.implicit_thread)
        inst.exclusive_thread = None
        thread.cancellable = True
        match code:
          case CallbackCode.YIELD:
            thread.wait_until(lambda: inst.exclusive_thread is None)
            if thread.task.deliver_pending_cancel():
              event = (EventCode.TASK_CANCELLED, 0, 0)
            else:
              event = (EventCode.NONE, 0, 0)
          case CallbackCode.WAIT:
            wset = inst.handles.get(si)
            trap_if(not isinstance(wset, WaitableSet))
            event = wset.wait_from_callback()
          case _:
            trap()
        assert(inst.exclusive_thread is None)
        thread.cancellable = False
        inst.exclusive_thread = task.implicit_thread
      if opts.gc:
        [code, sr] = call_and_trap_on_throw(opts.callback, unpack_gc_event(inst, event))
        code,si = unpack_gc_callback_result(inst, code, sr)
      else:
        event_code, p1, p2 = event
        [packed] = call_and_trap_on_throw(opts.callback, [event_code, p1, p2])
        code,si = unpack_callback_result(packed)
    task.exit_implicit_thread()
    return

  task = Task(ft, opts, inst, on_start, on_resolve)
  thread = Thread(task, thread_func)
  thread.resume()
  if not ft.async_:
    while task.state != Task.State.RESOLVED:
      candidates = { t for t in inst.threads if t.ready() }
      trap_if(not candidates)
      random.choice(list(candidates)).resume()
  return task.request_cancellation

class CallbackCode(IntEnum):
  EXIT = 0
  YIELD = 1
  WAIT = 2
  MAX = 2

def unpack_callback_result(packed):
  code = packed & 0xf
  trap_if(code > CallbackCode.MAX)
  assert(packed < 2**32)
  assert(Table.MAX_LENGTH < 2**28)
  waitable_set_index = packed >> 4
  return (CallbackCode(code), waitable_set_index)

def unpack_gc_callback_result(inst, code, sr):
  trap_if(code > CallbackCode.MAX)
  if code == CallbackCode.WAIT and sr is not None:
    waitable_set_index = unbox_handle(inst, sr)
  else:
    waitable_set_index = 0
  return (CallbackCode(code), waitable_set_index)

def call_and_trap_on_throw(callee, args):
  try:
    return callee(args)
  except CoreWebAssemblyException:
    trap()

### `canon lower`

def canon_lower(callee, ft, opts, flat_args: list[CoreValType]) -> list[CoreValType]:
  thread = current_thread()
  trap_if(not thread.task.inst.may_leave)

  subtask = Subtask()
  cx = LiftLowerContext('lower', opts, thread.task.inst, subtask)
  flat_ft = flatten_functype(cx, ft)
  assert(types_match_values(flat_ft.params, flat_args))
  flat_args = CoreValueIter(flat_args)

  if not opts.async_:
    max_flat_params = MAX_FLAT_PARAMS
    max_flat_results = MAX_FLAT_GC_RESULTS if opts.gc else MAX_FLAT_RESULTS
  else:
    max_flat_params = MAX_FLAT_ASYNC_PARAMS
    max_flat_results = 0

  maybe_on_progress = lambda:()

  def on_start():
    maybe_on_progress()
    assert(subtask.state == Subtask.State.STARTING)
    subtask.state = Subtask.State.STARTED
    return lift_flat_values(cx.reverse_direction(), max_flat_params, flat_args, ft.param_types())

  def on_resolve(result):
    maybe_on_progress()
    if result is None:
      assert(subtask.cancellation_requested)
      if subtask.state == Subtask.State.STARTING:
        subtask.resolve(Subtask.State.CANCELLED_BEFORE_STARTED, [])
      else:
        assert(subtask.state == Subtask.State.STARTED)
        subtask.resolve(Subtask.State.CANCELLED_BEFORE_RETURNED, [])
    else:
      assert(subtask.state == Subtask.State.STARTED)
      flat_results = lower_flat_values(cx, max_flat_results, result, ft.result_type(), flat_args, is_result = True)
      subtask.resolve(Subtask.State.RETURNED, flat_results)

  subtask.on_cancel = callee(on_start, on_resolve)
  assert(ft.async_ or subtask.state == Subtask.State.RETURNED)

  if not opts.async_:
    if not subtask.resolved():
      thread.wait_until(subtask.resolved)
    subtask.deliver_resolve()
    assert(types_match_values(flat_ft.results, subtask.flat_results))
    return subtask.flat_results
  else:
    if subtask.resolved():
      subtask.deliver_resolve()
      assert(subtask.flat_results == [])
      if opts.gc:
        return [Subtask.State.RETURNED, None]
      else:
        return [Subtask.State.RETURNED]
    else:
      subtaski = thread.task.inst.handles.add(subtask)
      def on_progress():
        def subtask_event():
          if subtask.resolved():
            subtask.deliver_resolve()
          return (EventCode.SUBTASK, subtaski, subtask.state)
        subtask.set_pending_event(subtask_event)
      maybe_on_progress = on_progress
      assert(0 < subtaski <= Table.MAX_LENGTH < 2**28)
      assert(0 <= subtask.state < 2**4)
      if opts.gc:
        return [subtask.state | (subtaski << 4), HandleRef(thread.task.inst, subtaski)]
      else:
        return [subtask.state | (subtaski << 4)]

### `canon resource.new`

def canon_resource_new(rt, rep_val):
  inst = current_instance()
  trap_if(not inst.may_leave)
  h = ResourceHandle(rt, rep_val, own = True)
  i = inst.handles.add(h)
  return [i]

### `canon resource.drop`

def canon_resource_drop(rt, i):
  inst = current_instance()
  trap_if(not inst.may_leave)
  h = inst.handles.remove(i)
  trap_if(not isinstance(h, ResourceHandle))
  trap_if(h.rt is not rt)
  trap_if(h.num_lends != 0)
  if h.own:
    assert(h.borrow_scope is None)
    opts = CanonicalOptions(async_ = False)
    ft = FuncType([], [], async_ = False)
    if rt.dtor is not None:
      dtor = lambda _: rt.dtor([h.rep_val])
    else:
      dtor = lambda _: []
    callee = inst.store.lift(dtor, ft, opts, rt.impl_inst)
    caller = inst.store.lower(callee, ft, opts, inst)
    caller([])
  else:
    h.borrow_scope.num_borrows -= 1
  return []

### `canon resource.rep`

def canon_resource_rep(rt, i):
  inst = current_instance()
  h = inst.handles.get(i)
  trap_if(not isinstance(h, ResourceHandle))
  trap_if(h.rt is not rt)
  return [h.rep_val]

### 🛸 `canon gc.resource.{new,drop,rep}`

def canon_gc_resource_new(rt, rep_val):
  [i] = canon_resource_new(rt, rep_val)
  return [HandleRef(current_instance(), i)]

def canon_gc_resource_drop(rt, r):
  i = unbox_handle(current_instance(), r)
  return canon_resource_drop(rt, i)

def canon_gc_resource_rep(rt, r):
  i = unbox_handle(current_instance(), r)
  return canon_resource_rep(rt, i)

### 🔀 `canon context.get`

def canon_context_get(t, i):
  thread = current_thread()
  assert(t == 'i32' or t == 'i64')
  assert(i < len(thread.storage))
  result = thread.storage[i]
  assert(result < (2 ** (ptr_size(t) * 8)))
  return [result]

### 🔀 `canon context.set`

def canon_context_set(t, i, v):
  thread = current_thread()
  assert(t == 'i32' or t == 'i64')
  assert(i < len(thread.storage))
  assert(v < (2 ** (ptr_size(t) * 8)))
  thread.storage[i] = v
  return []

### 🔀 `canon backpressure.{inc,dec}`

def canon_backpressure_inc():
  inst = current_instance()
  assert(0 <= inst.backpressure < 2**16)
  inst.backpressure += 1
  trap_if(inst.backpressure == 2**16)
  return []

def canon_backpressure_dec():
  inst = current_instance()
  assert(0 <= inst.backpressure < 2**16)
  inst.backpressure -= 1
  trap_if(inst.backpressure < 0)
  return []

### 🔀 `canon task.return`

def canon_task_return(result_type, opts: LiftOptions, flat_args):
  task = current_task()
  trap_if(not task.inst.may_leave)
  trap_if(not task.opts.async_)
  trap_if(result_type != task.ft.result)
  trap_if(not LiftOptions.equal(opts, task.opts))
  cx = LiftLowerContext('lift', opts, task.inst, task)
  result = lift_flat_values(cx, MAX_FLAT_PARAMS, CoreValueIter(flat_args), task.ft.result_type(), is_result = True)
  task.return_(result)
  return []

### 🔀 `canon task.cancel`

def canon_task_cancel():
  task = current_task()
  trap_if(not task.inst.may_leave)
  trap_if(not task.opts.async_)
  task.cancel()
  return []

### 🔀 `canon waitable-set.new`

def canon_waitable_set_new():
  inst = current_instance()
  trap_if(not inst.may_leave)
  i = inst.handles.add(WaitableSet())
  return [i]

### 🔀 `canon waitable-set.wait`

def canon_waitable_set_wait(mem, si, ptr):
  inst = current_instance()
  trap_if(not inst.may_leave)
  wset = inst.handles.get(si)
  trap_if(not isinstance(wset, WaitableSet))
  event = wset.wait()
  return unpack_event(mem, inst, ptr, event)

def unpack_event(mem, inst, ptr, e: EventTuple):
  event, p1, p2 = e
  cx = LiftLowerContext('lower', LiftLowerOptions(memory = mem), inst)
  trap_if(ptr != align_to(ptr, 4))
  trap_if(ptr + 8 > len(cx.opts.memory))
  store(cx, p1, U32Type(), ptr)
  store(cx, p2, U32Type(), ptr + 4)
  return [event]

### 🔀 `canon waitable-set.poll`

def canon_waitable_set_poll(mem, si, ptr):
  inst = current_instance()
  trap_if(not inst.may_leave)
  wset = inst.handles.get(si)
  trap_if(not isinstance(wset, WaitableSet))
  event = wset.poll()
  return unpack_event(mem, inst, ptr, event)

### 🔀 `canon waitable-set.drop`

def canon_waitable_set_drop(i):
  inst = current_instance()
  trap_if(not inst.may_leave)
  wset = inst.handles.remove(i)
  trap_if(not isinstance(wset, WaitableSet))
  wset.drop()
  return []

### 🔀 `canon waitable.join`

def canon_waitable_join(wi, si):
  inst = current_instance()
  trap_if(not inst.may_leave)
  w = inst.handles.get(wi)
  trap_if(not isinstance(w, Waitable))
  trap_if(w.has_sync_waiter)
  if si == 0:
    w.join(None)
  else:
    wset = inst.handles.get(si)
    trap_if(not isinstance(wset, WaitableSet))
    w.join(wset)
  return []

### 🔀 `canon subtask.cancel`

BLOCKED = 0xffff_ffff

def canon_subtask_cancel(async_, i):
  thread = current_thread()
  trap_if(not thread.task.inst.may_leave)
  subtask = thread.task.inst.handles.get(i)
  trap_if(not isinstance(subtask, Subtask))
  trap_if(subtask.resolve_delivered())
  trap_if(subtask.cancellation_requested)
  trap_if(subtask.in_waitable_set())
  if not subtask.resolved():
    subtask.cancellation_requested = True
    subtask.has_sync_waiter = True
    subtask.on_cancel()
    if not async_ and not subtask.resolved():
      thread.wait_until(subtask.resolved)
    subtask.has_sync_waiter = False
    if not subtask.resolved():
      return [BLOCKED]
  code,index,payload = subtask.get_pending_event()
  assert(code == EventCode.SUBTASK and index == i and payload == subtask.state)
  assert(subtask.resolve_delivered())
  return [subtask.state]

### 🔀 `canon subtask.drop`

def canon_subtask_drop(i):
  inst = current_instance()
  trap_if(not inst.may_leave)
  s = inst.handles.remove(i)
  trap_if(not isinstance(s, Subtask))
  s.drop()
  return []

### 🛸 `canon gc.{waitable-set,waitable,subtask}.*`

def canon_gc_waitable_set_new():
  [si] = canon_waitable_set_new()
  return [HandleRef(current_instance(), si)]

def canon_gc_waitable_set_wait(r):
  inst = current_instance()
  si = unbox_handle(inst, r)
  trap_if(not inst.may_leave)
  wset = inst.handles.get(si)
  trap_if(not isinstance(wset, WaitableSet))
  event = wset.wait()
  return unpack_gc_event(inst, event)

def canon_gc_waitable_set_poll(r):
  inst = current_instance()
  si = unbox_handle(inst, r)
  trap_if(not inst.may_leave)
  wset = inst.handles.get(si)
  trap_if(not isinstance(wset, WaitableSet))
  event = wset.poll()
  return unpack_gc_event(inst, event)

def unpack_gc_event(inst, e: EventTuple):
  event, p1, p2 = e
  if p1 == 0:
    w = None
  else:
    w = inst.handles.get_handle_ref(p1)
    if w is None:
      w = HandleRef(inst, p1)
  return [event, p2, w]

def canon_gc_waitable_set_drop(r):
  i = unbox_handle(current_instance(), r)
  return canon_waitable_set_drop(i)

def canon_gc_waitable_join(wr, sr):
  wi = unbox_handle(current_instance(), wr)
  if sr is None:
    si = 0
  else:
    si = unbox_handle(current_instance(), sr)
  return canon_waitable_join(wi, si)

def canon_gc_subtask_cancel(async_, r):
  i = unbox_handle(current_instance(), r)
  return canon_subtask_cancel(async_, i)

def canon_gc_subtask_drop(r):
  i = unbox_handle(current_instance(), r)
  return canon_subtask_drop(i)

### 🛸 `canon gc.handle-ref.{index,new,get}`

def canon_gc_handle_ref_index(r):
  inst = current_instance()
  trap_if(not inst.may_leave)
  i = unbox_handle(inst, r)
  return [i]

def canon_gc_handle_ref_new(i):
  inst = current_instance()
  trap_if(not inst.may_leave)
  return [HandleRef(inst, i)]

def canon_gc_handle_ref_get(i):
  inst = current_instance()
  trap_if(not inst.may_leave)
  return [inst.handles.get_handle_ref(i)]

### 🔀 `canon {stream,future}.new`

def canon_stream_new(stream_t):
  inst = current_instance()
  trap_if(not inst.may_leave)
  (readable_end, writable_end) = new_stream(stream_t.t, owner = inst)
  readable_end.index = inst.handles.add(readable_end)
  writable_end.index = inst.handles.add(writable_end)
  return [ readable_end.index | (writable_end.index << 32) ]

def canon_future_new(future_t):
  inst = current_instance()
  trap_if(not inst.may_leave)
  (readable_end, writable_end) = new_future(future_t.t, owner = inst)
  readable_end.index = inst.handles.add(readable_end)
  writable_end.index = inst.handles.add(writable_end)
  return [ readable_end.index | (writable_end.index << 32) ]

### 🔀 `canon stream.{read,write}`

def canon_stream_read(stream_t, opts, i, *args):
  if opts.gc:
    ii = unbox_handle(current_instance(), i)
    gc_args = gc_stream_buffer_args(stream_t, args)
    return copy(ReadableStreamEnd, WritableGcBuffer, 'lower', stream_t, opts, ii, *gc_args)
  else:
    [ptr, length] = args
    return copy(ReadableStreamEnd, WritableGuestBuffer, 'lower', stream_t, opts, i, ptr, length)

def canon_stream_write(stream_t, opts, i, *args):
  if opts.gc:
    ii = unbox_handle(current_instance(), i)
    gc_args = gc_stream_buffer_args(stream_t, args)
    return copy(WritableStreamEnd, ReadableGcBuffer, 'lift', stream_t, opts, ii, *gc_args)
  else:
    [ptr, length] = args
    return copy(WritableStreamEnd, ReadableGuestBuffer, 'lift', stream_t, opts, i, ptr, length)

def gc_stream_buffer_args(stream_t, args):
  if stream_t.t is None:
    [length] = args
    return (None, 0, length)
  else:
    [arr, offset, length] = args
    return (arr.elems, offset, length)

def canon_future_read(future_t, opts, i, ptr_or_cell = None):
  if opts.gc:
    ii = unbox_handle(current_instance(), i)
    if future_t.t is None:
      assert(ptr_or_cell is None)
      elems = None
    else:
      elems = ptr_or_cell.fields
    return copy(ReadableFutureEnd, WritableGcBuffer, 'lower', future_t, opts, ii, elems, 0, 1)
  else:
    return copy(ReadableFutureEnd, WritableGuestBuffer, 'lower', future_t, opts, i, ptr_or_cell, 1)

def canon_future_write(future_t, opts, i, ptr_or_v = None):
  if opts.gc:
    ii = unbox_handle(current_instance(), i)
    return copy(WritableFutureEnd, ReadableGcValueBuffer, 'lift', future_t, opts, ii, ptr_or_v)
  else:
    return copy(WritableFutureEnd, ReadableGuestBuffer, 'lift', future_t, opts, i, ptr_or_v, 1)

def copy(EndT, BufferT, direction, stream_or_future_t, opts, i, *buffer_args):
  thread = current_thread()
  trap_if(not thread.task.inst.may_leave)
  end = thread.task.inst.handles.get(i)
  trap_if(not isinstance(end, EndT))
  trap_if(end.t != stream_or_future_t.t)
  trap_if(end.state != End.State.IDLE)
  trap_if(end.in_waitable_set() and not opts.async_)
  cx = LiftLowerContext(direction, opts, thread.task.inst, borrow_scope = None)
  buffer = BufferT(end.t, cx, *buffer_args)
  end.copy(buffer)
  if not end.has_pending_event():
    if not opts.async_:
      end.wait_for_pending_event()
    else:
      return [BLOCKED]
  code,index,payload = end.get_pending_event()
  assert(code == end.event_code and index == i and payload != BLOCKED)
  return [payload]

### 🔀 `canon {stream,future}.cancel-{read,write}`

def canon_stream_cancel_read(stream_t, async_, i):
  return cancel_copy(ReadableStreamEnd, stream_t, async_, i)

def canon_stream_cancel_write(stream_t, async_, i):
  return cancel_copy(WritableStreamEnd, stream_t, async_, i)

def canon_future_cancel_read(future_t, async_, i):
  return cancel_copy(ReadableFutureEnd, future_t, async_, i)

def canon_future_cancel_write(future_t, async_, i):
  return cancel_copy(WritableFutureEnd, future_t, async_, i)

def cancel_copy(EndT, stream_or_future_t, async_, i):
  thread = current_thread()
  trap_if(not thread.task.inst.may_leave)
  end = thread.task.inst.handles.get(i)
  trap_if(not isinstance(end, EndT))
  trap_if(end.t != stream_or_future_t.t)
  trap_if(end.state != End.State.COPYING)
  trap_if(end.has_sync_waiter)
  trap_if(end.in_waitable_set() and not async_)
  end.cancel()
  if not end.has_pending_event():
    if not async_:
      end.wait_for_pending_event()
    else:
      return [BLOCKED]
  code,index,payload = end.get_pending_event()
  assert(not end.copying_or_cancelling())
  assert(code == end.event_code and index == i)
  return [payload]

### 🔀 `canon {stream,future}.drop-{readable,writable}`

def canon_stream_drop_readable(stream_t, i):
  return drop(ReadableStreamEnd, stream_t, i)

def canon_stream_drop_writable(stream_t, i):
  return drop(WritableStreamEnd, stream_t, i)

def canon_future_drop_readable(future_t, i):
  return drop(ReadableFutureEnd, future_t, i)

def canon_future_drop_writable(future_t, i):
  return drop(WritableFutureEnd, future_t, i)

def drop(EndT, stream_or_future_t, i):
  inst = current_instance()
  trap_if(not inst.may_leave)
  end = inst.handles.remove(i)
  trap_if(not isinstance(end, EndT))
  trap_if(end.t != stream_or_future_t.t)
  trap_if(end.copying_or_cancelling())
  trap_if(isinstance(end, WritableFutureEnd) and end.state != End.State.DONE)
  end.drop()
  return []

### ➡️ `canon {stream,future}.forward`

def canon_stream_forward(stream_t, ri, wi):
  return forward(ReadableStreamEnd, WritableStreamEnd, stream_t, ri, wi)

def canon_future_forward(future_t, ri, wi):
  return forward(ReadableFutureEnd, WritableFutureEnd, future_t, ri, wi)

def forward(ReadableEndT, WritableEndT, stream_or_future_t, ri, wi):
  inst = current_instance()
  trap_if(not inst.may_leave)
  readable_end = inst.handles.remove(ri)
  trap_if(not isinstance(readable_end, ReadableEndT))
  trap_if(readable_end.t != stream_or_future_t.t)
  trap_if(readable_end.state != End.State.IDLE)
  trap_if(readable_end.in_waitable_set())
  writable_end = inst.handles.remove(wi)
  trap_if(not isinstance(writable_end, WritableEndT))
  trap_if(writable_end.t != stream_or_future_t.t)
  trap_if(writable_end.state != End.State.IDLE)
  trap_if(writable_end.in_waitable_set())
  End.forward(readable_end, writable_end)
  return []

### 🛸 `canon gc.{stream,future}.*`

def canon_gc_stream_new(stream_t):
  [packed] = canon_stream_new(stream_t)
  return box_new_ends(current_instance(), packed)

def canon_gc_future_new(future_t):
  [packed] = canon_future_new(future_t)
  return box_new_ends(current_instance(), packed)

def box_new_ends(inst, packed):
  readable_index = packed & 0xffff_ffff
  writable_index = packed >> 32
  return [HandleRef(inst, readable_index), HandleRef(inst, writable_index)]

def canon_gc_stream_cancel_read(stream_t, async_, r):
  i = unbox_handle(current_instance(), r)
  return canon_stream_cancel_read(stream_t, async_, i)

def canon_gc_stream_cancel_write(stream_t, async_, r):
  i = unbox_handle(current_instance(), r)
  return canon_stream_cancel_write(stream_t, async_, i)

def canon_gc_future_cancel_read(future_t, async_, r):
  i = unbox_handle(current_instance(), r)
  return canon_future_cancel_read(future_t, async_, i)

def canon_gc_future_cancel_write(future_t, async_, r):
  i = unbox_handle(current_instance(), r)
  return canon_future_cancel_write(future_t, async_, i)

def canon_gc_stream_drop_readable(stream_t, r):
  i = unbox_handle(current_instance(), r)
  return canon_stream_drop_readable(stream_t, i)

def canon_gc_stream_drop_writable(stream_t, r):
  i = unbox_handle(current_instance(), r)
  return canon_stream_drop_writable(stream_t, i)

def canon_gc_future_drop_readable(future_t, r):
  i = unbox_handle(current_instance(), r)
  return canon_future_drop_readable(future_t, i)

def canon_gc_future_drop_writable(future_t, r):
  i = unbox_handle(current_instance(), r)
  return canon_future_drop_writable(future_t, i)

def canon_gc_stream_forward(stream_t, rr, wr):
  ri = unbox_handle(current_instance(), rr)
  wi = unbox_handle(current_instance(), wr)
  return canon_stream_forward(stream_t, ri, wi)

def canon_gc_future_forward(future_t, rr, wr):
  ri = unbox_handle(current_instance(), rr)
  wi = unbox_handle(current_instance(), wr)
  return canon_future_forward(future_t, ri, wi)

### 🧵 `canon thread.index`

def canon_thread_index():
  thread = current_thread()
  trap_if(not thread.task.inst.may_leave)
  assert(thread.index is not None)
  return [thread.index]

### 🧵 `canon thread.new-indirect`

@dataclass
class CoreFuncRef:
  t: CoreFuncType
  callee: Callable[[list[CoreValType]], list[CoreValType]]

def canon_thread_new_indirect(ft, ftbl: Table[CoreFuncRef], fi, c):
  task = current_task()
  trap_if(not task.inst.may_leave)
  f = ftbl.get(fi)
  assert(ft == CoreFuncType(['i32'], []) or ft == CoreFuncType(['i64'], []))
  trap_if(f.t != ft)
  if not DETERMINISTIC_PROFILE and random.randint(0,1):
    return [-1]
  def thread_func():
    [] = call_and_trap_on_throw(f.callee, [c])
    task.inst.threads.remove(new_thread.index)
  new_thread = Thread(task, thread_func)
  assert(new_thread.suspended())
  new_thread.index = task.inst.threads.add(new_thread)
  return [new_thread.index]

### 🧵 `canon thread.resume-later`

def canon_thread_resume_later(i):
  inst = current_instance()
  trap_if(not inst.may_leave)
  other_thread = inst.threads.get(i)
  trap_if(not other_thread.suspended())
  assert(current_thread() is not other_thread)
  other_thread.resume_later()
  return []

### 🧵 `canon thread.suspend`

def canon_thread_suspend():
  thread = current_thread()
  trap_if(not thread.task.inst.may_leave)
  thread.suspend()
  return [0]

### 🧵 `canon thread.yield`

def canon_thread_yield():
  thread = current_thread()
  trap_if(not thread.task.inst.may_leave)
  thread.yield_()
  return [0]

### 🧵 `canon thread.suspend-then-resume`

def canon_thread_suspend_then_resume(i):
  thread = current_thread()
  trap_if(not thread.task.inst.may_leave)
  other_thread = thread.task.inst.threads.get(i)
  trap_if(not other_thread.suspended())
  assert(current_thread() is not other_thread)
  thread.suspend_then_resume(other_thread)
  return [0]

### 🧵 `canon thread.yield-then-resume`

def canon_thread_yield_then_resume(i):
  thread = current_thread()
  trap_if(not thread.task.inst.may_leave)
  other_thread = thread.task.inst.threads.get(i)
  trap_if(not other_thread.suspended())
  assert(current_thread() is not other_thread)
  thread.yield_then_resume(other_thread)
  return [0]

### 🧵 `canon thread.suspend-then-promote`

def canon_thread_suspend_then_promote(i):
  thread = current_thread()
  trap_if(not thread.task.inst.may_leave)
  trap_if(i == thread.index)
  other_thread = thread.task.inst.threads.get(i)
  thread.suspend_then_promote(other_thread)
  return [0]

### 🧵 `canon thread.yield-then-promote`

def canon_thread_yield_then_promote(i):
  thread = current_thread()
  trap_if(not thread.task.inst.may_leave)
  trap_if(i == thread.index)
  other_thread = thread.task.inst.threads.get(i)
  thread.yield_then_promote(other_thread)
  return [0]

### 📝 `canon error-context.new`

@dataclass
class ErrorContext:
  debug_message: String

def canon_error_context_new(opts, ptr_or_arr, tagged_code_units = None):
  inst = current_instance()
  trap_if(not inst.may_leave)
  if DETERMINISTIC_PROFILE or random.randint(0,1):
    s = String(('', StringHint.UTF8, 0))
  else:
    cx = LiftLowerContext('lift', opts, inst)
    if opts.gc:
      assert(tagged_code_units is None)
      s = lift_gc_string(cx, ptr_or_arr)
    else:
      s = load_string_from_range(cx, ptr_or_arr, tagged_code_units)
    s = host_defined_transformation(s)
  i = inst.handles.add(ErrorContext(s))
  if opts.gc:
    return [HandleRef(inst, i)]
  else:
    return [i]

### 📝 `canon error-context.debug-message`

def canon_error_context_debug_message(opts, i, ptr = None):
  inst = current_instance()
  trap_if(not inst.may_leave)
  if opts.gc:
    i = unbox_handle(inst, i)
  errctx = inst.handles.get(i)
  trap_if(not isinstance(errctx, ErrorContext))
  cx = LiftLowerContext('lower', opts, inst)
  if opts.gc:
    assert(ptr is None)
    return [lower_gc_string(cx, errctx.debug_message)]
  else:
    trap_if(ptr != align_to(ptr, alignment(cx, StringType())))
    trap_if(ptr + elem_size(cx, StringType()) > len(cx.opts.memory))
    store(cx, errctx.debug_message, StringType(), ptr)
    return []

### 📝 `canon error-context.drop`

def canon_error_context_drop(i):
  inst = current_instance()
  trap_if(not inst.may_leave)
  errctx = inst.handles.remove(i)
  trap_if(not isinstance(errctx, ErrorContext))
  return []

### 🛸 `canon gc.error-context.*`

def canon_gc_error_context_drop(r):
  i = unbox_handle(current_instance(), r)
  return canon_error_context_drop(i)

### 🛸 `canon array.new-{array,memory,table}`

def canon_array_new_array(dst: CoreDefType, src: CoreDefType, a, i, n):
  trap_if(a is None)
  trap_if(i + n > array_len(a))
  return [array_new_fixed(dst, [array_get(a, j) for j in range(i, i + n)])]

def canon_array_new_memory(dst: CoreDefType, mem: MemInst, ptr, n):
  t = dst.comptype().elem.t
  nbytes = storage_byte_size(t)
  trap_if(ptr + n * nbytes > len(mem))
  vs = []
  for j in range(n):
    bits = int.from_bytes(mem[ptr + j*nbytes : ptr + (j+1)*nbytes], 'little')
    match t:
      case 'f32'                        : vs.append(core_f32_reinterpret_i32(bits))
      case 'f64'                        : vs.append(core_f64_reinterpret_i64(bits))
      case 'i8' | 'i16' | 'i32' | 'i64' : vs.append(bits)
  return [array_new_fixed(dst, vs)]

def canon_array_new_table(dst: CoreDefType, tbl: list[any], i, n):
  trap_if(i + n > len(tbl))
  return [array_new_fixed(dst, tbl[i : i+n])]
