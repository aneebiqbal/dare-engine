# Fix The Loop Bug: Why Your Closures Share Data

| Field | Value |
| --- | --- |
| Score | 70.0 |
| Verdict | VIABLE |
| Narration state | ready |
| Package state | complete |
| Recordable | True |
| Readiness | NEEDS_FACT_CHECK |
| Words | 570 |
| Beats | 9 |
| Experiment status | PROPOSED_EXPERIMENT |
| Estimated minutes | 6 |
| Production effort | medium |
| Run | dd9d39e0-0a6d-42fc-98c1-b7ce813181e2 |
| Run status | done |

**Angle:** CONTRADICTORY_ADVICE_TEST

**Audience:** Self-taught coders failing interview questions about loop closures

**Why now:** Interview prep videos often simplify this into 'use let' without explaining why var fails, leaving beginners fragile (e4).

**Hook:** Your loop logs the same number six times.
Here is exactly why.

**Intended payoff (verified on camera, not claimed here):** The fix for the most common closure bug in under three minutes.

## Script

### Scene 1 — Hook

- **Purpose:** Show the bug instantly to validate their pain.
- **Say:** You wrote a simple loop.
You added a timeout.
You expected numbers one through six.
Instead, you see six sixes.
It looks like your brain broke, but it didn't.
The JavaScript engine is just doing something very specific with memory.
I will show you exactly why this happens in under three minutes.
And I will show you the fix that doesn't feel like a trick.
Let's look at the code causing the failure right now.
- **Show:** Screen share of a code editor with a for loop and console.log output showing '6, 6, 6, 6, 6, 6'.
- **Action:** Ask the question to the lens and stop.
- **Camera:** Close-up. Eyes to the lens, then the object.
- **B-roll:** Capture this. Screen share of a code editor with a for loop and console.log output showing '6, 6, 6, 6, 6, 6'.
- **Editing:** Cut before the answer.
- **Sound:** Room tone. No music under the question.
- **Transition:** Hard cut to the setup.

### Scene 2 — The Common Advice

- **Purpose:** Show why 'use let' is insufficient understanding.
- **Say:** Most tutorials tell you to just swap var for let.
They say it fixes the scope.
But that advice is fragile.
If you don't understand why, you will fail the interview.
You need to know what the engine is actually holding in memory.
So we are going to test the rule of live references.
I am going to set up two identical loops side by side.
One with var.
One with let.
We will see them crash and fly.
- **Show:** Text overlay: 'Common Advice: Use Let.' Then switch to a clean code editor.
- **Action:** Show the setup you will use. Name it in one line.
- **Camera:** Medium shot, then the setup filling the frame.
- **B-roll:** Capture this. Text overlay: 'Common Advice: Use Let.' Then switch to a clean code editor.
- **Editing:** One setup shot. No montage.
- **Sound:** Light room tone.
- **Transition:** Cut to the first discovery.

### Scene 3 — Setup Var Loop

- **Purpose:** Establish the baseline failure mode.
- **Say:** Here is the classic setup.
A standard for loop using var.
The variable i increments from zero to five.
Then it hits six.
We wrap a console.log in a setTimeout.
That delay is crucial.
It pushes the execution outside the current loop cycle.
This gives me time to see exactly what i references later.
Watch closely as I run this first version.
- **Show:** Code editor showing: for (var i = 0; i < 6; i++) { setTimeout(() => console.log(i), 100); }
- **Action:** Do the step on camera. Let the result appear on screen.
- **Camera:** Screen or hands, large enough to read.
- **B-roll:** Capture this. Code editor showing: for (var i = 0; i < 6; i++) { setTimeout(() => console.log(i), 100); }
- **Editing:** Cut on the action. Hold on what appears.
- **Sound:** Keep the room. No whoosh.
- **Transition:** Cut to the next step.

### Scene 4 — Observation Var Failure

- **Purpose:** Highlight the live reference issue visually.
- **Say:** Look at the console.
Six sixes.
Not one through six.
Just six.
Why?
Because var does not create a new binding for each iteration.
It creates one single variable in the outer scope.
The inner function captures that single reference, not the value at that moment.
By the time the timeouts fire, i is already six.
- **Show:** Console output appears. All logs are '6'. Zoom in on the number six repeatedly.
- **Action:** Do the harder step. Stay with the difficulty.
- **Camera:** Tighter on the problem, then the attempt.
- **B-roll:** Capture this. Console output appears. All logs are '6'. Zoom in on the number six repeatedly.
- **Editing:** Shorter cuts. Hold when something almost fails.
- **Sound:** Drop any music under this step.
- **Transition:** Cut into the turn.

### Scene 5 — The Mental Model

