/-
N4A variant of nsdt_fv/data/fallback_extract.lean (plan Appendix A), identical except for one line: the type text is
cut with String.join ((s.toList.take 4000).map Char.toString) instead of s.take 4000, because from Lean v4.3x String.take returns a
String.Slice (the original fails to elaborate there). Output format unchanged.

nsdt-fv plan Appendix A: the fallback extractor (used where ntp-toolkit does not build against a snapshot's toolchain,
and run on every snapshot for the data card's environment facts).
It imports the given project modules and walks the environment. For every constant of those modules it prints one
JSON line: its name, kind, module, whether its type is a proposition, its pretty-printed type, its declaration range
(which the Python side uses to cut the file prefix, the statement and the proof text from the source), the project
constants used by its value and type (auxiliary constants such as proof_1/match_1/_auxLemma expanded), the number of
other constants used, and, for definitions, whether compiled code exists and whether its explicit arguments and result
are data (the static part of channel C's reach). One line per project module gives its direct imports.
Written against Lean core only, so that one file runs on every toolchain from v4.6 to v4.26.
One process per module: some repositories (course material with exercise copies) have modules that cannot be imported
together, so each run imports one module and reports that module's constants; the other project modules are named on
the command line only so that project constants can be told from library ones.
Usage: lake env lean --run fallback_extract.lean <out.jsonl> <Module> [<other project module> ...]
-/
import Lean
open Lean Meta

def kindOf : ConstantInfo → String
  | .axiomInfo _ => "axiom"
  | .defnInfo _ => "def"
  | .thmInfo _ => "theorem"
  | .opaqueInfo _ => "opaque"
  | .quotInfo _ => "quot"
  | .inductInfo _ => "inductive"
  | .ctorInfo _ => "ctor"
  | .recInfo _ => "recursor"

def isAux (n : Name) : Bool :=
  match n with
  | .str _ s => s.startsWith "proof_" || s.startsWith "match_" || s == "_auxLemma" || s.startsWith "_"
  | .num p _ => isAux p
  | _ => false

def usedOf (ci : ConstantInfo) : Array Name :=
  let a := ci.type.getUsedConstants
  match ci.value? with
  | some v => a ++ v.getUsedConstants
  | none => a

partial def projDeps (env : Environment) (inProj : Name → Bool) (start : Array Name) : NameSet × Nat := Id.run do
  let mut seen : NameSet := {}
  let mut out : NameSet := {}
  let mut other : NameSet := {}
  let mut todo : Array Name := start
  let mut steps := 0
  while todo.size > 0 && steps < 20000 do
    steps := steps + 1
    let n := todo[todo.size - 1]!
    todo := todo.pop
    if seen.contains n then continue
    seen := seen.insert n
    if inProj n then
      if isAux n then
        match env.find? n with
        | some c => todo := todo ++ usedOf c
        | none => pure ()
      else
        out := out.insert n
    else
      if isAux n then
        match env.find? n with
        | some c => todo := todo ++ usedOf c
        | none => other := other.insert n
      else
        other := other.insert n
  return (out, other.size)

def dataArg (t : Expr) : MetaM Bool := do
  let t ← whnfR t
  if t.isSort then return false
  if t.isForall then return false
  if (← isProp t) then return false
  return true

def execInfo (ci : ConstantInfo) : MetaM (Bool × Bool) := do
  forallTelescopeReducing ci.type fun xs body => do
    let mut ok := true
    let mut nExplicit := 0
    for x in xs do
      let d ← x.fvarId!.getDecl
      if d.binderInfo.isExplicit then
        nExplicit := nExplicit + 1
        if !(← dataArg d.type) then ok := false
    let resData ← dataArg body
    return (ok && resData, nExplicit > 0)

def rangeJson (n : Name) : CoreM Json := do
  match (← findDeclarationRanges? n) with
  | some r => return Json.mkObj [("line", toJson r.range.pos.line), ("col", toJson r.range.pos.column),
                                 ("endLine", toJson r.range.endPos.line), ("endCol", toJson r.range.endPos.column),
                                 ("selLine", toJson r.selectionRange.pos.line),
                                 ("selCol", toJson r.selectionRange.pos.column)]
  | none => return Json.null

def metaPart (ci : ConstantInfo) (k : String) : MetaM (List (String × Json)) := do
  let isP ← isProp ci.type
  let ty ← ppExpr ci.type
  let s := toString ty
  let s := if s.length > 4000 then String.mk (s.toList.take 4000) ++ "…" else s
  let mut fs : List (String × Json) := [("isProp", toJson isP), ("type", Json.str s)]
  if k == "def" || k == "opaque" then
    -- an instance (or any definition) whose type ends in a type class: not a function channel C explores
    let cls ← forallTelescopeReducing ci.type fun _ body => do return (← isClass? body).isSome
    fs := fs ++ [("instance", toJson cls)]
    let (dataOk, hasArgs) ← execInfo ci
    fs := fs ++ [("data_sig", toJson dataOk), ("has_explicit_args", toJson hasArgs)]
  return fs

def go (h : IO.FS.Handle) (target : Name) (mods : Array Name) : CoreM Unit := do
  let env ← getEnv
  let modNames := env.header.moduleNames
  let mut idxs : Array Nat := #[]      -- project modules in this import closure
  let mut tgt : Array Nat := #[]       -- the module reported
  for i in [0:modNames.size] do
    if mods.contains modNames[i]! then idxs := idxs.push i
    if modNames[i]! == target then tgt := tgt.push i
  for i in tgt do
    let imps := (env.header.moduleData[i]!.imports.map fun im => Json.str im.module.toString).toList
    h.putStrLn (Json.compress (Json.mkObj [("rec", "module"), ("module", modNames[i]!.toString),
      ("imports", Json.arr imps.toArray)]))
  let inProj : Name → Bool := fun n =>
    match env.getModuleIdxFor? n with
    | some j => idxs.contains j.toNat
    | none => false
  let mut count := 0
  for i in tgt do
   let md := env.header.moduleData[i]!
   for (n, ci) in md.constNames.zip md.constants do
    let j := i
    let user := (privateToUserName? n).getD n
    let (pdT, nOtherT) := projDeps env inProj ci.type.getUsedConstants
    let (pdV, nOtherV) := match ci.value? with
      | some v => projDeps env inProj v.getUsedConstants
      | none => ({}, 0)
    let k := kindOf ci
    let nm : Name → Json := fun x => Json.str ((privateToUserName? x).getD x).toString
    let mut fields : List (String × Json) := [("rec", "const"), ("name", user.toString),
      ("private", toJson (user != n)), ("aux", toJson (isAux n || user.isInternal)), ("kind", k),
      ("module", modNames[j]!.toString),
      ("deps_type", Json.arr (pdT.toList.map nm).toArray), ("deps_value", Json.arr (pdV.toList.map nm).toArray),
      ("n_other_type", toJson nOtherT), ("n_other_value", toJson nOtherV)]
    fields := fields ++ [("range", ← rangeJson n)]
    let r ← try (metaPart ci k).run' catch _ => pure [("meta_error", toJson true)]
    fields := fields ++ r
    if k == "def" || k == "opaque" then
      fields := fields ++ [("has_code", toJson (IR.findEnvDecl env n).isSome),
                           ("noncomputable", toJson (isNoncomputable env n)),
                           ("projection", toJson (env.isProjectionFn n))]
    h.putStrLn (Json.compress (Json.mkObj fields))
    count := count + 1
  h.putStrLn (Json.compress (Json.mkObj [("rec", "end"), ("n_const", toJson count)]))

unsafe def enableInitsUnsafe : IO Unit := enableInitializersExecution

@[implemented_by enableInitsUnsafe] opaque enableInits : IO Unit

def main (args : List String) : IO UInt32 := do
  match args with
  | out :: target :: modArgs =>
    let tname := target.toName
    let mods := ((target :: modArgs).map String.toName).toArray
    initSearchPath (← findSysroot)
    enableInits
    let env ← importModules #[{ module := tname }] {} 0
    let h ← IO.FS.Handle.mk out IO.FS.Mode.write
    let ctx : Core.Context := { fileName := "<fallback_extract>", fileMap := default, maxHeartbeats := 0 }
    let st : Core.State := { env := env }
    try
      let _ ← (go h tname mods).toIO ctx st
      h.flush
      return 0
    catch e =>
      IO.eprintln s!"error: {e}"
      return 1
  | _ => IO.eprintln "usage: fallback_extract <out.jsonl> <Module> [<project module> ...]"; return 2
