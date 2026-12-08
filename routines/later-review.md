This is a later round of its order. The review before this one read the whole work at <head> and judged it as the
order asks. Judge only what changed since then: the commits `git log --ancestry-path <head>..HEAD`, which leave out
what main brought in. The whole tree is still here to read and run, and the order's done-when still runs in full.

A finding counts only when this change makes it true: the change's own lines are wrong; it leaves a finding the
order lists or its done-when replays, or another case of that same fault, unfixed; or it breaks behaviour that held
at <head>, anywhere in the tree. Run each finding's command on <head> too, in a second checkout under `.git/`
(`git worktree add .git/earlier <head>`): a command that fails there for the same reason shows a fault that held
before this change, which counts only as another case of a finding the order lists. Any other fault that held at
<head> goes into the summary as an idea, never into findings. Raise no finding the order already lists: its
done-when replays each.

Only what matters blocks. A finding counts when a real use reaches it: an input the order's Goal names, or what this
kernel meets in its own work (its own files and records, its own commands, a slow or busy machine, a network or a
process that fails, two of its own steps at once). A case made only to break the code, such as a control byte, an
emoji or a shell character in a path, a number past any real size, a title of one invisible character, or a signal
no part of the kernel sends, goes into the summary as an idea, never into findings.
