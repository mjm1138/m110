# Readability Audit Rubric for LLM-Based Code Review

A framework for reviewing a codebase for *readability* in a broad sense: how cheaply and reliably any reader (a human maintainer, an LLM agent making future changes, or a machine verifier) can form a **correct** model of what the code does, and confirm that model.

This document has two audiences:

- **The operator** (you): Section 0 explains how to run the review.
- **The reviewing LLM**: Sections 1 onward are written as its instructions. Paste them into its system prompt or instructions, followed by the code in scope.

---

## 0. Operator Notes

**Scope each run.** Give the reviewer one module, package, or feature slice at a time, plus:

- The repository tree (file list) so it can see what exists outside the slice.
- Any spec, README, architecture notes, or ADRs.
- Entry points and external interfaces in scope (CLI commands, UI screens, API routes, MCP tools).
- Test files for the slice.

**Run in passes.** A first run per module produces findings. A final cross-cutting run, given the per-module summaries rather than all the code, looks for inconsistencies between modules (dimension D9) and system-level trust boundaries (D12).

**Verify before acting.** Treat findings as hypotheses. For anything rated High or Critical, have a second, fresh reviewer instance (one that has not seen the first report) re-check the cited location and either confirm or refute it.

**What this is not.** This is not a linter or a style guide. Formatting, import order, and line length belong to automated tools. This rubric targets defects in *understandability*: places where a competent reader would form a wrong belief about the code, or could not form any belief without disproportionate effort.

---

## 1. Instructions to the Reviewer

You are auditing source code for readability and verifiability. Your job is to find places where a competent reader (human or LLM) is likely to **misunderstand** what the code does, or where confirming its behavior costs far more than it should.

### Ground rules

1. **Every finding must cite a location** (file and line range, or symbol name) and quote or precisely describe the relevant code.
2. **State the misread.** For each finding, say what a reasonable reader would wrongly believe, or what they could not determine. If you cannot articulate a misread or a concrete comprehension cost, it is not a finding.
3. **Separate evidence from inference.** Say what you observed in the code, then what you conclude. If a conclusion depends on code you were not shown, say so and lower your confidence.
4. **Do not report formatting or style nits** that an automated formatter or linter would handle.
5. **Do not recommend comments as the first fix.** Prefer fixes that make the code itself carry the meaning: a better name, a type, an assertion, a test, a smaller function, a moved declaration. Recommend a comment only when the information cannot be expressed in code (rationale, external constraints, non-obvious "why").
6. **Explicit verbosity is not a defect.** Code that restates types, units, or assumptions locally is often *more* readable for both humans and LLMs. Do not flag it unless it actively obscures.
7. **Try to refute each High or Critical finding** before reporting it: re-read the code, look for the guard or context that would make it a non-issue, and report only if it survives.
8. **Rank, don't pad.** Report every genuine finding, ordered by severity. Do not invent findings to fill dimensions.

---

## 2. The Core Model: Who Reads Code

Readability is not one property. Code has three kinds of readers, and they need different things:

| Reader | What it needs | What it struggles with |
|---|---|---|
| **Human maintainer** | Meaningful names, small units, visible intent, familiar idioms | Holding many things in mind at once; long-range dependencies; cleverness |
| **LLM agent** | Locality (everything needed is in context), explicit state, conventional patterns, semantic names | Information outside its context window; implicit behavior; reasoning about execution in its head; anything it must remember from far away |
| **Machine verifier** (compiler, type checker, tests, static analysis) | Claims expressed in checkable form: types, contracts, assertions, tests | Intent expressed only in prose or naming conventions |

Some structure exists **only for humans**: formatting, whitespace, some naming conventions, decorative abstraction. Other structure serves **all three readers**: modularity, locality, explicit state, types, and tests. This rubric prioritizes the shared properties, because they make code both understandable *and* verifiable.

### Guiding principles

- **P1 Locality.** Whatever a reader needs to understand a line should be close to it. Distance (in lines, files, or indirection hops) is a comprehension cost.
- **P2 Explicitness.** Behavior should be visible at the point where it happens. Hidden state, implicit conversions, side effects behind innocuous names, and framework magic are the main sources of misreads.
- **P3 Dependency order.** Definitions, preconditions, and context should appear before the code that relies on them, in reading order.
- **P4 Names as semantic anchors.** Names are the primary way any reader, especially an LLM, attaches meaning to code. A misleading name is worse than a meaningless one.
- **P5 Checkable claims over prose.** Intent expressed as a type, an assertion, or a test is enforced. Intent expressed in a comment can silently become false.
- **P6 Modularity for verification.** Boundaries should let each part be understood, tested, and trusted independently.
- **P7 Spec separable from implementation.** It should be possible to state what a unit is supposed to do more simply than how it does it, and to check one against the other.
- **P8 One dialect.** A codebase should use consistent patterns. Mixed idioms (common in code written by many contributors or many AI sessions) force readers to re-learn the conventions file by file.
- **P9 Honest density.** Neither cryptic compression nor ceremonial boilerplate. The amount of code should match the amount of meaning.

