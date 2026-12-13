// Builds video/raft_batch_rl_slides.pptx: 13-slide 16:9 deck with speaker notes (the video script).
// usage: node build_pptx.js NOTES_JSON FIG_DIR OUT_PPTX APPLY_THEME_JS
const pptxgen = require("pptxgenjs");
const fs = require("fs");
const path = require("path");

const [NOTES, FIGS, OUT, APPLY] = process.argv.slice(2);
const { applyTheme } = require(APPLY);
const notes = JSON.parse(fs.readFileSync(NOTES, "utf8"));

const THEME = {
  name: "Raft batching",
  headFontFace: "Calibri",
  bodyFontFace: "Calibri",
  colors: {
    dk1: "14213D", lt1: "FFFFFF", dk2: "4A5568", lt2: "EEF1F5",
    accent1: "257DE0", accent2: "F47230", accent3: "0F9D7A", accent4: "7B4FD0",
    accent5: "D64545", accent6: "9AA3AE", hlink: "1D63B5", folHlink: "7B4FD0",
  },
};

const pres = new pptxgen();
pres.layout = "LAYOUT_WIDE"; // 13.333 x 7.5 in
pres.theme = { headFontFace: THEME.headFontFace, bodyFontFace: THEME.bodyFontFace };
pres.title = "Learning to set Raft's batch size at runtime";
pres.author = "Harunari Takata";
const C = pres.SchemeColor;
const NAVY = THEME.colors.dk1;

// ---- layouts ---------------------------------------------------------------------------------
pres.defineSlideMaster({
  title: "TITLE_DARK",
  background: { color: NAVY },
  objects: [
    { placeholder: { options: { name: "kicker", type: "body", x: 0.8, y: 1.35, w: 11.7, h: 0.45, fontSize: 16, bold: true, color: "7FB2F0", charSpacing: 1, margin: 0 }, text: "" } },
    { placeholder: { options: { name: "title", type: "title", x: 0.8, y: 1.95, w: 11.7, h: 2.1, fontSize: 48, bold: true, align: "left", color: C.background1, valign: "top", margin: 0 }, text: "" } },
    { placeholder: { options: { name: "body", type: "body", x: 0.8, y: 4.2, w: 10.5, h: 1.1, fontSize: 22, color: "C9D6EA", valign: "top", margin: 0 }, text: "" } },
    { placeholder: { options: { name: "byline", type: "body", x: 0.8, y: 6.35, w: 11.7, h: 0.5, fontSize: 18, bold: true, color: C.background1, margin: 0 }, text: "" } },
  ],
});
pres.defineSlideMaster({
  title: "CONTENT",
  background: { color: "FFFFFF" },
  objects: [
    { placeholder: { options: { name: "kicker", type: "body", x: 0.6, y: 0.35, w: 12.1, h: 0.35, fontSize: 13, bold: true, color: C.text2, charSpacing: 1, margin: 0 }, text: "" } },
    { placeholder: { options: { name: "title", type: "title", x: 0.6, y: 0.7, w: 12.1, h: 0.75, fontSize: 34, bold: true, align: "left", color: C.text1, valign: "top", margin: 0 }, text: "" } },
  ],
  slideNumber: { x: 12.3, y: 7.0, w: 0.6, h: 0.3, fontSize: 11, color: "9AA3AE", align: "right" },
});
pres.defineSlideMaster({
  title: "CLOSING_DARK",
  background: { color: NAVY },
  objects: [
    { placeholder: { options: { name: "kicker", type: "body", x: 0.6, y: 0.35, w: 12.1, h: 0.35, fontSize: 13, bold: true, color: "7FB2F0", charSpacing: 1, margin: 0 }, text: "" } },
    { placeholder: { options: { name: "title", type: "title", x: 0.6, y: 0.7, w: 12.1, h: 0.75, fontSize: 34, bold: true, align: "left", color: C.background1, valign: "top", margin: 0 }, text: "" } },
  ],
  slideNumber: { x: 12.3, y: 7.0, w: 0.6, h: 0.3, fontSize: 11, color: "9AA3AE", align: "right" },
});

