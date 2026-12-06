/**
 * Demonstration content for section 07.
 *
 * Everything here was written in advance for the landing page. Nothing is
 * generated when a visitor runs the demo and no model or network is called.
 * The video references are deliberately abstract descriptions of formats, not
 * real videos, channels or statistics.
 */

export type Scene = { beat: string; say: string; show: string; do: string };

export type Reference = { format: "Long" | "Short"; length: string; pattern: string; takeaway: string };

export type Scenario = {
  id: string;
  topic: string;
  research: [string, string, string];
  references: [Reference, Reference, Reference, Reference];
  idea: {
    title: string;
    hook: string;
    why: { basis: "Evidence" | "Persona" | "Feasibility"; text: string }[];
  };
  packaging: { titles: [string, string, string]; thumbnail: string };
  script: Scene[];
  plan: { gear: string[]; locations: string[]; shots: string[]; time: string };
};

export type Profile = { id: string; label: string; blurb: string; scenarios: [Scenario, Scenario] };

export const STAGES = ["Research", "Video references", "Original idea", "Packaging", "Script"] as const;

export const VIEWS = [
  { id: "idea", label: "Idea only" },
  { id: "why", label: "Why this idea?" },
  { id: "refs", label: "Video references" },
  { id: "script", label: "Complete script" },
  { id: "plan", label: "Production plan" },
] as const;

export type ViewId = (typeof VIEWS)[number]["id"];

