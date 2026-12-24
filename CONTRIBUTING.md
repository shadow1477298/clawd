# Helping

- **Try him and tell us.** Reports from real Windows and Mac computers help most: microphone, speakers, several screens, unusual scaling.
- **Small pull requests** are easiest to take. Run `tests/test_clawd.py` first; GitHub then tries him on all three systems.
- What differs between systems goes in `clawd/desk.py` or the `Glass` classes in `clawd/app.py`, nowhere else.
- Three things stay as they are: nothing listens in the background, he asks before he changes something, and he never handles anyone's sign-in.