// ---- helpers ---------------------------------------------------------------------------------
function content(section, kicker, title) {
  const s = pres.addSlide({ masterName: "CONTENT", sectionTitle: section });
  s.addText(kicker.toUpperCase(), { placeholder: "kicker" });
  s.addText(title, { placeholder: "title" });
  return s;
}
function tint(color, t = 88) { return { color, transparency: t }; }
function card(s, name, x, y, w, h, fillColor, kicker, heading, body, bodySize = 18) {
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y, w, h, rectRadius: 0.12, fill: tint(fillColor), line: { type: "none" }, objectName: name + " card" });
  const runs = [];
  if (kicker) runs.push({ text: kicker.toUpperCase(), options: { fontSize: 12, bold: true, color: C.text2, charSpacing: 1, breakLine: true, paraSpaceAfter: 4 } });
  runs.push({ text: heading, options: { fontSize: 24, bold: true, color: C.text1, breakLine: true, paraSpaceAfter: 6 } });
  runs.push({ text: body, options: { fontSize: bodySize, color: C.text2 } });
  s.addText(runs, { x: x + 0.25, y: y + 0.2, w: w - 0.5, h: h - 0.4, valign: "top", margin: 0, isTextBox: true, objectName: name + " text" });
}
function takeaway(s, text, y, h = 0.45, size = 20) {
  s.addText(text, { x: 0.6, y, w: 12.1, h, fontSize: size, bold: true, color: C.text1, margin: 0, valign: "top", isTextBox: true, objectName: "takeaway" });
}
function figure(s, file, x, y, w, h, alt) {
  s.addImage({ path: path.join(FIGS, file), x, y, w, h, altText: alt, objectName: file });
}
function banner(s, text, y, h = 0.85) {
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: 0.6, y, w: 12.1, h, rectRadius: 0.12, fill: { color: NAVY }, line: { type: "none" }, objectName: "lesson banner" });
  s.addText(text, { x: 0.9, y, w: 11.5, h, fontSize: 20, bold: true, color: C.background1, valign: "middle", margin: 0, isTextBox: true, objectName: "lesson text" });
}

// ---- 1 cover -------------------------------------------------------------------------------
pres.addSection({ title: "Problem and question" });
let s = pres.addSlide({ masterName: "TITLE_DARK", sectionTitle: "Problem and question" });
s.addText("COEN 6314 · APPLIED MACHINE LEARNING · FINAL PROJECT", { placeholder: "kicker" });
s.addText("Learning to set Raft’s batch size at runtime", { placeholder: "title" });
s.addText("Tabular Q-learning against a tuned fixed batch size and AIMD, trained and tested on a real cluster", { placeholder: "body" });
s.addText("Harunari Takata · individual project", { placeholder: "byline" });
s.addNotes(notes.cover);

// ---- 2 raft background ----------------------------------------------------------------------
s = content("Problem and question", "Background · Raft", "Raft keeps one log on three servers");
const BLUE = THEME.colors.accent1, ORANGE = THEME.colors.accent2;
function logRow(x, y, n, name) {
  for (let i = 0; i < n; i++) {
    s.addShape(pres.shapes.RECTANGLE, { x: x + i * 0.36, y, w: 0.3, h: 0.3, fill: { color: i === n - 1 ? ORANGE : BLUE }, line: { type: "none" }, objectName: `${name} entry ${i}` });
  }
}
function arrow(x, y, w, name) {
  s.addShape(pres.shapes.LINE, { x, y, w, h: 0, line: { color: "4A5568", width: 2, beginArrowType: "triangle", endArrowType: "triangle" }, objectName: name });
}
function label(text, x, y, w, name) {
  s.addText(text, { x, y, w, h: 0.32, fontSize: 14, bold: true, color: C.text2, align: "center", margin: 0, isTextBox: true, objectName: name });
}
// client
s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: 0.6, y: 3.1, w: 1.7, h: 1.3, rectRadius: 0.1, fill: { color: C.background2 }, line: { type: "none" }, objectName: "client box" });
s.addText([{ text: "Client", options: { fontSize: 20, bold: true, color: C.text1, breakLine: true } }, { text: "sends writes", options: { fontSize: 14, color: C.text2 } }],
  { x: 0.6, y: 3.1, w: 1.7, h: 1.3, align: "center", valign: "middle", margin: 0, isTextBox: true, objectName: "client text" });