- **Purpose:** Introduce the backpack analogy for clarity.
- **Say:** Think of the closure like a backpack you carry with you.
For var, there is only one slot in that backpack.
Every iteration puts a new item in that same slot.
When you finally open the bag, you see the last item you put in.
This is what f8 calls capturing variables, not values.
The variable lives on, but its value changes until it stops.
- **Show:** Graphic of a Backpack. Arrows point to items inside being replaced.
- **Action:** Do the step on camera. Let the result appear on screen.
- **Camera:** Screen or hands, large enough to read.
- **B-roll:** Capture this. Graphic of a Backpack. Arrows point to items inside being replaced.
- **Editing:** Cut on the action. Hold on what appears.
- **Sound:** Keep the room. No whoosh.
- **Transition:** Cut to the next step.

### Scene 6 — Engine Mechanics

- **Purpose:** Explain Environment Records and heap storage.
- **Say:** Every time a function runs, the engine creates an Environment Record.
This maps variable names to their locations in memory.
f2 defines this as an internal object for mapping names.
f4 explains that captured variables are stored on the heap to outlive the call.
The engine does not move variables from stack to heap literally as f3 notes.
It keeps a reference to that heap environment alive.
- **Show:** Diagram showing Function Call Stack and Heap. An arrow from Stack to Heap labeled 'Closure'.
- **Action:** Do the harder step. Stay with the difficulty.
- **Camera:** Tighter on the problem, then the attempt.
- **B-roll:** Capture this. Diagram showing Function Call Stack and Heap. An arrow from Stack to Heap labeled 'Closure'.
- **Editing:** Shorter cuts. Hold when something almost fails.
- **Sound:** Drop any music under this step.
- **Transition:** Cut into the turn.

### Scene 7 — Setup Let Loop

- **Purpose:** Introduce the fix with proper scoping.
- **Say:** Now we switch to let.
This changes the scope rules entirely.
With let, a new binding is created for each loop iteration.
This means each closure gets its own isolated variable slot.
The engine allocates distinct heap storage for each iteration's i.
I am going to run this modified code now.
Watch the console output closely.
- **Show:** Code editor showing: for (let i = 0; i < 6; i++) { setTimeout(() => console.log(i), 100); }
- **Action:** One dry aside, then back to the point.
- **Camera:** Same frame as the previous shot.
- **B-roll:** Capture this. Code editor showing: for (let i = 0; i < 6; i++) { setTimeout(() => console.log(i), 100); }
- **Editing:** Leave the pause. Cut any explanation of the joke.
- **Sound:** Humor cue. One dry aside, then silence.
- **Transition:** Cut back to the point.

### Scene 8 — Observation Let Success

- **Purpose:** Demonstrate the fix visually (Future Tense).
- **Say:** As each timeout fires, we should see a different number.
Because each closure holds a reference to its own unique binding.
The variable i from iteration zero is separate from iteration one.
This prevents the overwriting problem we saw with var.
[RESULT: The console logs 0, 1, 2, 3, 4, 5 sequentially.]
- **Show:** Placeholder for console output. Text: 'WATCH FOR SEQUENTIAL OUTPUT'.
- **Action:** Say the turn in one line. Show the thing that changes it.
- **Camera:** The reveal fills the frame.
- **B-roll:** Capture this. Placeholder for console output. Text: 'WATCH FOR SEQUENTIAL OUTPUT'.
- **Editing:** Hold the reveal. No cutaway during the line.
- **Sound:** Quiet under the turn.
- **Transition:** Cut to the payoff.

### Scene 9 — Payoff

- **Purpose:** Summarize the lesson for interview readiness.
- **Say:** The fix is not just syntax.
It is about scope isolation.
Var shares one reference.
Let creates many distinct ones.
This visual contrast proves why let solves the bug.
You now understand the mechanism, not just the rule.
This prepares you for the deeper questions in any technical interview.
The bug is fixed because the memory model changes.
- **Show:** Split screen. Left: Var Loop (Fail). Right: Let Loop (Success). Text: 'Capture Reference vs Capture Value'.
- **Action:** State what the viewer can do now. Show it once.
- **Camera:** You and the result in one frame.
- **B-roll:** Capture this. Split screen. Left: Var Loop (Fail). Right: Let Loop (Success). Text: 'Capture Reference vs Capture Value'.
- **Editing:** End on the result, not on a goodbye.
- **Sound:** Let the last line sit. No button sting.
- **Transition:** End.

## Production package

### Thumbnail direction

Split screen showing a code editor with var looping to six versus let looping sequentially, contrasting the output logs.

### Alternative titles

- Why Variable Loops Share Data In JavaScript
- Fixing The Loop Bug With Let Scoping
- Understanding Closure Environment Records Visually

### Description