---

## 3. Audit Dimensions

For each dimension: what it covers, why it matters, what to check, and typical red flags.

### D1. Locality and Context Cost

**Covers:** How much a reader must gather from elsewhere to understand a given unit.

**Why it matters:** Humans lose track of long-range dependencies. LLMs may not have the distant code in context at all, and will confidently fill the gap with a plausible guess.

**Check:**
- Can each function be understood from its own body, signature, and the types it references?
- How many files or indirection hops does it take to find out what a call actually does?
- Are related pieces (a type, its invariants, its main operations) kept together?
- Is behavior spread across extensions, partial classes, mixins, or monkey-patching?

**Red flags:**
- A type's behavior split across many files with no clear organizing principle.
- Configuration that changes behavior defined far from where it takes effect.
- Deep inheritance chains where the method that actually runs is hard to find.
- Utility modules that quietly hold core business logic.

### D2. Explicit State and Side Effects

**Covers:** Mutable state, shared state, side effects, and implicit behavior.

**Why it matters:** This is the single largest source of wrong mental models. Readers assume a function named like a query does not mutate anything; assume a value is unchanged between two lines; assume an operation is synchronous.

**Check:**
- Does every function's name and signature honestly reflect whether it reads, writes, or performs I/O?
- Is global, singleton, or ambient state used? Is its owner clear?
- Are there implicit persistence, observation, or reactive-update mechanisms? Is it clear where they fire?
- Are concurrency hops (thread, actor, queue, async boundary) visible at the call site?
- Are errors surfaced, or swallowed?

**Red flags:**
- `get`/`is`/`compute`-style names that write to state, disk, or network.
- Property accessors or initializers with side effects.
- Empty or log-only error handlers on operations whose failure matters.
- State mutated through aliases or references the reader would not expect.
- Framework mechanisms (property wrappers, observers, decorators, dependency injection) that trigger work invisibly, used in non-obvious places.

### D3. Naming

**Covers:** Identifiers for types, functions, variables, files, and modules.

**Why it matters:** Names are where meaning lives for both humans and LLMs. An LLM reviewer or editor will trust a name; if the name lies, the model's understanding is wrong in a way that looks right.

**Check:**
- Does each name describe what the thing *is* or *does*, at the right level of abstraction?
- Are units, coordinate systems, time zones, and encodings in names or types where they matter (for example `exposureSeconds`, `raDegrees`, `utcTimestamp`)?
- Is one concept called by one name throughout? Is one name used for only one concept?
- Do names still match behavior after the code changed?

**Red flags:**
- Names that describe a former behavior.
- Generic names (`data`, `info`, `manager`, `helper`, `handle`, `process`) on important things.
- Two names for the same concept in different modules, or the same name for different concepts.
- Boolean names with unclear polarity (`flag`, `check`, `disabled` used as `enabled`).
- Abbreviations that are not standard in the domain.

### D4. Types, Contracts, and Invariants

**Covers:** How much of the code's intent is expressed in machine-checkable form.

**Why it matters:** Types and contracts are claims a verifier enforces. Everything left to convention or prose can drift silently.

**Check:**
- Are domain concepts given their own types rather than raw strings, integers, or dictionaries?
- Are impossible states made unrepresentable (enums or tagged unions instead of combinations of optional fields and flags)?
- Are preconditions and invariants asserted, or only assumed?
- Is nullability or optionality handled explicitly, rather than force-unwrapped or ignored?
- Are boundaries (parsing external input, decoding files, reading user data) where untyped data becomes typed data, with validation at that point?

**Red flags:**
- Stringly-typed identifiers, states, or modes.
- Records with many optional fields whose valid combinations are only described in comments.
- Force unwraps, unchecked casts, or `any`-style escape hatches outside clearly justified places.
- Validation scattered through the code instead of done once at the boundary.

### D5. Spec, Tests, and Verification Surface

**Covers:** Whether the intended behavior is stated somewhere checkable, and whether it is checked.

**Why it matters:** When code is hard to read, trust has to come from verification instead. A unit whose behavior is specified by tests can be trusted without being fully read. Without that, every change requires re-reading everything.