arrow(2.3, 3.75, 1.0, "client arrow");
label("1 write", 2.3, 3.38, 1.0, "label write");
label("4 reply", 2.3, 3.82, 1.0, "label reply");
// leader
s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: 3.3, y: 1.75, w: 2.4, h: 4.0, rectRadius: 0.12, fill: tint(BLUE, 80), line: { color: C.accent1, width: 2 }, objectName: "leader box" });
s.addText("Leader", { x: 3.3, y: 1.95, w: 2.4, h: 0.45, fontSize: 22, bold: true, color: C.text1, align: "center", margin: 0, isTextBox: true, objectName: "leader title" });
logRow(3.63, 3.55, 5, "leader log");
s.addText("its log, flushed to disk (fsync)", { x: 3.45, y: 3.95, w: 2.1, h: 0.65, fontSize: 14, color: C.text2, align: "center", valign: "top", margin: 0, isTextBox: true, objectName: "leader caption" });
// followers
[["A", 1.75], ["B", 4.0]].forEach(([id, y]) => {
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: 7.1, y, w: 2.2, h: 1.75, rectRadius: 0.1, fill: { color: C.background2 }, line: { type: "none" }, objectName: "follower " + id });
  s.addText("Follower", { x: 7.1, y: y + 0.15, w: 2.2, h: 0.4, fontSize: 20, bold: true, color: C.text1, align: "center", margin: 0, isTextBox: true, objectName: "follower title " + id });
  logRow(7.33, y + 0.72, 5, "follower log " + id);
  s.addText("flush, then ack", { x: 7.1, y: y + 1.12, w: 2.2, h: 0.4, fontSize: 14, color: C.text2, align: "center", margin: 0, isTextBox: true, objectName: "follower caption " + id });
  arrow(5.7, y + 0.875, 1.4, "follower arrow " + id);
  label("2 entry", 5.7, y + 0.5, 1.4, "label entry " + id);
  label("3 ack", 5.7, y + 0.95, 1.4, "label ack " + id);
});
// steps
const steps = ["A client sends a write to the leader.",
  "The leader appends it to its log, flushes it to disk (fsync) and sends it to the followers.",
  "Each follower flushes it and acknowledges.",
  "Once a majority (2 of 3) has it, the write is committed and the leader replies."];
s.addText(steps.map((t, i) => ({ text: t, options: { bullet: { type: "number" }, breakLine: i < steps.length - 1, paraSpaceAfter: 10 } })),
  { x: 9.75, y: 1.75, w: 2.95, h: 4.0, fontSize: 16, color: C.text1, valign: "top", margin: 0, isTextBox: true, objectName: "raft steps" });
s.addText([{ text: "new write", options: { color: ORANGE, bold: true } }, { text: "  ·  ", options: { color: C.text2 } }, { text: "earlier entries", options: { color: BLUE, bold: true } }],
  { x: 3.3, y: 5.82, w: 6.0, h: 0.3, fontSize: 14, margin: 0, isTextBox: true, objectName: "log legend" });
banner(s, "Every write costs a disk flush and a network round trip. Batching lets many writes share them.", 6.2, 0.7);
s.addNotes(notes.raft);

// ---- 2 problem -----------------------------------------------------------------------------
s = content("Problem and question", "The problem", "The best batch size moves with the load");
const nodes = [
  ["Clients", "W writers", 1.7, false],
  ["Leader batcher", "flush at B requests or after 15 ms", 3.0, true],
  ["One fsync + one replication round", "to 2 followers, per batch", 3.4, false],
  ["Reply", "after a majority", 1.8, false],
];
let nx = 0.6;
nodes.forEach(([h, p, w, hot], i) => {
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: nx, y: 1.75, w, h: 1.25, rectRadius: 0.1, fill: hot ? tint(THEME.colors.accent1, 80) : { color: C.background2 }, line: hot ? { color: C.accent1, width: 2 } : { type: "none" }, objectName: "flow " + h });
  s.addText([{ text: h, options: { fontSize: 18, bold: true, color: C.text1, breakLine: true } }, { text: p, options: { fontSize: 14, color: C.text2 } }],
    { x: nx + 0.15, y: 1.8, w: w - 0.3, h: 1.15, valign: "middle", margin: 0, isTextBox: true, objectName: "flow text " + i });
  nx += w;
  if (i < nodes.length - 1) {
    s.addShape(pres.shapes.RIGHT_ARROW, { x: nx + 0.15, y: 2.2, w: 0.45, h: 0.35, fill: { color: C.accent6 }, line: { type: "none" }, objectName: "flow arrow " + i });
    nx += 0.75;
  }
});
card(s, "heavy", 0.6, 3.35, 5.9, 2.2, THEME.colors.accent1, "Heavy load", "Large B wins", "One fsync and one round serve many writes, so throughput rises.");
card(s, "light", 6.8, 3.35, 5.9, 2.2, THEME.colors.accent2, "Light load", "Large B hurts", "The batch never fills, so every request waits for the 15 ms timer.");
banner(s, "The load changes at runtime, so any fixed B is wrong for part of the time.", 5.9);
s.addNotes(notes.problem);

