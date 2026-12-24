# Options and limits

## Options

| Option | Default | Meaning |
|---|---|---|
| `--runs` | 11 | Rounds that count. One more warms up. At least 6 |
| `--min-gain` | 5 | Percent of time the change must save |
| `--max-memory` | 10 | Percent of extra memory that is still acceptable |
| `--file` | none | A result file, relative to each copy, to compare too. Repeatable |
| `--ignore` | none | A regex to leave out of the output, such as `took \d+ ms`. Repeatable |
| `--timeout` | 300 | Seconds before one run counts as failed |
| `--json` | off | Print every run as JSON |

A comparison takes about three times `--runs` times the length of the command.
Choose the limits before the first run.

## How it decides

Checks happen in this order, and the first one that fails gives the verdict:

1. Every run ends with exit code 0 and writes its result files.
2. The old version gives the same output every time.
3. The new version gives that output too.
4. The middle saving is larger than the noise.
5. Even the low end of the 95% range saves at least `--min-gain`.
6. The saving is at least 0.8 ms, the floor that `measure-first` uses.
7. The extra memory stays within `--max-memory`.

Each new run is compared with the two old runs of the same round, so slow
changes in the machine affect both sides. The range comes from the sorted
rounds: with 11 rounds it runs from the second to the tenth. It does not assume
that run times follow a bell curve.

The noise is the same range for the two old runs, taken at its far end.

## Limits

- It times the whole command, including start-up. If start-up takes most of the
  time, use a larger input.
- It compares standard output and the files you name. Other effects, such as a
  database write, are not seen. Cover them with tests.
- Memory on Windows covers the command and the processes it starts. On Linux and
  macOS it is the largest single process, so memory moved to workers can be missed.
- Linux counts the script's own memory, about 20 MB, as the start value of the
  command. Smaller commands all show that number. Start the script by itself and
  not from inside a large program.
- A result holds for this machine and this input. Try a second input before you
  make a general claim.
- The command runs with your permissions. A copy is not a sandbox.

## When the noise is too high

Close other programs, plug in the laptop, use a larger input, or raise `--runs`.
Then start one new comparison and report that you did.
