"""app/ui/index.html itself in headless Chromium, driven over its DevTools pipe by real keys, clicks and the browser's own undo: DRIVER, which
the tests of the page share, each with its steps in __STEPS__ and only what the page asks of Tauri stood in for."""

DRIVER = r"""import {spawn} from "node:child_process";
const {chrome, args, page, standIn} = JSON.parse(process.argv[2]);
const child = spawn(chrome, args, {stdio: ["ignore", "ignore", "inherit", "pipe", "pipe"]});
child.on("exit", code => { console.error(`Chromium ended early: ${code}`); process.exit(1); });
const asked = new Map(); let last = 0, left = "", session;
child.stdio[4].setEncoding("utf8").on("data", data => {
  const parts = (left + data).split("\0"); left = parts.pop();
  for (const {id, result, error} of parts.map(part => JSON.parse(part))) {
    if (!asked.has(id)) continue;
    const {yes, no} = asked.get(id); asked.delete(id);
    error ? no(new Error(error.message)) : yes(result);
  }
});
const cdp = (method, params = {}) => new Promise((yes, no) => {
  asked.set(++last, {yes, no});
  child.stdio[3].write(JSON.stringify({id: last, method, params, sessionId: session}) + "\0");
});
const js = async expression => {
  const {result, exceptionDetails: bad} = await cdp("Runtime.evaluate", {expression, awaitPromise: true, returnByValue: true});
  if (bad) throw new Error(`${expression}: ${bad.exception?.description ?? bad.text}`);
  return result.value;
};
const until = async expression => {
  for (const end = Date.now() + 60000; !await js(expression);) {
    if (Date.now() > end) throw new Error(`never came true: ${expression}; the page: ${await js("document.body.innerText")}`);
    await new Promise(done => setTimeout(done, 20));
  }
};
const FIELD = 'document.querySelector(".give input")';
const value = () => js(`${FIELD}.value`), chip = () => js('document.querySelector(".give button.to").firstChild.textContent.trim()');
const calls = () => js("window.calls"), said = text => until(`document.querySelector("#main").innerHTML.includes(${JSON.stringify(text)})`);
const press = async selector => {
  const at = await js(`(() => { const b = document.querySelector(${JSON.stringify(selector)}).getBoundingClientRect();
    return {x: b.x + b.width / 2, y: b.y + b.height / 2}; })()`);
  for (const type of ["mousePressed", "mouseReleased"]) await cdp("Input.dispatchMouseEvent", {type, ...at, button: "left", clickCount: 1});
};
const key = async (key, code, more = {}) => {
  await cdp("Input.dispatchKeyEvent", {type: more.text ? "keyDown" : "rawKeyDown", key, code: key, windowsVirtualKeyCode: code, ...more});
  await cdp("Input.dispatchKeyEvent", {type: "keyUp", key, code: key, windowsVirtualKeyCode: code});
};
const enter = more => key("Enter", 13, {text: "\r", ...more}), write = text => cdp("Input.insertText", {text});
const all = () => key("a", 65, {commands: ["selectAll"]}), undo = () => key("z", 90, {commands: ["undo"]});
const escape = () => key("Escape", 27);
const clear = async () => { await all(); await key("Backspace", 8, {commands: ["deleteBackward"]}); };
const reply = async (line, how, text) => { await js(`window.reply(${JSON.stringify(line)}, "${how}", ${JSON.stringify(text)})`); };
const pick = async ceo => { await press(".give button.to"); await press(`.chooser .ch[data-ceo="${ceo}"]:not([data-member])`); await press(".give input"); };

const {targetId} = await cdp("Target.createTarget", {url: "about:blank"});
session = (await cdp("Target.attachToTarget", {targetId, flatten: true})).sessionId;
await cdp("Page.enable");
await cdp("Page.addScriptToEvaluateOnNewDocument", {source: standIn});
await cdp("Page.navigate", {url: page});
await until(`!!${FIELD}`);
const got = await (async () => { __STEPS__ })();
process.stdout.write(JSON.stringify(got), () => { child.removeAllListeners("exit"); child.once("exit", () => process.exit(0)); child.kill("SIGKILL"); });
"""
