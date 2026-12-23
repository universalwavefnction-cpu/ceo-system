# CEO system

Autonomous planning and execution for complex software work. You say what you want; an AI CEO plans it, files
the orders, decides every fork itself, and runs build, review and merge for days without you.
Standard-library Python on your own machines, on your Claude Code or Codex plan (Gemini and others as builders or
reviewers). Merges need GitHub.

![The CEO app: one calm line per project, its percent and how fresh it is](docs/board.png)

## How it works

1. **One intent.** You state the outcome, the proof and the limits, in one session. The CEO turns it into a map of
   steps and plans of orders, each order a prompt with a test that fails today and passes only when the work is real.
2. **The CEO decides.** Builders, reviewers and deciders run as separate agents, often from different vendors. A
   failed review gets a fix round; a stuck order is cut, revised or split by the CEO, never parked for you. Only a
   harmful finding holds a merge. Every state has a deadline and a mover, so nothing waits forever.
3. **A chancellery.** Each CEO keeps headless staff it declares itself, a scribe, a researcher, an architect, run on
   schedule or by one line, each run recorded. A guard outside the tick restarts what went silent.
4. **Only three things reach you:** a `taste` pick with its picture, a `blocker` only you can remove (a login, a
   payment), and your `try` of a finished build the CEO has already run itself. The count it shows is checked.

## Install and try it

```bash
git clone https://github.com/universalwavefnction-cpu/ceo-system ~/ceo-system && ~/ceo-system/install.sh
ceo try
```

The installer checks for Python 3.10 or newer, git, a logged-in GitHub CLI and Claude Code or Codex, names each fix
for what is missing, installs no package, edits no shell file and links one command, ceo. The try asks first, then
makes a private GitHub repository with one ready-made order, a hello file, and you watch it go from failing test to
merge. It ends with the line that undoes it all.

## Your projects, and the app

```bash
ceo my-app                                                      # a folder, a repository, a private GitHub copy, a CEO
cd ~/dev/my-app && python3 ~/ceo-system/ceo.py tick --every 60  # the loop that runs its orders; a server works too
python3 ~/ceo-system/ceo.py tell "make the export twice as fast"  # one line to the project's CEO
cp ~/ceo-system/tools/fleet.example.json ~/.ceo/fleet.json && python3 ~/ceo-system/tools/fleet.py pull
```

The CEO app (signed, for the Mac; or `tools/app.sh`) shows one line per project: its percent, how fresh it is, what
waits for you. From it you talk to a CEO, by voice too (English or Russian, macOS 26), or to one of its staff, drop a
pin on anything you see, and open a finished build to try. A SwiftBar menu bar reads the same board.

## What happens on day one

- Agents act without asking. The default worker runs Claude Code with its permission prompts off, and with no wall.
- A quota floor holds new starts on a spent account; deciders and reviewers can move to another vendor.
- From 02:00 to 06:00 a reader hunts bugs and files each one it proves, with a script that fails on main.
- It installs a fix to a live client service only with the gate green, the service idle and a rollback ready, and
  tells you after. It never starts work you cut, and never hands your keys or tokens to a model unless you name them.

Read on: [every command](REFERENCE.md), [other agents](HARNESSES.md), [the CEO's rules](CEO.md), [writing an
order](orders/README.md), [MIT license](LICENSE).