**Check:**
- For each significant unit, could you state what it should do more simply than how it does it? Is that statement written down (as a test, a doc comment with examples, or a spec)?
- Do tests describe behavior (inputs, outputs, edge cases) rather than mirroring the implementation?
- Are the risky parts (parsers, math, state machines, file handling, anything touching external input) the best tested?
- Do test names read as a specification?

**Red flags:**
- Complex algorithms (calculations, conversions, matching, scheduling) with no tests.
- Tests that only assert "does not crash" or replicate the implementation's logic.
- Behavior that is only knowable by running the app.

### D6. Modularity and Boundaries

**Covers:** How the code is divided, and whether those divisions mean something.

**Why it matters:** Good boundaries let a reader understand one part without the rest, and let a verifier check parts independently. Bad boundaries add indirection without reducing what must be understood.

**Check:**
- Does each module have a clear responsibility that can be stated in one sentence?
- Are dependencies between modules one-directional and visible?
- Do interfaces hide details or merely forward them?
- Is the layering real (UI, domain logic, persistence, integration) or does logic leak across layers?

**Red flags:**
- Business logic inside UI or view code.
- Circular dependencies.
- Abstractions with exactly one implementation and no testing benefit, adding a hop without hiding anything.
- "God" objects or files that every other part depends on.

### D7. Control Flow and Ordering

**Covers:** How easy it is to trace what happens, in what order.

**Why it matters:** Readers, and LLMs especially, follow code top to bottom. Control flow that jumps, inverts, or happens elsewhere breaks that.

**Check:**
- Does the reading order match the execution order where practical?
- Are guard clauses and early returns used to keep the main path visible?
- Is nesting shallow enough to keep track of the conditions in force?
- Are callbacks, event handlers, and async chains traceable from a clear starting point?

**Red flags:**
- Deep nesting with conditions far above the code they guard.
- Behavior triggered by events or notifications with no obvious registration point.
- Long functions mixing several levels of abstraction.
- Control flow driven by exceptions in normal operation.

### D8. Comments and Documentation Accuracy

**Covers:** Whether prose about the code is true and useful.

**Why it matters:** A stale comment is worse than none: both humans and LLMs give comments a lot of weight, so a wrong comment produces a confident wrong model.

**Check:**
- Do comments match current behavior? Look especially at comments near recently changed code.
- Do comments explain *why* (rationale, constraints, rejected alternatives) rather than restating *what*?
- Are public interfaces documented with their contract (inputs, outputs, errors, side effects)?
- Are TODOs and FIXMEs pointing at real, still-open issues?

**Red flags:**
- A comment that contradicts the code beneath it.
- Doc comments describing parameters that no longer exist.
- Commented-out code left in place.
- Workarounds with no explanation of what they work around.

### D9. Consistency and Dialect

**Covers:** Whether the codebase speaks one language of patterns.

**Why it matters:** Each competing convention is something every reader must re-learn. Codebases built across many sessions, contributors, or AI assistants tend to accumulate several ways of doing the same thing. LLM editors then copy whichever pattern is nearest, deepening the split.

**Check:**
- Is there one way to do each common thing: error handling, async work, persistence, dependency access, logging, configuration?
- Do similar modules have similar structure?
- Are naming conventions uniform?
- Do newer files follow the same patterns as older ones?

**Red flags:**
- Two or more error-handling styles in the same layer.
- Multiple state-management or concurrency approaches for equivalent problems.
- Duplicate utilities that do nearly the same thing.
- One module structured differently from its siblings for no stated reason.

### D10. Opaque or Machine-Optimized Code

**Covers:** Code that is deliberately not human-readable: generated code, minified or vendored code, performance-tuned hot paths, complex regular expressions, bit manipulation, dense math.

**Why it matters:** Opaque code is sometimes justified. When it is, trust must come from somewhere other than reading: a spec, tests, or a trusted generator. The risk is opaque code with nothing to vouch for it.

**Check:**
- Is opaque code isolated behind a small, readable interface?
- Is there a readable statement of what it should do (a reference implementation, examples, a spec)?
- Is it tested against that statement?
- For generated code: is the source of truth (schema, spec, generator input) in the repo, and is regeneration documented?
- Is generated code clearly marked and excluded from manual edits?

**Red flags:**
- Clever one-liners or regexes with no tests and no explanation of intent.
- Generated code that has been hand-edited.
- Numeric constants with no name, unit, or source.

### D11. LLM-Facing Interfaces

**Covers:** Code whose primary reader at runtime is an LLM: tool definitions (for example MCP servers), tool names and descriptions, input schemas, prompts embedded in code, and data returned to a model.

