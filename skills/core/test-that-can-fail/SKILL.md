---
name: test-that-can-fail
description: "Add a unit test for one behaviour and see it fail for the right reason before trusting it. Use when asked to write tests, raise test coverage or cover a bug fix, or when passing tests let a bug through."
version: 0.1.0
license: MIT
author: Youcisla Swarm Contributors
status: active
source: local
effects: [read, write, run]
---

# A Test That Can Fail

A test that has never failed has proven nothing. It may not even run the code.

## Procedure

### 1 - Name one behaviour

Put it in the test's name: what goes in and what must come out, such as
`test_refund_cannot_exceed_the_payment`. If you need "and", make two tests.

### 2 - Test from the outside

Call what users or other code call, and check the result they would see. Use the
project's own test style and helpers. Replace only what is slow, paid or outside
your control, such as the network or the clock.

### 3 - See it fail

- **New behaviour:** run the test before the code exists.
- **Bug fix:** run it on the code without the fix.
- **Existing code:** break the code on purpose, run the test, and undo the break.

The message must name the missing behaviour. An import error or a typo is not the
right reason.

### 4 - Make it pass, and run its neighbours

Make the smallest change that passes. Then run the other tests of that part.

### 5 - Add the edges that matter

Choose from: empty, one, many, the limit and one past it, wrong type, repeated
call. Add only the ones that could really break.

## Example

```python
def test_refund_cannot_exceed_the_payment():
    payment = Payment(amount=50)
    with pytest.raises(RefundTooLarge):
        payment.refund(51)
```

```text
Without the check:  Failed: DID NOT RAISE RefundTooLarge   (the right reason)
With the check:     1 passed
```

## Anti-patterns

- Checking that a mock was called, when the result could be checked.
- Copying the formula from the code into the test. Both are then wrong together.
- Making the check weaker, or skipping the test, to get a green run.
- Tests that need another test to run first, or that wait a fixed time.

## Composes With

- `find-the-cause` gives the failing case for a bug.
- `e2e-test-strategy` decides what deserves a browser test.

## Verification Checklist

- [ ] Each new test was seen failing, for the reason in its name.
- [ ] Code that was broken on purpose is back as it was.
- [ ] The tests of that part pass.
- [ ] No existing check was made weaker.