This video demonstrates why a standard variable loop in JavaScript logs the same number repeatedly. It contrasts this behavior with using let to achieve sequential logging. The explanation covers environment records and heap storage mechanics.

### Shot list

- Hook: Screen share of a code editor with a for loop and console.log output showing '6, 6, 6, 6, 6, 6'.
- The Common Advice: Text overlay: 'Common Advice: Use Let.' Then switch to a clean code editor.
- Setup Var Loop: Code editor showing: for (var i = 0; i < 6; i++) { setTimeout(() => console.log(i), 100); }
- Observation Var Failure: Console output appears. All logs are '6'. Zoom in on the number six repeatedly.
- The Mental Model: Graphic of a Backpack. Arrows point to items inside being replaced.
- Engine Mechanics: Diagram showing Function Call Stack and Heap. An arrow from Stack to Heap labeled 'Closure'.
- Setup Let Loop: Code editor showing: for (let i = 0; i < 6; i++) { setTimeout(() => console.log(i), 100); }
- Observation Let Success: Placeholder for console output. Text: 'WATCH FOR SEQUENTIAL OUTPUT'.
- Payoff: Split screen. Left: Var Loop (Fail). Right: Let Loop (Success). Text: 'Capture Reference vs Capture Value'.

### B-roll requirements

- Screen share of a code editor with a for loop and console.log output showing '6, 6, 6, 6, 6, 6'.
- Text overlay: 'Common Advice: Use Let.' Then switch to a clean code editor.
- Code editor showing: for (var i = 0; i < 6; i++) { setTimeout(() => console.log(i), 100); }
- Console output appears. All logs are '6'. Zoom in on the number six repeatedly.
- Graphic of a Backpack. Arrows point to items inside being replaced.
- Diagram showing Function Call Stack and Heap. An arrow from Stack to Heap labeled 'Closure'.
- Code editor showing: for (let i = 0; i < 6; i++) { setTimeout(() => console.log(i), 100); }
- Placeholder for console output. Text: 'WATCH FOR SEQUENTIAL OUTPUT'.

### Recording preparation

- Set up and rehearse the demonstration: I write a `var i` loop with a setTimeout. I run it and watch all timeouts log `6`. Then I switch to `let i` and run it again, watching each timeout log its own number, visually contrasting the two behaviors side-by-side.
- Make sure the end result is captured on camera: The before/after code change directly causing the output shift from identical numbers to sequential numbers.
- Prepare the on-screen visuals in order: Screen share of a code editor with a for loop and console.log output showing '6, 6, 6, 6, 6, 6'.; Text overlay: 'Common Advice: Use Let.' Then switch to a clean code editor.; Code editor showing: for (var i = 0; i < 6; i++) { setTimeout(() => console.log(i), 100); }; Console output appears. All logs are '6'. Zoom in on the number six repeatedly.
- Rehearse the opening line: Your loop logs the same number six times.
Here is exactly why.

### Shorts

- {"hook": "Most tutorials tell you to just swap var for let.", "title": "The Common Advice", "script": "Most tutorials tell you to just swap var for let. They say it fixes the scope. But that advice is fragile. If you don't understand why, you will fail the interview. You need to know what the engine is actually holding in memory. So we are going to test the rule of live references.", "source": "script_excerpt", "from_beat": "The Common Advice"}
- {"hook": "Every time a function runs, the engine creates an Environment Record.", "title": "Engine Mechanics", "script": "Every time a function runs, the engine creates an Environment Record. This maps variable names to their locations in memory. f2 defines this as an internal object for mapping names. f4 explains that captured variables are stored on the heap to outlive the call. The engine does not move variables from stack to heap literally as f3 notes.", "source": "script_excerpt", "from_beat": "Engine Mechanics"}

## Claims

- [UNSUPPORTED] You wrote a simple loop. (sources: )
- [UNSUPPORTED] You added a timeout. (sources: )
- [UNSUPPORTED] Most tutorials tell you to just swap var for let. (sources: )
- [SUPPORTED] The inner function captures that single reference, not the value at that moment. (sources: )
- [UNSUPPORTED] For var, there is only one slot in that backpack. (sources: )
- [UNSUPPORTED] This maps variable names to their locations in memory. f2 defines this as an internal object for mapping names. f4 explains that captured variables are stored on the heap to outlive the call. (sources: )
- [UNSUPPORTED] This prevents the overwriting problem we saw with var. [RESULT: The console logs 0, 1, 2, 3, 4, 5 sequentially.] (sources: )
- [UNSUPPORTED] The fix for the most common closure bug in under three minutes. (sources: )

## Evidence

- Run evidence items: 38
- Providers: ['exa', 'rss', 'youtube']
- Observed demand signals: 2
- Indirect demand signals: 3