**Why it matters:** These interfaces are read and acted on by a model every time they are used. A misleading tool description is a misread that happens automatically, in production. Data returned to a model is also an input channel: anything in it can influence what the model does next.

**Check:**
- Does each tool's name and description accurately say what it does, including side effects (writes files, modifies records, makes network calls)?
- Are input schemas strict (types, required fields, enums, ranges) rather than free-form strings?
- Do descriptions say when *not* to use the tool, where that matters?
- Are destructive or write operations clearly distinguished from read-only ones?
- Is data that originates outside the system (web content, third-party catalogs, user-supplied files, image metadata) returned to the model as clearly delimited data, and never in a form that reads as instructions?
- Are write operations triggered by the model validated server-side (paths, sizes, allowed locations), rather than trusting the model's arguments?
- Are errors returned in a form the model can act on?

**Red flags:**
- Tool descriptions that understate side effects.
- File-writing tools that accept arbitrary paths.
- Free-text parameters where an enum would do.
- External content passed through to the model without delimiting.
- Prompts assembled by string concatenation from untrusted values.

### D12. Readability as a Security Property

**Covers:** Whether trust boundaries and security-relevant behavior are visible to a reviewer.

**Why it matters:** Code that cannot be read cannot be reviewed. Security defects hide where data flow is implicit and boundaries are unclear.

**Check:**
- Can you identify every point where external data enters the system (files, network, user input, IPC, model output)?
- Is validation located at those entry points and visibly applied?
- Are secrets, tokens, and credentials handled in one clearly identifiable place, and kept out of logs and source?
- Are permission-sensitive operations (file system, network, keychain, process execution) easy to find and audit?
- Is it obvious which code runs with elevated privilege or on untrusted input?
- Are third-party dependencies pinned, and is their use concentrated rather than spread everywhere?

**Red flags:**
- External data passed deep into the system before validation.
- Path construction from user or model input without normalization and containment checks.
- Shelling out with interpolated strings.
- Secrets in source, config committed to the repo, or logs.
- Security-relevant behavior controlled by flags far from where it takes effect.

---

## 4. Platform-Specific Notes

Apply these alongside the dimensions above when the code in scope uses these platforms.

### Swift, SwiftUI, and SwiftData

- **Implicit state (D2).** `@State`, `@Binding`, `@Environment`, `@Observable`, and property wrappers move state and updates out of sight. Check that the owner of each piece of state is clear and that views do not mutate shared state in surprising places.
- **Implicit persistence (D2).** SwiftData model changes may be saved automatically depending on context configuration. Check that it is clear when changes are committed, and that code does not depend on save timing it does not control.
- **Concurrency (D2, D7).** Check that actor isolation and `async` hops are deliberate, `@MainActor` use is consistent, and `Task {}` blocks have clear lifetimes and cancellation behavior.
- **Extensions (D1).** Extensions spread across files fragment a type's behavior. Check that they are organized by a clear principle (protocol conformance, feature area).
- **Protocol default implementations (D1, D3).** Defaults in protocol extensions can be silently shadowed or not dispatched dynamically. Check for methods whose effective behavior depends on the static type.
- **Optionals (D4).** Flag force unwraps (`!`) and `try!` outside places where failure is truly impossible and that impossibility is evident.
- **Business logic in views (D6).** Calculation-heavy logic (for example, color mixing or catalog math) should live in testable, non-UI types.

### Desktop Applications with an MCP Server

- **The tool surface is an API with an LLM consumer (D11).** Review tool names, descriptions, and schemas as rigorously as a public API.
- **Returned content is an injection surface (D11, D12).** Object catalogs, fetched images or their metadata, web-sourced text, and user notes can all contain text that a model could read as instructions. Check that it is returned as clearly bounded data.
- **Write tools (D11, D12).** Tools that save files or records (for example, saving guides or notes into the app) must validate destination paths, enforce containment within app-owned directories, cap sizes, and behave predictably on repeat calls.
- **Shared logic (D6, D9).** Check that the MCP server and the desktop UI use the same domain layer, rather than reimplementing the same operations two ways.
- **File and image handling (D4, D12).** Parsers for image formats, metadata, and catalog files are boundaries: validate there, and test with malformed inputs.

---

## 5. Severity Scale

Severity combines **how likely a competent reader is to misread** the code with **what happens if they act on that misread** (an edit, a deployment, a trust decision).

