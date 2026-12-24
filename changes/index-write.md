- Fixed: on Windows, writing the skill index could fail with "Access is denied" while
  another program was reading or writing it. It now waits up to ten seconds for a free moment.
