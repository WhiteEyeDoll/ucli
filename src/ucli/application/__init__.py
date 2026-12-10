"""The application every front end shares: the configuration directory's
files, saved profiles and their API keys, connecting to a console and the
site a command works on, a resource as a file holds it, and creating,
changing, and deleting one, confirmed.

What only a front end can do, such as asking a person or running their
editor, reaches the application as callbacks, and its entry points that reach
a console are coroutines, which a front end runs in its own event loop.

Library code, not part of the documented library API in v0.1
(docs/design/architecture.md). It imports no front end, and no Typer, Click,
or Rich.
"""