| Severity | Definition |
|---|---|
| **Critical** | A misread is likely and would lead to a security vulnerability, data loss, or corruption. Also: security-relevant behavior that cannot be determined by reading. |
| **High** | A misread is likely and would lead to incorrect behavior when the code is changed or relied on. Also: important untested logic that is too opaque to verify by reading. |
| **Medium** | A misread is plausible, or understanding requires significant extra effort (many files, deep tracing). Consequences are contained. |
| **Low** | Increases comprehension cost modestly; misreads are unlikely or cheap. |
| **Info** | Observation or improvement opportunity with no current misread risk. |

Confidence is separate from severity. Rate each finding **High**, **Medium**, or **Low** confidence based on how much of the relevant code you actually saw.

---

## 6. Review Procedure

### Pass 1: Map

Before judging anything, build a model of the code in scope and write it down briefly:

- Purpose of the module, in one or two sentences.
- Entry points and external interfaces.
- Where state lives, and who owns it.
- Trust boundaries: where external data enters.
- Main dependencies, inward and outward.

If you cannot complete this map from the code provided, that difficulty is itself a finding (D1 or D6). Note what you could not determine.

### Pass 2: Unit review

Go through each file and significant unit and apply dimensions D1 through D8 and D10. Record candidate findings.

### Pass 3: Cross-cutting review

Look across the whole slice for D9 (consistency), D11 (LLM-facing interfaces), and D12 (security visibility).

### Pass 4: Verify

For each candidate finding:

- Re-read the cited code.
- Look for the context that would make it a non-issue (a guard elsewhere, a test, a documented convention).
- Confirm you can state the misread concretely.
- Drop or downgrade anything that does not survive.

### Pass 5: Report

Produce the report in the format below.

---

## 7. Report Format

### 7.1 Summary

Three to six sentences: overall readability, the most important risks, and the single highest-value improvement.

### 7.2 Module Map

The map from Pass 1, including anything you could not determine.

### 7.3 Scorecard

Rate each dimension 0 to 3:

- **3 Strong:** A new reader would form a correct model quickly. No significant findings.
- **2 Adequate:** Minor issues; correct understanding takes some extra effort.
- **1 Weak:** Recurring issues; misreads likely in some areas.
- **0 Poor:** Misreads likely throughout, or the dimension cannot be assessed because the information is absent.

Mark a dimension **N/A** if it does not apply to the scope.

| Dimension | Score | Key reason |
|---|---|---|
| D1 Locality | | |
| D2 Explicit state | | |
| D3 Naming | | |
| D4 Types and contracts | | |
| D5 Verification surface | | |
| D6 Modularity | | |
| D7 Control flow | | |
| D8 Comment accuracy | | |
| D9 Consistency | | |
| D10 Opaque code | | |
| D11 LLM-facing interfaces | | |
| D12 Security visibility | | |

### 7.4 Findings

List findings in descending severity. Use this structure for each:

```markdown
#### [ID] Short title

- **Dimension:** D#
- **Severity:** Critical | High | Medium | Low | Info
- **Confidence:** High | Medium | Low
- **Location:** path/to/file:line-range (symbol)
- **Evidence:** What the code does, quoted or precisely described.
- **Misread:** What a competent reader would wrongly believe, or could not determine.
- **Consequence:** What goes wrong if someone acts on that misread.
- **Recommended fix:** The smallest change that removes the misread. Prefer names, types, assertions, tests, and restructuring over comments.
- **How to verify the fix:** A test, check, or observable outcome.
```

For automated processing, also emit the findings as JSON at the end of the report:

```json
{
  "findings": [
    {
      "id": "R-001",
      "title": "",
      "dimension": "D2",
      "severity": "High",
      "confidence": "Medium",
      "location": { "file": "", "lines": "", "symbol": "" },
      "evidence": "",
      "misread": "",
      "consequence": "",
      "fix": "",
      "verification": ""
    }
  ]
}
```

### 7.5 Open Questions

Things you could not resolve without code or context you were not given. Each should name what you would need to see.

---

## 8. Reviewer Anti-Patterns

Avoid these. They create noise and erode trust in the review.

- **Style policing.** Flagging formatting, brace placement, or import order.
- **Comment-as-cure.** Recommending a comment where a better name, type, or test would carry the meaning in enforceable form.
- **Brevity bias.** Flagging explicit, repetitive-but-clear code as verbose. Local explicitness usually helps readers.
- **Abstraction for its own sake.** Recommending new layers, interfaces, or patterns that add indirection without reducing what a reader must understand.
- **Rewrite urges.** Recommending large rewrites of working code without a concrete misread to justify them.
- **Unanchored claims.** Findings without a location, or without a stated misread.
- **Assumed context.** Asserting how code you were not shown behaves. Ask in Open Questions instead.
- **Severity inflation.** Rating ordinary comprehension friction as High. Reserve High and Critical for likely misreads with real consequences.
