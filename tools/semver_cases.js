// Makes tests/semver_cases.json: random ranges, and the version npm's own code picks for each.
// node tools/semver_cases.js <npm folder>/node_modules/semver > tests/semver_cases.json
const semver = require(require("path").resolve(process.argv[2]));

const any = (list) => list[Math.floor(Math.random() * list.length)];
const number = () => any([0, 0, 1, 1, 2, 3, 10]);
const tail = () => any(["", "", "", "-0", "-alpha", "-beta.2", "-beta.10", "-rc.1.x", "-1a", "+b.1"]);
const version = () => `${number()}.${number()}.${number()}${tail()}`;
const part = () =>
  any([version(), version(), `v${version()}`, "*", `${number()}`, `${number()}.${number()}`, `${number()}.${number()}.x`]);
const test = () => any(["", "^", "~", ">=", "<=", ">", "<", "=", "^ ", ">= "]) + part();
const set = () => any([test(), test(), `${test()} ${test()}`, `${part()} - ${part()}`]);
const range = () => any([set(), set(), `${set()} || ${set()}`]);

const cases = [];
while (cases.length < 400) {
  const versions = [...new Set(Array.from({ length: 8 }, version))];
  const wanted = range();
  const answer = semver.maxSatisfying(versions, wanted, { loose: true });
  // versions that differ only in the build part are equal, and either is right
  const same = versions.filter((each) => answer && semver.compare(each, answer) === 0);
  if (same.length < 2) cases.push([wanted, versions, answer]);
}
console.log(`[\n${cases.map((each) => JSON.stringify(each)).join(",\n")}\n]`);
