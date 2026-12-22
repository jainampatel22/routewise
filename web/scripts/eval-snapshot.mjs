// Copies the latest eval, seeded-bug and drill results into the web app, so the landing page shows
// the numbers from the last real run. Run by `make eval` and `make drill`.
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..", "..");
const read = (p) => (existsSync(join(root, p)) ? JSON.parse(readFileSync(join(root, p), "utf8")) : null);
const drill = read("docs/drill/timeline-down.json");
const snapshot = {
  evals: read("evals/results/summary.json"),
  seededBugs: read("evals/results/seeded_bugs.json"),
  drill: drill ? drill.summary : null,
};
writeFileSync(join(root, "web", "lib", "eval-snapshot.json"), JSON.stringify(snapshot, null, 1) + "\n");
console.log("wrote web/lib/eval-snapshot.json");