export const PROFILES: Profile[] = [
  {
    id: "tech",
    label: "Technology creator",
    blurb: "Tests things at a desk. One camera, dry humour, shows the result.",
    scenarios: [
      {
        id: "budget-laptops",
        topic: "Budget laptops",
        research: [
          "Buyers do not ask which laptop is best. They ask which corner was cut, and whether they will notice it.",
          "Spec comparisons are everywhere. Almost nobody shows a cheap laptop across one full, ordinary working day.",
          "The repeated worry is week three: fan noise, a hot keyboard, a battery that quits before lunch.",
        ],
        references: [
          { format: "Long", length: "14 min", pattern: "Spec comparison at a desk", takeaway: "Clear, but it ends at the box. No daily use." },
          { format: "Long", length: "22 min", pattern: "Thirty-day ownership diary", takeaway: "Trusted format, slow to reach the point." },
          { format: "Short", length: "45 s", pattern: "One flaw, shown in one take", takeaway: "A single visible defect holds attention." },
          { format: "Long", length: "11 min", pattern: "Cheap against expensive, blind", takeaway: "A blind test gives the ending a real answer." },
        ],
        idea: {
          title: "I worked a full day on the cheapest new laptop I could buy. Here is the exact minute it gave up.",
          hook: "It is 9:00. This laptop cost less than my chair. I am going to do my real job on it until something breaks, and a clock stays on screen the whole time.",
          why: [
            { basis: "Evidence", text: "The research shows viewers want daily use, not specifications, and no reference follows one machine through a working day." },
            { basis: "Persona", text: "You test instead of telling. A running clock and a logged failure fit the dry, show-the-result voice." },
            { basis: "Feasibility", text: "One desk, one camera and a screen recording. It films in a single day with nobody else." },
          ],
        },
        packaging: {
          titles: [
            "I worked a full day on the cheapest new laptop. It lasted until 2:47 pm",
            "One workday, one very cheap laptop: what broke first",
            "The exact minute a budget laptop stops being enough",
          ],
          thumbnail: "The laptop open on a desk, a large clock reading 2:47 over the screen, your hand mid-air above the keyboard. Three words only: IT GAVE UP.",
        },
        script: [
          { beat: "Hook", say: "It is nine o'clock. This laptop cost less than my chair. I am doing my actual job on it until something breaks.", show: "Laptop on the desk, price on screen, clock overlay starts at 9:00.", do: "Open the lid on camera. Start the screen recording." },
          { beat: "The rules", say: "No easy mode. Same tabs, same calls, same exports as any other day. The first time it stops me working, I write down the minute.", show: "A short checklist typed on screen.", do: "Type the three rules live. Keep the mistakes in." },
          { beat: "Morning", say: "First hour: fine. Honestly, annoyingly fine. Then I open the spreadsheet.", show: "Clock jumps to 10:40. Fan noise meter appears in the corner.", do: "Hold the microphone next to the fan for five seconds." },
          { beat: "The wall", say: "Video call, shared screen, twelve tabs. This is where it starts negotiating with me.", show: "Split screen: your face on the call, the task manager beside it.", do: "Share the screen and scroll a large document. Do not cut the stutter." },
          { beat: "The minute", say: "2:47. The export is frozen and the keyboard is warm enough to notice. That is the answer.", show: "Clock freezes at 2:47, enlarged. Thermometer reading on the keyboard.", do: "Stop the clock on camera. Write 2:47 on a sticky note and put it on the lid." },
          { beat: "Final reveal", say: "Here is the surprise. Until 2:47 it did everything. So the real question is whether your day ever reaches 2:47.", show: "A timeline of the day with the green part and the red part.", do: "Point at the timeline. End on the sticky note." },
        ],
        plan: {
          gear: ["One camera on a desk arm", "Screen recording", "A phone thermometer or probe", "Sticky notes and a marker"],
          locations: ["Your desk, one set-up"],
          shots: ["Wide of the desk with the clock overlay", "Close on the fan and keyboard", "Screen capture of the freeze", "Sticky note on the lid"],
          time: "One real working day to record, about two hours of it usable",
        },
      },
      {
        id: "ai-note-apps",
        topic: "AI note-taking apps",
        research: [
          "People try a new note app, enjoy the first week, then lose track of where anything went.",
          "Feature tours dominate. Very few videos test whether you can find a note again a month later.",
          "The honest question in the comments: does the AI help me think, or does it only tidy up?",
        ],
        references: [
          { format: "Long", length: "18 min", pattern: "Feature tour of one app", takeaway: "Thorough, but it never tests recall." },
          { format: "Long", length: "9 min", pattern: "Three apps, ranked", takeaway: "A ranking is easy to follow and easy to forget." },
          { format: "Short", length: "38 s", pattern: "One search, three results", takeaway: "Showing the same query in each tool is instantly clear." },
          { format: "Long", length: "25 min", pattern: "A month of living in one system", takeaway: "Time passing makes the claim believable." },
        ],
        idea: {
          title: "I hid the same 20 notes in three AI note apps, waited two weeks, then tried to find them",
          hook: "Two weeks ago I wrote twenty notes and saved them in three different apps. I have forgotten all of them. Today I find out which app remembers for me.",
          why: [
            { basis: "Evidence", text: "Recall after time has passed is the gap. None of the reference formats tests it." },
            { basis: "Persona", text: "It is an experiment with a scoreboard, which matches how you already make videos." },
            { basis: "Feasibility", text: "Screen recording and one desk shot. The two-week wait costs nothing to film." },
          ],
        },
        packaging: {
          titles: [
            "I hid 20 notes in three AI note apps. Two weeks later, only one found them",
            "Which AI note app actually remembers? A two-week test",
            "The note app test nobody runs: can you find it again?",
          ],
          thumbnail: "Three phone-shaped panels side by side, two showing an empty search and one showing a found note circled by hand. Text: FOUND IT?",
        },
        script: [
          { beat: "Hook", say: "Two weeks ago I wrote twenty notes. I have forgotten every one. Three apps are about to be tested on my bad memory.", show: "A calendar flipping fourteen days. Three app windows, blank.", do: "Hold up the sealed envelope with the list of twenty notes." },
          { beat: "The set-up", say: "Same notes, same day, same wording. No folders, no tags. If the app is clever, it should not need me to be tidy.", show: "Footage from two weeks ago, dated on screen.", do: "Open the envelope on camera and read note one." },
          { beat: "Round one", say: "Easy mode. I search for the exact words.", show: "Scoreboard appears: three columns.", do: "Run the same search in each app, one take each." },
          { beat: "Round two", say: "Now how I really search: half a memory and the wrong word.", show: "The vague query typed on screen.", do: "Type what you honestly remember. Do not correct it." },
          { beat: "Round three", say: "Last round. I ask a question the notes can only answer together.", show: "Scores updating live.", do: "Ask each app the question aloud and paste the answers side by side." },
          { beat: "Final reveal", say: "One app won on points. I am keeping a different one, and the reason is in round two.", show: "Final scoreboard, then the one you kept.", do: "Delete the other two on camera." },
        ],
        plan: {
          gear: ["Screen recording", "One desk camera", "A paper envelope and a printed list"],
          locations: ["Your desk, two sessions fourteen days apart"],
          shots: ["Sealing the envelope", "Three searches per round", "Scoreboard graphic", "Deleting two apps"],
          time: "Thirty minutes on day one, about ninety minutes on day fifteen",
        },
      },
    ],
  },
  {
    id: "edu",
    label: "Educational creator",
    blurb: "Explains one idea at a time. Whiteboard, tablet, props from the kitchen.",
    scenarios: [
      {
        id: "sleep-memory",
        topic: "Sleep and memory",
        research: [
          "Students ask the practical question: is one more hour of revision worth more than one more hour of sleep?",
          "Most explainers state the conclusion. Few let the viewer feel the effect on themselves.",
          "The most repeated confusion is the belief that an all-nighter can be repaid at the weekend.",
        ],
        references: [
          { format: "Long", length: "12 min", pattern: "Animated explainer", takeaway: "Accurate, but the viewer only watches." },
          { format: "Long", length: "16 min", pattern: "Self-experiment over a week", takeaway: "Personal stakes keep people to the end." },
          { format: "Short", length: "52 s", pattern: "One myth, corrected", takeaway: "Opening with the wrong belief earns the correction." },
          { format: "Long", length: "8 min", pattern: "Quiz the viewer, then explain", takeaway: "A test at the start makes the lesson theirs." },
        ],
        idea: {
          title: "Learn these 12 words now. I will test you twice in this video, and the second score explains sleep",
          hook: "Here are twelve words. You have thirty seconds. I will test you in a moment, and again at the end. The gap between your two scores is tonight's whole lesson.",
          why: [
            { basis: "Evidence", text: "Viewers remember being tested. The quiz-first reference keeps attention, and the myth about weekend catch-up needs a felt answer." },
            { basis: "Persona", text: "One question, one demo that can be repeated at home. That is your format." },
            { basis: "Feasibility", text: "A whiteboard and word cards. Every factual line is marked for a source check before recording." },
          ],
        },
        packaging: {
          titles: [
            "Remember these 12 words. I will explain why you forget them",
            "A memory test that shows what sleep is for",
            "Revise or sleep? Test yourself in ten minutes",
          ],
          thumbnail: "A whiteboard with twelve word cards, three of them fading out. A large hand-drawn moon in the corner. Text: TEST YOURSELF.",
        },
        script: [
          { beat: "Hook", say: "Twelve words. Thirty seconds. Do not write them down. I will test you twice.", show: "Twelve cards on the whiteboard, a timer counting down.", do: "Step out of frame while the timer runs." },
          { beat: "First test", say: "Cards away. Say as many as you can, out loud. Count them. Remember that number.", show: "Blank board. A large empty box for the viewer's score.", do: "Take the cards down on camera. Wait in silence for ten seconds." },
          { beat: "What just happened", say: "Those words are sitting somewhere fragile. Nothing has filed them yet. Filing is the slow part.", show: "A drawing: an inbox tray next to a filing cabinet.", do: "Draw both live. Move one card from tray to cabinet." },
          { beat: "The filing shift", say: "Much of that filing is done while you sleep. Cut the night short and the tray is simply emptied.", show: "The tray tipping into a bin. Source note shown on screen.", do: "Tip the real tray. Point to the on-screen source." },
          { beat: "Second test", say: "No peeking. How many of the twelve now? Compare it with your first number.", show: "The empty score box again, beside the first.", do: "Wait ten seconds. Then turn the cards back over." },
          { beat: "Final reveal", say: "You lost some in ten minutes while awake. Tonight decides which ones you keep. That is why an hour of sleep can beat an hour of revision.", show: "Both score boxes, with a moon between them.", do: "Draw the moon. Put the last card in the cabinet." },
        ],
        plan: {
          gear: ["Whiteboard", "Twelve word cards", "A paper tray and a small box", "One camera, locked off"],
          locations: ["One wall with the whiteboard"],
          shots: ["Wide of the board", "Close on the cards coming down", "Top-down of the tray", "Both score boxes"],
          time: "About two hours, including the claim check",
        },
      },
      {
        id: "compound-interest",
        topic: "Compound interest for beginners",
        research: [
          "Beginners can recite the definition and still cannot say why starting early matters so much.",
          "Chart-heavy videos lose people at the first formula. Physical demonstrations are rare.",
          "The common question is small and honest: is a little each month even worth it?",
        ],
        references: [
          { format: "Long", length: "10 min", pattern: "Chart walkthrough", takeaway: "Correct, abstract, easy to click away from." },
          { format: "Short", length: "40 s", pattern: "Doubling shown with objects", takeaway: "Objects make growth visible at once." },
          { format: "Long", length: "15 min", pattern: "Two fictional savers compared", takeaway: "A comparison between two people gives the maths a story." },
          { format: "Long", length: "7 min", pattern: "A single question, answered", takeaway: "One narrow question is easier to finish." },
        ],
        idea: {
          title: "Two jars, one bag of rice: the late starter never catches up, and you can watch it happen",
          hook: "Two jars. One starts today, one starts ten spoonfuls late. Same spoon, same rule. Watch what happens to the gap.",
          why: [
            { basis: "Evidence", text: "People understand the definition but not the timing. A physical gap that widens answers the exact question being asked." },
            { basis: "Persona", text: "Kitchen props, one idea, built step by step. It is recognisably yours." },
            { basis: "Feasibility", text: "Rice, two jars, a spoon. One table, top-down camera, no graphics needed until the end." },
          ],
        },
        packaging: {
          titles: [
            "Two jars of rice explain why starting late costs so much",
            "Compound interest, with rice: watch the gap open",
            "Is a little each month worth it? Two jars answer",
          ],
          thumbnail: "Top-down view of two jars, one nearly full and one a third full, a spoon between them. Text: SAME SPOON.",
        },
        script: [
          { beat: "Hook", say: "Two jars. Same spoon, same rule. One starts ten turns late. Guess the gap at the end.", show: "Top-down: two empty jars, a bag of rice, one spoon.", do: "Ask the viewer to say their guess aloud. Pause." },
          { beat: "The rule", say: "Each turn, a jar gets one spoon from me, plus a little extra for every ten spoons already inside.", show: "The rule written on a card beside the jars.", do: "Do the first three turns slowly, counting." },
          { beat: "The late start", say: "Jar two joins now. Ten turns behind. It looks like nothing.", show: "A tally mark sheet for each jar.", do: "Start filling jar two. Keep both tallies honest." },
          { beat: "The gap opens", say: "Same spoon. But the first jar's extra is now bigger than the spoon itself.", show: "Close on the two levels. A ruler between the jars.", do: "Measure both levels on camera." },
          { beat: "The unfair part", say: "To catch up, jar two would need a bigger spoon for the rest of its life.", show: "A second, larger spoon placed beside jar two.", do: "Try the larger spoon for three turns. Measure again." },
          { beat: "Final reveal", say: "The extra rice was never the lesson. The ten turns were. Time is the ingredient you cannot add later.", show: "Both jars side by side, then the simple chart of what just happened.", do: "Pour jar one out next to jar two." },
        ],
        plan: {
          gear: ["Two identical glass jars", "A bag of rice and two spoons", "A ruler", "Top-down camera mount"],
          locations: ["A kitchen table near a window"],
          shots: ["Top-down master", "Side-on level comparison", "Close on the tally sheets", "The pour at the end"],
          time: "About ninety minutes, single take with pick-ups",
        },
      },
    ],
  },
  {
    id: "film",
    label: "Filmmaker",
    blurb: "Works alone with natural light. Lets the image make the point.",
    scenarios: [
      {
        id: "natural-light",
        topic: "Shooting in natural light",
        research: [
          "Solo shooters know golden hour exists. They ask what to do with the other eleven hours.",
          "Most lighting videos assume a kit. Viewers without one feel the advice is not for them.",
          "Before and after frames are saved and shared more than any explanation.",
        ],
        references: [
          { format: "Long", length: "13 min", pattern: "Lighting kit tutorial", takeaway: "Useful, but it starts with a purchase." },
          { format: "Short", length: "30 s", pattern: "Before and after, one frame", takeaway: "A single changed frame is the whole argument." },
          { format: "Long", length: "19 min", pattern: "One location, many set-ups", takeaway: "Staying in one place shows the craft, not the place." },
          { format: "Long", length: "9 min", pattern: "Constraint challenge", takeaway: "A strict limit makes the result feel earned." },
        ],
        idea: {
          title: "One window, one bedsheet, six shots: I lit a whole scene without owning a light",
          hook: "This is the worst light of the day, in the most ordinary room I have. I am allowed one window and one bedsheet. Here are six shots that look like they cost money.",
          why: [
            { basis: "Evidence", text: "Viewers without a kit are underserved, and before-and-after frames are what they keep." },
            { basis: "Persona", text: "Patient, visual, few words. Six frames carry the video and you barely need to speak." },
            { basis: "Feasibility", text: "One room, one hour of midday light, set-ups one person can reset alone." },
          ],
        },
        packaging: {
          titles: [
            "I lit a whole scene with a window and a bedsheet",
            "Six cinematic shots, zero lights, one ordinary room",
            "No lights? Do this with the window you already have",
          ],
          thumbnail: "A split frame: left half flat and grey, right half shaped and moody, same face, same room. A bedsheet visible at the edge. Text: NO LIGHTS.",
        },
        script: [
          { beat: "Hook", say: "Midday. Ordinary room. One window, one bedsheet. Six shots.", show: "The flat, ugly frame, held for three seconds.", do: "Stand in the bad light. Say nothing else." },
          { beat: "Shot one", say: "Turn the subject, not the camera.", show: "Before, then after: face turned forty-five degrees to the window.", do: "Rotate the chair on camera. Keep the camera locked." },
          { beat: "Shot two", say: "The sheet goes over the window. Hard light becomes soft.", show: "The shadow edge on the wall softening.", do: "Hang the sheet in one move. Hold the frame." },
          { beat: "Shots three and four", say: "Now take light away. A dark coat on a chair is a flag.", show: "One side of the face falling into shadow.", do: "Bring the chair with the coat in from frame left." },
          { beat: "Shot five", say: "A white wall is a second light you did not pay for.", show: "Fill appearing as the subject moves closer to the wall.", do: "Walk the subject one metre toward the wall." },
          { beat: "Final reveal", say: "Shot six is all of it together. Same room. Same hour.", show: "The first frame and the last frame, side by side, in silence.", do: "Pull the sheet down to show how little there was." },
        ],
        plan: {
          gear: ["Camera and one prime lens", "A white bedsheet and tape", "A dark coat and a chair", "A tripod"],
          locations: ["One room with a single window, at midday"],
          shots: ["Locked-off master for every before and after", "Detail of the shadow edge", "Wide showing the sheet and the chair", "Final split frame"],
          time: "One hour of light, about ninety minutes in total",
        },
      },
      {
        id: "sound-design",
        topic: "Sound design on no budget",
        research: [
          "New filmmakers say their films look fine and feel empty, and they cannot say why.",
          "Tutorials focus on software. Few show how the sounds are made in the first place.",
          "Watching a sound being made from a household object is the moment viewers replay.",
        ],
        references: [
          { format: "Long", length: "17 min", pattern: "Editing software walkthrough", takeaway: "Detailed, but silent about where sounds come from." },
          { format: "Short", length: "35 s", pattern: "Object makes an unexpected sound", takeaway: "The reveal of the source is the hook." },
          { format: "Long", length: "12 min", pattern: "Same scene, three mixes", takeaway: "Hearing one scene three ways teaches by contrast." },
          { format: "Long", length: "8 min", pattern: "Guess the source", takeaway: "Guessing keeps the viewer participating." },
        ],
        idea: {
          title: "I rebuilt the sound of a 30-second scene using only things from my kitchen. Guess each one",
          hook: "Watch this scene with no sound. Now with sound. Every noise you just heard came out of my kitchen, and I want you to guess which drawer.",
          why: [
            { basis: "Evidence", text: "The guessing format and the source reveal are what viewers replay, and nobody shows the making." },
            { basis: "Persona", text: "It teaches by showing. The scene plays three times and the image does the talking." },
            { basis: "Feasibility", text: "One microphone, one kitchen, a thirty-second scene you can shoot in an afternoon." },
          ],
        },
        packaging: {
          titles: [
            "Every sound in this scene came from my kitchen",
            "I rebuilt a film scene's sound with a colander and a towel",
            "Guess the sound: a scene made from kitchen objects",
          ],
          thumbnail: "A film still on the left, a hand holding a colander next to a microphone on the right, joined by a hand-drawn arrow. Text: GUESS THE SOUND.",
        },
        script: [
          { beat: "Hook", say: "Thirty seconds, no sound.", show: "The scene, completely silent.", do: "Say nothing over it. Let it feel empty." },
          { beat: "The same scene", say: "Again. Listen.", show: "The same thirty seconds with the full sound.", do: "Stay off camera. Let the scene play through." },
          { beat: "Guess one", say: "The footsteps on gravel. Which drawer?", show: "A freeze frame, three kitchen objects as options.", do: "Count down from three. Then crush dry pasta in a towel at the microphone." },
          { beat: "Guess two", say: "The rain on the window was not rain.", show: "The waveform next to the object.", do: "Pour rice slowly onto a baking tray." },
          { beat: "The room itself", say: "The last sound is the one nobody notices: the room. Without it, every cut is a hole.", show: "The timeline with and without the room track.", do: "Record thirty seconds of the empty kitchen. Mute and unmute it live." },
          { beat: "Final reveal", say: "Here is the scene one more time, with the kitchen in the corner of the frame.", show: "The scene with a small inset of each object as its sound plays.", do: "End on the tray of rice, still moving." },
        ],
        plan: {
          gear: ["One microphone and a recorder", "Headphones", "Pasta, rice, a towel, a baking tray", "The finished thirty-second scene"],
          locations: ["A quiet kitchen", "Wherever the short scene was shot"],
          shots: ["The silent scene", "Top-down of each object at the microphone", "Screen capture of the sound timeline", "Inset version for the ending"],
          time: "An afternoon for the scene, about two hours for the sounds",
        },
      },
    ],
  },
];

export function findScenario(profileId: string, scenarioId: string) {
  const profile = PROFILES.find((p) => p.id === profileId);
  const scenario = profile?.scenarios.find((s) => s.id === scenarioId);
  return profile && scenario ? { profile, scenario } : null;
}
