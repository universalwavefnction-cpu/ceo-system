# CEO system

A project-management tool for people who run many projects alone. Its project manager is an AI CEO.

Spend your best hours in one deep session: say what you want, sign the plan, and the CEO files many orders at once.
Over the next two or three days it runs them without you, and you watch every project from above in the CEO app.
Standard-library Python on your machine, on your own Claude Code or Codex plan. Merges need GitHub.

![The CEO app: every project, its plan, what landed and what waits for you](docs/board.png)

## How it works

1. **One deep session.** You and the CEO turn what you want into an intent you sign and a plan: stages in order,
   the orders each stage needs, and a proof for each. Your quality hours go here, and only here.
2. **Days without you.** The CEO runs the orders. A test fails first, one agent builds the change, a fresh one
   reviews it, and nothing merges until the test passes again. It brings you only what is yours to decide.
3. **The bird's-eye view.** The app shows every project at once: its stage, what landed, what waits for you.
   `ceo.py score` reads each week from git: defects that escaped, your touches per merge, what agents cost.

## Install and try it

```bash
git clone https://github.com/universalwavefnction-cpu/ceo-system ~/ceo-system && ~/ceo-system/install.sh
ceo try
```

The installer checks for Python 3.10 or newer, git, a logged-in GitHub CLI and Claude Code or Codex, names each fix
for what is missing, installs no package, edits no shell file and links one command, ceo. The try asks first, then
makes a private GitHub repository with one ready-made order, a hello file, and you watch it go from failing test to
merge. It ends with the line that undoes it all. Where it can wall Claude in, it runs behind the wall; else it asks.

## Your projects, and the app

```bash
ceo my-app                                                      # a folder, a repository, a private GitHub copy, a CEO
cd ~/dev/my-app && python3 ~/ceo-system/ceo.py tick --every 60  # in another terminal: the loop that runs its orders
cp ~/ceo-system/tools/fleet.example.json ~/.ceo/fleet.json      # then name your own projects in it
python3 ~/ceo-system/tools/fleet.py pull                        # each project's status, into ~/.ceo/board
```

`ceo my-app` never sets up your home folder, and touches a repository with history only on your yes. The tick runs
until you stop it, one CEO a project, as many as you run. Download the signed Mac app from the latest release, or
build it with `tools/app.sh`. It and its SwiftBar menu bar read only `~/.ceo/board`;
`tools/fleet.py install ~/Library/LaunchAgents` writes the job that keeps that folder fresh.

## What happens on day one

- Agents act without asking. The default worker runs Claude Code with its permission prompts off, and with no wall.
- From 02:00 to 06:00 a reader hunts bugs and files each one it proves; `night = ""` stops all but the lessons tidy.
- A failed review gets a fix the kernel files itself, three tries at most. Only the merge step writes code to main;
  the kernel also records ideas, bug reports and its own orders there.
- The CEO files orders itself, under an intent you sign, and asks you three things only: your signature on an intent,
  money, and a new version going live on a server. It never starts work you cut, never loads the background service
  it writes for you, and never hands your Anthropic key, token or base URL to a model unless you name them.

Read on: [every command](REFERENCE.md), [other agents](HARNESSES.md), [the CEO's rules](CEO.md), [writing an
order](orders/README.md), [MIT license](LICENSE).