// ---- 3 question ----------------------------------------------------------------------------
s = content("Problem and question", "Question and success criteria", "Can Q-learning beat a tuned B and AIMD?");
s.addText("BASELINES", { x: 0.6, y: 1.65, w: 5.9, h: 0.35, fontSize: 13, bold: true, color: C.text2, charSpacing: 1, margin: 0, isTextBox: true });
s.addText("SUCCESS, FIXED IN ADVANCE", { x: 6.8, y: 1.65, w: 5.9, h: 0.35, fontSize: 13, bold: true, color: C.text2, charSpacing: 1, margin: 0, isTextBox: true });
card(s, "baseline 1", 0.6, 2.05, 5.9, 1.75, THEME.colors.accent3, null, "1 · Best fixed B", "Try six values on training runs, keep the one with the fewest violations: B = 256.");
card(s, "baseline 2", 0.6, 3.95, 5.9, 1.75, THEME.colors.accent2, null, "2 · AIMD", "Halve B when p99 > 50 ms; double it when p99 < 40 ms and requests wait.");
card(s, "criterion a", 6.8, 2.05, 5.9, 1.75, THEME.colors.accent1, null, "(a) Fewer violations", "Fewer seconds over 50 ms than the best fixed B.");
card(s, "criterion b", 6.8, 3.95, 5.9, 1.75, THEME.colors.accent1, null, "(b) At least AIMD’s throughput", "At an equal or lower share of violating seconds.");
s.addText("A second violates the target when the client-side p99 of that second exceeds 50 ms, or when no request completes.",
  { x: 0.6, y: 6.0, w: 12.1, h: 0.45, fontSize: 16, color: C.text2, margin: 0, isTextBox: true });
s.addNotes(notes.question);

// ---- 4 system ------------------------------------------------------------------------------
pres.addSection({ title: "Data and approach" });
s = content("Data and approach", "Data", "No dataset, so I built the control loop into my Raft");
card(s, "runtime B", 0.6, 1.7, 3.83, 2.3, THEME.colors.accent1, "Control", "Runtime B", "An HTTP endpoint sets B while the leader runs.");
card(s, "stats", 4.74, 1.7, 3.83, 2.3, THEME.colors.accent1, "Observation", "Per-second stats", "Queue length, replies, leader p99 and fsync time.");
card(s, "client", 8.88, 1.7, 3.83, 2.3, THEME.colors.accent1, "Load", "Scheduled client", "W closed-loop writers; logs client p99 every second.");
const stats = [["3 + 1 VMs", "3 replicas and 1 client, 4 vCPUs each, one LAN"], ["0.2 ms", "fsync on the log disk; 0.6 ms round trips"],
  ["2,237", "training transitions from 16 runs"], ["1 step = 1 s", "of real cluster time, so data are scarce"]];
stats.forEach(([n, l], i) => {
  const x = 0.6 + i * 3.1;
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y: 4.45, w: 2.85, h: 1.85, rectRadius: 0.1, fill: { color: C.background2 }, line: { type: "none" }, objectName: "stat " + i });
  s.addText([{ text: n, options: { fontSize: 30, bold: true, color: C.text1, breakLine: true, paraSpaceAfter: 6 } }, { text: l, options: { fontSize: 15, color: C.text2 } }],
    { x: x + 0.2, y: 4.6, w: 2.45, h: 1.55, valign: "top", margin: 0, isTextBox: true, objectName: "stat text " + i });
});
s.addNotes(notes.system);

// ---- 6 approach ----------------------------------------------------------------------------
s = content("Data and approach", "Approach · the decision problem", "Q-learning: one decision per second");
const defs = [["State", "Queue length (10 log2 bins) × log2 B (11) × leader p99 < 25 / 25–50 / > 50 ms: 330 states", 1.25],
  ["Action", "Halve, keep or double B (1 to 1,024)", 0.9],
  ["Reward", "Throughput / 5,000 − penalty for p99 above 50\u00A0ms, measured over the next second", 1.25]];
