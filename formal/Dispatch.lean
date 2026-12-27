import Init

inductive Caller where
  | host | app | invalid
  deriving Repr, DecidableEq

inductive Visibility where
  | omitted | model | app | both | malformed
  deriving Repr, DecidableEq

inductive Decision where
  | invalid | missing | duplicate | malformed | hidden | allow
  deriving Repr, DecidableEq

def single (caller : Caller) (v : Visibility) : Decision :=
  match v with
  | .malformed => .malformed
  | .model => if caller = .host then .allow else .hidden
  | .app => if caller = .app then .allow else .hidden
  | .omitted | .both => .allow

def dispatch (caller : Caller) (xs : List Visibility) : Decision :=
  if caller = .invalid then .invalid else
    match xs with
    | [] => .missing
    | x :: tail =>
      match tail with
      | [] => single caller x
      | _ :: _ => .duplicate

inductive Contract : Caller → List Visibility → Decision → Prop where
  | invalid (xs) : Contract .invalid xs .invalid
  | missing {c} (h : c ≠ .invalid) : Contract c [] .missing
  | duplicate {c} (h : c ≠ .invalid) (x y xs) : Contract c (x :: y :: xs) .duplicate
  | malformed {c} (h : c ≠ .invalid) : Contract c [.malformed] .malformed
  | hiddenHost : Contract .host [.app] .hidden
  | hiddenApp : Contract .app [.model] .hidden
  | hostDefault : Contract .host [.omitted] .allow
  | hostModel : Contract .host [.model] .allow
  | hostBoth : Contract .host [.both] .allow
  | appDefault : Contract .app [.omitted] .allow
  | appOnly : Contract .app [.app] .allow
  | appBoth : Contract .app [.both] .allow

theorem dispatch_exact (c : Caller) (xs : List Visibility) (d : Decision) :
    dispatch c xs = d ↔ Contract c xs d := by
  constructor
  · intro h
    subst d
    cases c with
    | invalid => exact .invalid xs
    | host | app =>
      cases xs with
      | nil => constructor; decide
      | cons x rest =>
        cases rest with
        | cons _ _ => constructor; decide
        | nil => cases x <;> constructor <;> decide
  · intro h
    cases h with
    | @missing c h | @duplicate c h _ _ _ | @malformed c h =>
      cases c <;> first | rfl | exact False.elim (h rfl)
    | _ => rfl

theorem allow_iff (c : Caller) (xs : List Visibility) :
    dispatch c xs = .allow ↔
      (c = .host ∧ (xs = [.omitted] ∨ xs = [.model] ∨ xs = [.both])) ∨
      (c = .app ∧ (xs = [.omitted] ∨ xs = [.app] ∨ xs = [.both])) := by
  constructor
  · intro h
    cases (dispatch_exact c xs .allow).mp h <;> decide
  · rintro (⟨rfl, rfl | rfl | rfl⟩ | ⟨rfl, rfl | rfl | rfl⟩) <;> rfl

#print axioms dispatch_exact
#print axioms allow_iff

def main : IO Unit := do
  let values : List Visibility := [.omitted, .model, .app, .both, .malformed]
  let samples := [[]] ++ values.map (fun x => [x]) ++
    values.flatMap (fun x => values.map (fun y => [x, y]))
  for caller in [Caller.host, .app, .invalid] do
    for xs in samples do
      let tags := String.intercalate "," (xs.map reprStr)
      IO.println s!"{reprStr caller}|{tags}|{reprStr (dispatch caller xs)}"
