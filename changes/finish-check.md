- Added: a finish check. For a task you give with `/af`, Claude is sent back when it stops without a passing
  check after its edits, and once more to try to break its own work. `/work-map finish on` does this for
  every message, and `finish off` never. It holds a message at most three times.
- Changed: `plan-then-act` and `/af` no longer treat passing tests as the end. They ask for proof of each part
  of the request and for one attempt to break the result.
- Fixed: the work map counted `pytest | tail` as passed when tests had failed. It now reads the totals in the
  output, and says that the result is not known when there are none.
- Fixed: the work map no longer counts a command that only names a test runner, such as `pip install pytest` or
  `pytest --version`, as a check.