let dy = 1.75;
defs.forEach(([k, v, h], i) => {
  s.addText(k.toUpperCase(), { x: 0.6, y: dy + 0.05, w: 1.6, h: 0.35, fontSize: 13, bold: true, color: C.text2, charSpacing: 1, margin: 0, isTextBox: true, objectName: "def key " + i });
  s.addText(v, { x: 2.3, y: dy, w: 5.7, h: h - 0.15, fontSize: 20, color: C.text1, valign: "top", margin: 0, isTextBox: true, objectName: "def value " + i });
  dy += h;
  s.addShape(pres.shapes.LINE, { x: 0.6, y: dy - 0.08, w: 7.4, h: 0, line: { color: "D9DDE3", width: 1 }, objectName: "def rule " + i });
});
card(s, "q table", 8.4, 1.75, 4.3, 3.4, THEME.colors.accent1, "What it learns", "A table of values",
  "330 states × 3 actions = 990 cells. Each cell estimates the reward to expect from that action in that state, now and over the next seconds.\n\nThe policy picks the action with the highest value.");
banner(s, "No labelled data: the agent learns only from the rewards that follow actions on the real cluster.", 5.6, 0.8);
s.addNotes(notes.approach);

// ---- 6b training ---------------------------------------------------------------------------
s = content("Data and approach", "Approach · training", "How the agent was trained");
s.addText("EVERY SECOND", { x: 0.6, y: 1.65, w: 5.4, h: 0.35, fontSize: 13, bold: true, color: C.text2, charSpacing: 1, margin: 0, isTextBox: true });
const loop = [["Observe", "the state s: queue, B, leader p99"],
  ["Act", "best action in the table, or a random one with probability ε"],
  ["Wait one second", "receive the reward r and the next state s′"],
  ["Update", "only the cell Q(s, a)"]];
loop.forEach(([h, t], i) => {
  const y = 2.05 + i * 0.95;
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: 0.6, y, w: 5.4, h: 0.72, rectRadius: 0.1, fill: tint(THEME.colors.accent1, 85), line: { type: "none" }, objectName: "loop box " + i });
  s.addText([{ text: h + "  ", options: { bold: true, color: C.text1 } }, { text: t, options: { color: C.text2 } }],
    { x: 0.8, y, w: 5.0, h: 0.72, fontSize: 16, valign: "middle", margin: 0, isTextBox: true, objectName: "loop text " + i });
  if (i < loop.length - 1) s.addShape(pres.shapes.DOWN_ARROW, { x: 3.15, y: y + 0.74, w: 0.3, h: 0.19, fill: { color: C.accent6 }, line: { type: "none" }, objectName: "loop arrow " + i });
});
s.addText("Q(s,a) ← Q(s,a) + 0.1 · [ r + 0.9 · max Q(s′,·) − Q(s,a) ]", { x: 0.6, y: 5.95, w: 5.4, h: 0.45, fontSize: 16, bold: true, color: C.text1, margin: 0, isTextBox: true, objectName: "update rule" });
s.addText("TRAINING, THEN TEST", { x: 6.6, y: 1.65, w: 6.1, h: 0.35, fontSize: 13, bold: true, color: C.text2, charSpacing: 1, margin: 0, isTextBox: true });
const phases = [["Online learning", "10 runs on the cluster, one shared table. Each run: W = 1 to 1,024 in random order; ε falls from 1.0 to 0.1."],
  ["Add the baseline runs", "Q-learning is off-policy, so the 6 fixed-B runs count too: 2,237 transitions in all."],
  ["Replay", "200 passes over all transitions in random order give the final table."],
  ["Freeze and test", "ε = 0, no learning. Held-out loads never seen in training; 3 repetitions."]];
phases.forEach(([h, t], i) => {
  const y = 2.05 + i * 1.12;
  s.addShape(pres.shapes.OVAL, { x: 6.6, y: y + 0.02, w: 0.5, h: 0.5, fill: { color: i === 3 ? THEME.colors.accent3 : NAVY }, line: { type: "none" }, objectName: "phase dot " + i });
  s.addText(String(i + 1), { x: 6.6, y: y + 0.02, w: 0.5, h: 0.5, fontSize: 18, bold: true, color: C.background1, align: "center", valign: "middle", margin: 0, isTextBox: true, objectName: "phase number " + i });
  s.addText([{ text: h, options: { fontSize: 18, bold: true, color: C.text1, breakLine: true, paraSpaceAfter: 2 } }, { text: t, options: { fontSize: 15, color: C.text2 } }],
    { x: 7.3, y, w: 5.4, h: 1.0, valign: "top", margin: 0, isTextBox: true, objectName: "phase text " + i });
});
s.addNotes(notes.training);

