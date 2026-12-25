- Fixed: `eval --estimate` priced a whole study as one long prompt, so some
  models looked up to five times too expensive. It now prices each call.
