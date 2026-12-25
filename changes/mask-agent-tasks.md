- Security: the work map now hides secrets in the task of an agent, as the docs
  said. A name or an answer is checked for secrets before it is shortened, so a
  key that is cut in the middle no longer shows its first part.
- Fixed: a short replay takes about 20 seconds, as a long one does, and no
  longer ends after two or three.