// ---- 7 results -----------------------------------------------------------------------------
pres.addSection({ title: "Results and errors" });
s = content("Results and errors", "Results · held-out pattern, mean of 3 repetitions", "Most throughput, but not fewer violations");
const hdr = (t, a) => ({ text: t, options: { bold: true, fill: { color: "EEF1F5" }, align: a } });
const td = (t, a, best, fill) => ({ text: t, options: { align: a, bold: !!best, fill: best ? { color: fill } : undefined } });
const rows = [
  [hdr("Policy", "left"), hdr("Seconds over 50 ms", "right"), hdr("Writes/s", "right")],
  [td("Q-learning", "left"), td("45.2%", "right"), td("2,208 (best)", "right", true, "DCEAFB")],
  [td("Best fixed B = 256", "left"), td("39.3% (best)", "right", true, "DCF1E9"), td("1,977", "right")],
  [td("AIMD", "left"), td("45.2%", "right"), td("1,474", "right")],
  [td("B = 1", "left"), td("45.2%", "right"), td("1,881", "right")],
  [td("B = 1024", "left"), td("44.9%", "right"), td("1,727", "right")],
];
s.addTable(rows, { x: 0.6, y: 1.75, w: 7.4, colW: [3.2, 2.4, 1.8], rowH: 0.55, fontSize: 18, color: C.text1, border: { type: "solid", pt: 1, color: "D9DDE3" }, valign: "middle", objectName: "results table" });
function verdict(name, y, met, text) {
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: 8.4, y, w: 4.3, h: 1.6, rectRadius: 0.12, fill: { color: C.background2 }, line: { type: "none" }, objectName: name + " card" });
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: 8.65, y: y + 0.2, w: 1.35, h: 0.4, rectRadius: 0.2, fill: { color: met ? "E3F5EE" : "FBE7E6" }, line: { type: "none" }, objectName: name + " pill" });
  s.addText(met ? "Met" : "Not met", { x: 8.65, y: y + 0.2, w: 1.35, h: 0.4, fontSize: 14, bold: true, color: met ? "0B6B50" : "9B1C1C", align: "center", valign: "middle", margin: 0, isTextBox: true, objectName: name + " pill text" });
  s.addText(text, { x: 8.65, y: y + 0.7, w: 3.85, h: 0.8, fontSize: 17, color: C.text1, valign: "top", margin: 0, isTextBox: true, objectName: name + " text" });
}
verdict("criterion a", 1.75, false, "(a) Fewer violations than the best fixed B: 45.2% vs 39.3%.");
verdict("criterion b", 3.6, true, "(b) Same violations as AIMD, with 50% more throughput.");
takeaway(s, "Four of five policies sit at exactly 45.2%. That number is a clue.", 5.9);
s.addNotes(notes.results);

// ---- 8 by level ----------------------------------------------------------------------------
s = content("Results and errors", "Results by load level", "Two regimes: light load and overload");
takeaway(s, "Light load (W ≤ 24): Q-learning serves 2.9× more than B = 256. Overload (W ≥ 96): everyone violates; B = 256 serves the most.", 1.55, 0.75, 18);
figure(s, "s_by_level.png", 0.6, 2.3, 12.1, 4.73, "Bar charts by held-out load level: violations near 100% for every policy at W of 96 and above; Q-learning has the highest throughput at W up to 24, best fixed B = 256 at W of 96 and above.");
s.addNotes(notes.bylevel);

// ---- 9 errors ------------------------------------------------------------------------------
s = content("Results and errors", "Error examples", "One run, second by second: one success, two failures");
figure(s, "s_errors.png", 1.25, 1.6, 10.85, 5.23, "Time series of one held-out run: clients, batch size chosen by Q-learning, best fixed B = 256 and AIMD, and client p99. Q-learning drops to B = 1 at light load and alternates between 4 and 8 under overload; AIMD falls to B = 1 under overload.");
s.addNotes(notes.errors);

// ---- 10 headroom ---------------------------------------------------------------------------
pres.addSection({ title: "Insights" });
s = content("Insights", "Insight 1 · training runs with fixed B", "The load, not B, decides violations");
takeaway(s, "An oracle picking the best fixed B for each load level: 38.3% vs 39.1% for the best single B.", 1.55);
figure(s, "s_headroom.png", 1.0, 2.1, 11.3, 4.31, "Heat maps of fixed-B training runs: violations are 0 to 17% up to 32 clients and 100% from 128 clients for every B; throughput at light load depends on B by up to 10 times.");
takeaway(s, "Under 1 point of room for any controller. The room is in throughput at light load: up to 10×.", 6.55);
s.addNotes(notes.headroom);

// ---- 11 traps ------------------------------------------------------------------------------
s = content("Insights", "Insight 2 · the learned Q table", "A few noisy cells trap the agent");
takeaway(s, "The signal exists: after a doubling, next-second throughput +229 writes/s (keep +70, halve −127).", 1.55);
figure(s, "s_policy_map.png", 1.25, 2.1, 10.8, 4.32, "Greedy action of the learned Q table per state. At light load it mostly halves; under overload it mostly doubles, but in the top row the cell for B = 4 says double and the cell for B = 8 says halve, marked as a trap.");
takeaway(s, "Each cell is learned alone, and the median state was seen only 8 times.", 6.55);
s.addNotes(notes.traps);

// ---- 12 v2 ---------------------------------------------------------------------------------
s = content("Insights", "Second iteration · same data, new load ramp", "v2: sharing evidence removes the trap");
takeaway(s, "v2 reaches B = 1,024 at the peak (2,977 vs 2,968 writes/s for B = 256); highest throughput and reward overall; violations unchanged (40.4% vs 40.0%).", 1.55, 0.75, 18);
figure(s, "s_ramp.png", 1.9, 2.35, 9.5, 4.58, "Time series on a gradual load ramp from 5 to 640 clients and back: the smoothed v2 policy raises B to 1024 at the peak and lowers it back to 1; v1 ends at B = 1024 at low load; AIMD falls to B = 1 under overload.");
s.addNotes(notes.v2);

// ---- 13 conclusion -------------------------------------------------------------------------
s = pres.addSlide({ masterName: "CLOSING_DARK", sectionTitle: "Insights" });
s.addText("CONCLUSION", { placeholder: "kicker" });
s.addText("Main insight and limitations", { placeholder: "title" });
s.addText("What I learned", { x: 0.6, y: 1.75, w: 6.9, h: 0.5, fontSize: 24, bold: true, color: "7FB2F0", margin: 0, isTextBox: true });
const learned = ["Measure the headroom of the success metric before training: here it was under 1 point.",
  "Tabular RL failed through a few wrong cells, not on average; sharing evidence fixed it without new data.",
  "Latency-triggered AIMD has positive feedback under closed-loop overload."];
s.addText(learned.map((t, i) => ({ text: t, options: { bullet: { type: "number" }, breakLine: i < learned.length - 1, paraSpaceAfter: 10 } })),
  { x: 0.6, y: 2.35, w: 6.9, h: 3.4, fontSize: 20, color: "E6ECF5", valign: "top", margin: 0, isTextBox: true, objectName: "lessons" });
s.addText("Limitations", { x: 8.1, y: 1.75, w: 4.6, h: 0.5, fontSize: 24, bold: true, color: "7FB2F0", margin: 0, isTextBox: true });
const limits = ["One cluster, writes only, closed-loop clients", "3 repetitions per policy", "v2 is one post-hoc iteration", "Reward uses leader-side latency"];
s.addText(limits.map((t, i) => ({ text: t, options: { bullet: true, breakLine: i < limits.length - 1, paraSpaceAfter: 10 } })),
  { x: 8.1, y: 2.35, w: 4.6, h: 3.4, fontSize: 20, color: "C9D6EA", valign: "top", margin: 0, isTextBox: true, objectName: "limitations" });
s.addText("Thank you.", { x: 0.6, y: 6.2, w: 6, h: 0.6, fontSize: 28, bold: true, color: C.background1, margin: 0, isTextBox: true });
s.addNotes(notes.insight);

(async () => {
  await pres.writeFile({ fileName: OUT });
  await applyTheme(OUT, THEME);
  console.log("wrote", OUT);
})();
